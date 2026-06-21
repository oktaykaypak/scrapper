#!/usr/bin/env python3
"""Urun fiyat scraper. 2 katmanli (httpx + selenium stealth), 2 gecisli.

Kullanim:
    python scraper.py [girdi.csv] [-o cikti.csv] [--no-selenium] [--headless] [--limit N]
    python scraper.py --selftest        # parser/extractor self-check

Girdi: duzensiz Google-Sheets CSV. URL ve urun-adi sutunlarini otomatik bulur.
Cikti: fiyatlar.csv (resume destekli: durum=ok satirlari atlanir).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from urllib.parse import urlparse

import httpx
import pandas as pd
from selectolax.parser import HTMLParser

# --------------------------------------------------------------------------- #
# Sabitler
# --------------------------------------------------------------------------- #
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# Cloudflare/bot korumasi -> dogrudan selenium
FORCE_SELENIUM = (
    "hepsiburada.com", "vatanbilgisayar.com", "trendyol.com",
    "amazon.com.tr", "n11.com", "decathlon.com.tr",
)

OUTPUT_COLS = [
    "urun_adi", "url", "fiyat", "fiyat_ham", "para_birimi",
    "kaynak", "durum", "cekildigi_zaman",
]

# Domain basina rate limit (sn)
RATE_LIMIT = 1.8

# Cloudflare / challenge / olu-sayfa imzalari
CF_MARKERS = (
    "just a moment", "attention required", "challenge-platform",
    "cf-browser-verification", "__cf_chl", "turnstile",
    "enable javascript and cookies", "checking your browser",
)
DEAD_MARKERS = (
    "sayfa bulunamad", "urun bulunamad", "ürün bulunamad",
    "aradiginiz sayfa", "aradığınız sayfa", "page not found",
    "404 not found",
)
# Stok dışı imzalari (fiyat yoksa ve bunlar varsa -> stok_yok)
STOCK_OUT_MARKERS = (
    "tükendi", "tukendi", "stokta yok", "stok dışı", "stok disi",
    "ürün tüken", "out of stock", "mevcut değil",
)

# Turkce formatli sayilar
TR_DEC = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{1,2}")        # 2.670,00 / 97,75
TR_INT = re.compile(r"\d{1,3}(?:\.\d{3})+(?!\d)")          # 2.670 (binlik nokta)
CUR_RE = re.compile(r"₺|\bTL\b|\bTRY\b", re.I)

PRICE_SELECTORS = (
    "[itemprop=price]", "[class*=price]", "[class*=Price]",
    "[class*=fiyat]", "[class*=Fiyat]", "[id*=price]", "[id*=fiyat]",
)
# Indirimli/guncel fiyati one cikaran sinif ipuclari
HOT_CLASS = ("dsc", "indir", "discount", "new", "current", "sale", "sat", "actual")


# --------------------------------------------------------------------------- #
# Fiyat parse / normalize
# --------------------------------------------------------------------------- #
def parse_number(raw) -> float | None:
    """'1.234,56 TL' / '449.32' / '97,75' / '2.670' -> float. Son ayrac ondalik.

    ponytail: lone-dot belirsizligi (1.234 = 1234 mi 1.234 mu) icin heuristik —
    nokta sonrasi tam 3 hane => binlik ayraci. Gercek TR perakende fiyatlari icin
    dogru; bozulursa --selftest yakalar.
    """
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        v = float(raw)
        return v if v > 0 else None
    s = re.sub(r"[^\d.,]", "", str(raw))
    if not s:
        return None
    if "." in s and "," in s:
        if s.rfind(",") > s.rfind("."):          # virgul ondalik (TR)
            s = s.replace(".", "").replace(",", ".")
        else:                                     # nokta ondalik (US)
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif "." in s and re.search(r"\.\d{3}$", s):  # lone dot + 3 hane => binlik
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return v if v > 0 else None


def _norm_currency(cur: str | None) -> str:
    if not cur:
        return "TRY"
    cur = cur.strip().upper()
    if cur in ("TRY", "TL", "₺"):
        return "TRY" if cur != "TL" else "TL"
    return cur or "TRY"


# --------------------------------------------------------------------------- #
# Fiyat cikarim zinciri: JSON-LD -> meta -> selector/regex. ILK BULAN KAZANIR.
# --------------------------------------------------------------------------- #
def _find_offer_price(node):
    """JSON-LD agacinda recursive offers.price ara -> (price, currency) | None."""
    if isinstance(node, dict):
        if "price" in node or "lowPrice" in node or "lowprice" in node:
            p = node.get("price") or node.get("lowPrice") or node.get("lowprice")
            if p not in (None, "", 0, "0"):
                return p, node.get("priceCurrency")
        # offers'i once gez (oncelik)
        if "offers" in node:
            r = _find_offer_price(node["offers"])
            if r:
                return r
        for v in node.values():
            r = _find_offer_price(v)
            if r:
                return r
    elif isinstance(node, list):
        for v in node:
            r = _find_offer_price(v)
            if r:
                return r
    return None


def extract_jsonld(tree: HTMLParser):
    for node in tree.css('script[type="application/ld+json"]'):
        raw = node.text()
        if not raw or "price" not in raw.lower():
            continue
        data = None
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            # govde icinde gomulu json'u kurtarmaya calis
            a, b = raw.find("{"), raw.rfind("}")
            if a != -1 and b != -1:
                try:
                    data = json.loads(raw[a:b + 1])
                except json.JSONDecodeError:
                    continue
        if data is None:
            continue
        hit = _find_offer_price(data)
        if hit:
            price, cur = hit
            val = parse_number(price)
            if val:
                return val, str(price), _norm_currency(cur), "json-ld"
    return None


def extract_meta(tree: HTMLParser):
    pairs = [
        ('meta[property="product:price:amount"]', 'meta[property="product:price:currency"]'),
        ('meta[property="og:price:amount"]', 'meta[property="og:price:currency"]'),
        ('meta[itemprop="price"]', 'meta[itemprop="priceCurrency"]'),
    ]
    for psel, csel in pairs:
        el = tree.css_first(psel)
        if not el:
            continue
        content = el.attributes.get("content")
        val = parse_number(content)
        if val:
            cur_el = tree.css_first(csel)
            cur = cur_el.attributes.get("content") if cur_el else None
            return val, str(content), _norm_currency(cur), "meta"
    return None


def extract_selector(tree: HTMLParser):
    """Fiyat-benzeri elementleri tara; en yuksek skorlu TR-format sayiyi sec."""
    cands = []
    for sel in PRICE_SELECTORS:
        for el in tree.css(sel):
            txt = el.text(deep=True, separator=" ").strip()
            if not txt:
                continue
            m = TR_DEC.search(txt) or TR_INT.search(txt)
            if not m:
                continue
            val = parse_number(m.group())
            if not val:
                continue
            cls = (el.attributes.get("class") or "").lower()
            score = 0
            if any(k in cls for k in HOT_CLASS):
                score += 2
            if CUR_RE.search(txt):
                score += 1
            score += 1 if m.re is TR_DEC else 0   # ondalikli daha guvenilir
            cands.append((score, val, m.group()))
    if cands:
        cands.sort(key=lambda c: -c[0])
        _, val, ham = cands[0]
        return val, ham, "TRY", "selector"

    # Son care: govde metninde SADECE para birimine bitisik TR-format sayi
    # (yakinlik sarti olmadan rating/adet gibi cop sayilari yakaliyordu)
    body = tree.body.text(separator=" ") if tree.body else ""
    for m in TR_DEC.finditer(body):
        ctx = body[max(0, m.start() - 4):m.end() + 6]
        if CUR_RE.search(ctx):
            val = parse_number(m.group())
            if val:
                return val, m.group(), "TRY", "selector"
    return None


def extract_price(html: str):
    """Tum zinciri sirayla calistir. -> (fiyat, ham, para_birimi, kaynak) | None."""
    if not html:
        return None
    tree = HTMLParser(html)
    for fn in (extract_jsonld, extract_meta, extract_selector):
        res = fn(tree)
        if res:
            return res
    return None


def is_dead_page(html: str) -> bool:
    low = html.lower()[:8000]
    return any(m in low for m in DEAD_MARKERS)


def looks_blocked(html: str) -> bool:
    low = html.lower()[:8000]
    return any(m in low for m in CF_MARKERS)


def is_out_of_stock(html: str) -> bool:
    low = html.lower()
    return any(m in low for m in STOCK_OUT_MARKERS)


# --------------------------------------------------------------------------- #
# Girdi okuma + sutun otomatik tespiti
# --------------------------------------------------------------------------- #
def load_rows(path: str):
    """Duzensiz CSV'den (urun_adi, url) listesi cikar."""
    df = pd.read_csv(path, header=None, dtype=str, keep_default_na=False)
    ncols = df.shape[1]

    # URL sutunu = http ile baslayan hucrelerin en yogun oldugu sutun
    counts = [
        df[c].astype(str).str.strip().str.match(r"https?://", na=False).sum()
        for c in df.columns
    ]
    url_col = int(max(range(ncols), key=lambda c: counts[c]))

    rows = []
    for _, r in df.iterrows():
        url = str(r[url_col]).strip()
        if not url.startswith(("http://", "https://")):
            continue  # bos satir / Sifigu / placeholder -> atla
        # urun adi = ayni satirda dolu en sagdaki (url disi) metin hucresi
        name = ""
        for c in range(ncols - 1, -1, -1):
            if c == url_col:
                continue
            v = str(r[c]).strip()
            if v and not v.startswith("http"):
                name = v
                break
        rows.append((name, url))
    return rows, url_col


