# Ürün Fiyat Scraper

Bir CSV'deki ürün linklerinden **güncel fiyatları** otomatik çeker ve `fiyatlar.csv`'ye yazar.
Türkiye e-ticaret + eğitim/laboratuvar sitelerinin karışımı için tasarlandı. Düz HTML siteleri
hızlı yöntemle, Cloudflare/bot korumalı siteleri (Trendyol, Hepsiburada, Amazon, N11…) gerçek
Chrome ile çeker.

> **Detaylı, adım adım Türkçe kullanım kılavuzu:** [KULLANIM.md](KULLANIM.md)
> (Yazılım bilmeyenler ve AI asistanıyla kullananlar için yazıldı.)

## Gereksinimler
- **Google Chrome** (bot korumalı siteler için)
- **Python 3**

## Hızlı başlangıç
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scraper.py
```

Çalıştırınca klasördeki ürün listesini okur, `fiyatlar.csv` üretir ve özet basar.
`eminisegitimi.com` gibi üyelik arkasındaki fiyatlar için:
```bash
export EMINIS_EMAIL="..." EMINIS_PASS="..."
.venv/bin/python scraper.py
```

## Çıktı sütunları
`urun_adi · url · fiyat · fiyat_ham · para_birimi · kaynak · durum · cekildigi_zaman`

`durum` değerleri: `ok` · `bulunamadi` · `stok_yok` · `manuel_gerekli` · `cloudflare_blocked` ·
`403` / `503` / `timeout`. Anlamları ve her biri için ne yapılacağı → [KULLANIM.md](KULLANIM.md).

## Mimari (kısaca)
- **Geçiş 1 (httpx):** hızlı; çoğu site. Fiyat zinciri: JSON-LD → meta tag → selector/regex.
- **Geçiş 2 (Selenium stealth):** sadece gerekenler (bot korumalı / başarısız olanlar). Tek
  Chrome instance. `undetected-chromedriver` çalışmazsa otomatik stealth düz-selenium'a düşer.
- **Resume:** tekrar çalıştırınca `durum=ok` satırları atlanır, sadece eksikler denenir.

Notlar: girdi/çıktı veri dosyaları `.gitignore`'da (depoda yok). Kendi listeni
`fiyat çekme - Sayfa1.csv` adıyla koy ya da dosya adını argüman ver: `scraper.py listem.csv`.