def domain_of(url: str) -> str:
    return urlparse(url).netloc.lower().lstrip("www.").replace("www.", "")


def _chrome_major():
    """Yuklu Chrome'un major surumu (uc version_main icin). Bulamazsa None."""
    paths = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "google-chrome", "chromium", "chrome",
    ]
    for p in paths:
        try:
            out = subprocess.run([p, "--version"], capture_output=True,
                                 text=True, timeout=10).stdout
            m = re.search(r"\b(\d+)\.\d+", out)
            if m:
                return int(m.group(1))
        except Exception:
            continue
    return None


def is_forced(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return any(host == d or host.endswith("." + d) or host == "www." + d for d in FORCE_SELENIUM)


# --------------------------------------------------------------------------- #
# Scraper
# --------------------------------------------------------------------------- #
class Scraper:
    def __init__(self, use_selenium=True, headless=False,
                 eminis_email=None, eminis_pass=None):
        self.client = httpx.Client(
            headers=HEADERS, follow_redirects=True, timeout=20.0,
        )
        self.last_req: dict[str, float] = {}
        self.use_selenium = use_selenium
        self.headless = headless
        self.driver = None
        self._uc_broken = False  # uc bir kez patlarsa tekrar deneme
        # eminisegitimi B2B login (fiyatlar uyelik arkasinda)
        self.eminis_email = eminis_email or os.environ.get("EMINIS_EMAIL")
        self.eminis_pass = eminis_pass or os.environ.get("EMINIS_PASS")
        self._eminis_client = None
        self._eminis_tried = False

    # -- domain bazli (authed) client secimi ------------------------------- #
    def _client_for(self, url: str):
        host = urlparse(url).netloc.lower()
        if host.endswith("eminisegitimi.com") and self.eminis_email and self.eminis_pass:
            if not self._eminis_tried:
                self._eminis_tried = True
                self._eminis_client = self._login_eminis()
                print("  eminisegitimi login:",
                      "OK" if self._eminis_client else "BASARISIZ")
            if self._eminis_client is not None:
                return self._eminis_client
        return self.client

    def _login_eminis(self):
        """OpenCart account/login -> oturumlu client. Basarisizsa None."""
        login_url = "https://www.eminisegitimi.com/index.php?route=account/login"
        c = httpx.Client(headers=HEADERS, follow_redirects=True, timeout=20.0)
        try:
            tree = HTMLParser(c.get(login_url).text)
            form = next((f for f in tree.css("form")
                         if f.css_first('input[type="password"]')), None)
            if form is None:
                c.close()
                return None
            action = form.attributes.get("action") or login_url
            data = {}
            for inp in form.css("input"):
                name = inp.attributes.get("name")
                if not name:
                    continue
                typ = (inp.attributes.get("type") or "").lower()
                if typ == "password" or "pass" in name.lower():
                    data[name] = self.eminis_pass
                elif typ in ("email", "text") or "mail" in name.lower():
                    data[name] = self.eminis_email
                else:
                    data[name] = inp.attributes.get("value") or ""  # hidden token vs.
            c.post(action, data=data)
            # Dogrulama: hesap sayfasinda logout linki OLMALI ve sifre formu OLMAMALI.
            # (yanlis sifrede OpenCart login'e geri doner -> sifre formu gorunur)
            chk = c.get("https://www.eminisegitimi.com/index.php?route=account/account").text
            has_pwd = HTMLParser(chk).css_first('input[type="password"]') is not None
            if "account/logout" in chk and not has_pwd:
                return c
        except httpx.HTTPError:
            pass
        c.close()
        return None

    # -- rate limit -------------------------------------------------------- #
    def _throttle(self, host: str):
        now = time.monotonic()
        wait = self.last_req.get(host, 0) + RATE_LIMIT - now
        if wait > 0:
            time.sleep(wait)
        self.last_req[host] = time.monotonic()

    # -- httpx ------------------------------------------------------------- #
    def fetch_httpx(self, url: str):
        """-> (status_code | None, html | None). Ag hatasinda 1 retry."""
        host = urlparse(url).netloc.lower()
        client = self._client_for(url)
        for attempt in range(2):
            self._throttle(host)
            try:
                r = client.get(url)
            except (httpx.TransportError, httpx.HTTPError):
                if attempt == 0:
                    continue
                return None, None
            html = r.text
            if r.encoding is None or "�" in html:
                try:
                    from charset_normalizer import from_bytes
                    best = from_bytes(r.content).best()
                    if best:
                        html = str(best)
                except Exception:
                    pass
            return r.status_code, html
        return None, None

    # -- selenium ---------------------------------------------------------- #
    def _sane(self, d) -> bool:
        """Driver gercekten gezinebiliyor mu? (uc bazen acilir ama tab kapanir)."""
        try:
            d.set_page_load_timeout(45)
            d.get("about:blank")
            _ = d.title
            return True
        except Exception:
            try:
                d.quit()
            except Exception:
                pass
            return False

    def _build_uc(self):
        try:
            import undetected_chromedriver as uc
        except ImportError:
            return None
        opts = uc.ChromeOptions()
        opts.add_argument("--lang=tr-TR")
        opts.add_argument("--window-size=1280,900")
        if self.headless:
            opts.add_argument("--headless=new")
        try:
            d = uc.Chrome(options=opts, headless=self.headless,
                          version_main=_chrome_major())
        except Exception as e:
            print(f"  ! uc baslatilamadi: {str(e)[:90]}", file=sys.stderr)
            return None
        return d if self._sane(d) else None

    def _build_plain(self):
        """Stealth ayarli duz selenium (uc Chrome surumuyle uyumsuzsa fallback)."""
        from selenium import webdriver
        o = webdriver.ChromeOptions()
        o.add_argument("--lang=tr-TR")
        o.add_argument("--window-size=1280,900")
        o.add_argument(f"--user-agent={HEADERS['User-Agent']}")
        o.add_argument("--disable-blink-features=AutomationControlled")
        o.add_argument("--no-sandbox")
        o.add_argument("--disable-dev-shm-usage")
        o.add_experimental_option("excludeSwitches", ["enable-automation"])
        o.add_experimental_option("useAutomationExtension", False)
        if self.headless:
            o.add_argument("--headless=new")
        try:
            d = webdriver.Chrome(options=o)  # Selenium Manager driver'i cozer
            d.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
                "source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"
            })
        except Exception as e:
            print(f"  ! duz selenium da baslatilamadi: {str(e)[:90]}", file=sys.stderr)
            return None
        return d if self._sane(d) else None

    def _ensure_driver(self):
        if self.driver is not None:
            return True
        d = None
        if not self._uc_broken:
            d = self._build_uc()
            if d is None:
                self._uc_broken = True
                print("  ! uc calismadi -> stealth duz selenium'a geciliyor", file=sys.stderr)
        if d is None:
            d = self._build_plain()
        if d is None:
            print("  ! selenium gecisi atlaniyor", file=sys.stderr)
            self.use_selenium = False
            return False
        self.driver = d
        return True

    def _restart_driver(self):
        """Pencere kapandi/oturum oldu -> driver'i tazele."""
        try:
            if self.driver:
                self.driver.quit()
        except Exception:
            pass
        self.driver = None
        return self._ensure_driver()

    def fetch_selenium(self, url: str):
        """-> (html, blocked: bool). Cloudflare challenge'i bekler, 1 retry.

        Tum WebDriver hatalarina dayanikli: pencere kapanir/oturum olursa
        driver'i bir kez yeniden baslatip dener, yine olmazsa pas gecer (crash yok).
        """
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.common.exceptions import TimeoutException, WebDriverException

        if not self._ensure_driver():
            return None, False

        challenge = ("just a moment", "attention required", "moment", "checking your browser")
        host = urlparse(url).netloc.lower()
        html = None
        for attempt in range(2):
            self._throttle(host)
            try:
                self.driver.get(url)
                # challenge gercek icerige donsun diye bekle (max ~15sn)
                try:
                    WebDriverWait(self.driver, 15).until(
                        lambda d: not any(m in (d.title or "").lower() for m in challenge)
                    )
                except TimeoutException:
                    pass
                time.sleep(1.0)  # turnstile/JS sonrasi DOM oturmasi
                html = self.driver.page_source
            except WebDriverException as e:
                # pencere kapandi / oturum oldu -> tek seferlik tazele ve tekrar dene
                if attempt == 0 and self.use_selenium:
                    print(f"  ! selenium hatasi ({type(e).__name__}), driver yenileniyor",
                          file=sys.stderr)
                    if self._restart_driver():
                        continue
                return None, False
            if not looks_blocked(html):
                return html, False
            if attempt == 0:
                time.sleep(3)  # cloudflare retry oncesi bekle
        return html, bool(html)  # hala blokluysa True

    def close(self):
        for c in (self.client, self._eminis_client):
            try:
                if c:
                    c.close()
            except Exception:
                pass
        if self.driver is not None:
            try:
                self.driver.quit()
            except Exception:
                pass


# --------------------------------------------------------------------------- #
# Sonuc kaydi
# --------------------------------------------------------------------------- #
def make_row(name, url, fiyat=None, ham="", cur="", kaynak="", durum="bulunamadi"):
    return {
        "urun_adi": name,
        "url": url,
        "fiyat": f"{fiyat:.2f}" if isinstance(fiyat, float) else "",
        "fiyat_ham": ham,
        "para_birimi": cur,
        "kaynak": kaynak,
        "durum": durum,
        "cekildigi_zaman": datetime.now().isoformat(timespec="seconds"),
    }


def write_csv(path, results: dict):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=OUTPUT_COLS)
        w.writeheader()
        for row in results.values():
            w.writerow(row)


def load_existing(path):
    done = {}
    if not os.path.exists(path):
        return done
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            done[(row["url"], row["urun_adi"])] = row
    return done


# --------------------------------------------------------------------------- #
# Ana akis
# --------------------------------------------------------------------------- #
def run(in_path, out_path, use_selenium, headless, limit,
        eminis_email=None, eminis_pass=None):
    rows, url_col = load_rows(in_path)
    if limit:
        rows = rows[:limit]
    print(f"Girdi: {in_path} | URL sutunu={url_col} | {len(rows)} urun")

    existing = load_existing(out_path)
    results: dict = {}
    selenium_queue = []  # (idx, name, url, reason, http_status)

    sc = Scraper(use_selenium=use_selenium, headless=headless,
                 eminis_email=eminis_email, eminis_pass=eminis_pass)
    total = len(rows)

    # ---- GECIS 1: httpx ---- #
    try:
        for i, (name, url) in enumerate(rows, 1):
            key = (url, name)
            prev = existing.get(key)
            if prev and prev.get("durum") == "ok":
                results[key] = prev
                print(f"[{i}/{total}] {domain_of(url):24} -> atlandi (resume:ok)")
                continue

            tag = domain_of(url)
            if use_selenium and is_forced(url):
                selenium_queue.append((i, name, url, "forced", None))
                results[key] = make_row(name, url, durum="bekliyor")
                print(f"[{i}/{total}] {tag:24} -> selenium kuyrugu (forced)")
                continue

            status, html = sc.fetch_httpx(url)
            if status is None:
                results[key] = make_row(name, url, durum="timeout")
                print(f"[{i}/{total}] {tag:24} -> timeout")
                continue

            if status in (404, 410):
                results[key] = make_row(name, url, durum="bulunamadi")
                print(f"[{i}/{total}] {tag:24} -> {status} (bulunamadi)")
                continue

            if status in (403, 503, 429):
                if use_selenium:
                    selenium_queue.append((i, name, url, str(status), status))
                    results[key] = make_row(name, url, durum="bekliyor")
                    print(f"[{i}/{total}] {tag:24} -> {status}, selenium kuyrugu")
                else:
                    results[key] = make_row(name, url, durum=str(status))
                    print(f"[{i}/{total}] {tag:24} -> {status}")
                continue

            price = extract_price(html)
            if price:
                fiyat, ham, cur, kaynak = price
                results[key] = make_row(name, url, fiyat, ham, cur, kaynak, "ok")
                print(f"[{i}/{total}] {tag:24} -> {fiyat:.2f} {cur} ({kaynak})")
                continue

            # fiyat yok
            if is_dead_page(html):
                results[key] = make_row(name, url, durum="bulunamadi")
                print(f"[{i}/{total}] {tag:24} -> olu sayfa (bulunamadi)")
            elif is_out_of_stock(html):
                results[key] = make_row(name, url, durum="stok_yok")
                print(f"[{i}/{total}] {tag:24} -> stok_yok")
            elif looks_blocked(html):
                if use_selenium:
                    selenium_queue.append((i, name, url, "blocked", status))
                    results[key] = make_row(name, url, durum="bekliyor")
                    print(f"[{i}/{total}] {tag:24} -> blocked, selenium kuyrugu")
                else:
                    results[key] = make_row(name, url, durum="cloudflare_blocked")
                    print(f"[{i}/{total}] {tag:24} -> cloudflare_blocked")
            elif use_selenium:
                selenium_queue.append((i, name, url, "notfound", status))
                results[key] = make_row(name, url, durum="bekliyor")
                print(f"[{i}/{total}] {tag:24} -> fiyat yok, selenium kuyrugu")
            else:
                # canli, olu degil, blok degil ama fiyat yok -> manuel
                results[key] = make_row(name, url, durum="manuel_gerekli")
                print(f"[{i}/{total}] {tag:24} -> manuel_gerekli (fiyat yok)")

        write_csv(out_path, results)  # pass1 ara kayit

        # ---- GECIS 2: selenium ---- #
        if selenium_queue and use_selenium:
            print(f"\n=== Selenium gecisi: {len(selenium_queue)} urun ===")
            for n, (i, name, url, reason, http_status) in enumerate(selenium_queue, 1):
                key = (url, name)
                tag = domain_of(url)
                html, blocked = sc.fetch_selenium(url)
                if html is None:
                    results[key] = make_row(name, url, durum=_fail_status(reason, http_status))
                    print(f"[sel {n}/{len(selenium_queue)}] {tag:24} -> hata ({results[key]['durum']})")
                    write_csv(out_path, results)
                    continue
                price = extract_price(html)
                if price:
                    fiyat, ham, cur, kaynak = price
                    results[key] = make_row(name, url, fiyat, ham, cur, "selenium", "ok")
                    print(f"[sel {n}/{len(selenium_queue)}] {tag:24} -> {fiyat:.2f} {cur} (selenium/{kaynak})")
                elif blocked or looks_blocked(html):
                    results[key] = make_row(name, url, durum="cloudflare_blocked")
                    print(f"[sel {n}/{len(selenium_queue)}] {tag:24} -> cloudflare_blocked")
                elif is_dead_page(html):
                    results[key] = make_row(name, url, durum="bulunamadi")
                    print(f"[sel {n}/{len(selenium_queue)}] {tag:24} -> olu sayfa")
                elif is_out_of_stock(html):
                    results[key] = make_row(name, url, durum="stok_yok")
                    print(f"[sel {n}/{len(selenium_queue)}] {tag:24} -> stok_yok")
                else:
                    # canli sayfa, fiyat hicbir yontemle bulunamadi -> manuel
                    results[key] = make_row(name, url, durum="manuel_gerekli")
                    print(f"[sel {n}/{len(selenium_queue)}] {tag:24} -> manuel_gerekli")
                write_csv(out_path, results)
    finally:
        sc.close()
        write_csv(out_path, results)

    summary(results)


def _fail_status(reason, http_status):
    """Selenium sayfayi hic yukleyemediyse (driver/ag hatasi) nihai durum."""
    if reason in ("403", "503", "429"):
        return reason
    if http_status in (403, 503, 429):
        return str(http_status)
    return "timeout"


def summary(results: dict):
    from collections import Counter
    durum_c = Counter(r["durum"] for r in results.values())
    print("\n===== OZET =====")
    for k in ("ok", "bulunamadi", "stok_yok", "manuel_gerekli",
              "cloudflare_blocked", "403", "503", "timeout", "bekliyor"):
        if durum_c.get(k):
            print(f"  {k:18}: {durum_c[k]}")
    # domain bazli ok/toplam
    print("\n  Domain kirilimi (ok/toplam):")
    by_dom = {}
    for r in results.values():
        d = domain_of(r["url"])
        by_dom.setdefault(d, [0, 0])
        by_dom[d][1] += 1
        if r["durum"] == "ok":
            by_dom[d][0] += 1
    for d in sorted(by_dom):
        ok, tot = by_dom[d]
        print(f"    {d:28} {ok}/{tot}")


# --------------------------------------------------------------------------- #
# Self-check (ponytail: parser + extractor kontrolu)
# --------------------------------------------------------------------------- #
def selftest():
    cases = {
        "1.234,56 TL": 1234.56, "449.32": 449.32, "97,75": 97.75,
        "9.60": 9.60, "2.670,00": 2670.00, "2.670": 2670.0,
        "₺ 1.250,00": 1250.0, "1.000": 1000.0, "100.50": 100.5,
        "12,5": 12.5, "0": None, "": None,
    }
    for raw, exp in cases.items():
        got = parse_number(raw)
        assert got == exp, f"parse_number({raw!r}) = {got}, beklenen {exp}"

    # JSON-LD: @graph + offers list
    jl = """<script type="application/ld+json">
    {"@context":"x","@graph":[{"@type":"Product","offers":[{"@type":"Offer","price":"449.32","priceCurrency":"TRY"}]}]}
    </script>"""
    r = extract_price(jl)
    assert r and abs(r[0] - 449.32) < 1e-6 and r[3] == "json-ld", r

    # meta itemprop
    mt = '<html><head><meta itemprop="price" content="97.75"></head><body></body></html>'
    r = extract_price(mt)
    assert r and abs(r[0] - 97.75) < 1e-6 and r[3] == "meta", r

    # selector: duz HTML fiyat
    hp = '<html><body><div class="product-price">2.670,00 TL</div></body></html>'
    r = extract_price(hp)
    assert r and abs(r[0] - 2670.0) < 1e-6 and r[3] == "selector", r

    # stok durumu
    assert is_out_of_stock("<p>Bu ürün TÜKENDI</p>")
    assert not is_out_of_stock("<p>stokta var</p>")

    print("selftest OK")


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", nargs="?", default="fiyat çekme - Sayfa1.csv")
    ap.add_argument("-o", "--output", default="fiyatlar.csv")
    ap.add_argument("--no-selenium", action="store_true")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--eminis-email", default=None,
                    help="eminisegitimi giris e-postasi (yoksa EMINIS_EMAIL env)")
    ap.add_argument("--eminis-pass", default=None,
                    help="eminisegitimi sifresi (yoksa EMINIS_PASS env)")
    args = ap.parse_args()

    if args.selftest:
        selftest()
        return
    run(args.input, args.output, not args.no_selenium, args.headless, args.limit,
        eminis_email=args.eminis_email, eminis_pass=args.eminis_pass)


if __name__ == "__main__":
    main()
