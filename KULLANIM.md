# Fiyat Çekme Aracı — Kullanım Kılavuzu

Bu araç, bir listedeki ürün linklerinden **güncel fiyatları otomatik çeker** ve düzenli bir
tabloya yazar. Aşağıdaki her şey sade anlatıldı; teknik bilgi gerekmez. Komutları kendin
yazmayacaksan, en alttaki **"AI asistana ne söyleyeceksin"** bölümünü kullan.

---

## 1. Bu araç ne yapar?

- Sen bir Excel/CSV listesi verirsin (içinde ürün linkleri var).
- Araç her linke tek tek girer, fiyatı bulur.
- Sonucu `fiyatlar.csv` adlı yeni bir dosyaya yazar (Excel'de açılır).
- Bot korumalı siteler (Trendyol, Hepsiburada, Amazon, N11 vb.) için gerçek bir tarayıcı
  (Google Chrome) kullanır.

---

## 2. Ne gerekiyor? (bilgisayarda kurulu olmalı)

Üç şey gerekiyor. İlk ikisi yoksa nasıl kurulacağı yanında yazıyor:

| Gereken | Neden | Var mı / yoksa nasıl kurulur |
|---|---|---|
| **Google Chrome** | Bot korumalı siteler için | Uygulamalar klasöründe Chrome var mı? Yoksa: [google.com/chrome](https://www.google.com/chrome/) → indir, kur. |
| **Python 3** | Aracı çalıştırmak için | Mac'lerde genelde kuruludur. Yoksa: [python.org/downloads](https://www.python.org/downloads/) → indir, kur. (Veya Bölüm 4'teki `python3` komutunu çalıştırınca Mac "Komut satırı araçlarını kur" diye sorabilir, "Kur" de.) |
| **İnternet** | Sitelere bağlanmak için | — |

Bunların dışında aracın kullandığı **küçük yazılım parçaları (kütüphaneler)** var; onları
**elle kurmana gerek yok** — Bölüm 4'teki tek komut hepsini otomatik indirir. İçindekiler:

| Kütüphane | Ne işe yarar |
|---|---|
| `httpx` | Sitelere hızlı bağlanır |
| `selectolax` | Sayfa içeriğini ayrıştırır (fiyatı bulur) |
| `charset-normalizer` | Türkçe karakter bozulmalarını düzeltir |
| `undetected-chromedriver` | Bot korumalı sitelerde Chrome'u yönetir |
| `setuptools` | Yukarıdakinin çalışması için gerekli yardımcı |
| `pandas` | Listeyi/CSV'yi okur ve yazar |

> Chrome ve Python bir kez kurulur. Kütüphaneler de Bölüm 4'te bir kez kurulur; sonraki
> çalıştırmalarda tekrar gerekmez.

---

## 3. Sen ne vereceksin? (girdi)

**Tek bir şey:** ürün listesi dosyası. Şu an klasörde adı:

```
fiyat çekme - Sayfa1.csv
```

Bu dosya Google Sheets'ten "CSV olarak indir" ile alınmış. İçinde:
- Bir sütunda **ürün linkleri** (`https://...` ile başlayan),
- En sağ sütunda **ürün adı** var.

**Önemli:** Dosya dağınık olabilir (boş sütunlar, boş satırlar olabilir) — araç bunu kendi
hallediyor, düzeltmene gerek yok. Sadece:
- Linkler `https://` ile başlasın.
- Linki henüz girilmemiş ürünler için hücrede `Sifigu` yazıyorsa sorun değil, araç atlar.

**Listeyi güncellemek istersen:** Yeni listeyi yine `fiyat çekme - Sayfa1.csv` adıyla aynı
klasöre koy (eskisinin üzerine yaz). Ya da farklı isimli bir dosya verip aracı o isimle çalıştır.

### (İsteğe bağlı) eminisegitimi.com şifresi
`eminisegitimi.com` sitesinde **fiyatlar sadece üye girişi yapınca görünüyor** (toptan/bayi
sitesi). Bu sitedeki ~10 ürünün fiyatını çekmek istiyorsan:
- O siteye ait bir **üye hesabı** (e-posta + şifre) gerekiyor.
- Yoksa o ürünler "fiyat yok" olarak işaretlenir, sorun çıkarmaz.

---

## 4. İlk kurulum (sadece bir kez yapılır)

> Önce **Google Chrome** ve **Python 3** kurulu olmalı (Bölüm 2). Bu adım, geri kalan
> kütüphaneleri (Bölüm 2'deki liste) otomatik indirir.

Terminal'de (Mac'te: Spotlight → "Terminal"), bu klasörün içinde sırayla şu komutlar çalıştırılır:

```bash
cd "/Users/oktaykaypak/Documents/scraping"
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

- 1. satır: aracın klasörüne girer.
- 2. satır: ayrı, temiz bir çalışma alanı (`.venv`) oluşturur.
- 3. satır: Bölüm 2'deki tüm kütüphaneleri tek seferde indirir.

**Kurulum başarılı mı?** Şunu çalıştır, `kurulum tamam` yazarsa hazırsın:
```bash
.venv/bin/python -c "import httpx, selectolax, pandas, undetected_chromedriver; print('kurulum tamam')"
```

Bir kez yapılır; sonraki çalıştırmalarda tekrar gerekmez.

---

## 5. Çalıştırma

### A) Normal çalıştırma (önerilen)
```bash
cd "/Users/oktaykaypak/Documents/scraping"
.venv/bin/python scraper.py
```
- Önce hızlı yöntemle tüm listeyi geçer.
- Bot korumalı siteler için Google Chrome'u açar (pencere görünebilir, **kapatma**).
- Bittiğinde `fiyatlar.csv` hazır olur ve ekrana özet basar.
- Süre: liste boyutuna göre birkaç dakika.

### B) eminisegitimi fiyatları da gelsin istiyorsan
Önce şifreyi tek seferlik tanıt (şifre dosyaya yazılmaz, sadece o çalıştırmada kullanılır):
```bash
cd "/Users/oktaykaypak/Documents/scraping"
export EMINIS_EMAIL="senin-mailin@ornek.com"
export EMINIS_PASS="eminisegitimi-şifren"
.venv/bin/python scraper.py
```

### Faydalı seçenekler
| Komut | Ne işe yarar |
|---|---|
| `.venv/bin/python scraper.py` | Normal, tam çalıştırma |
| `.venv/bin/python scraper.py --headless` | Chrome penceresi görünmeden çalışsın |
| `.venv/bin/python scraper.py --no-selenium` | Sadece hızlı yöntem (bot korumalı siteleri atlar, çok hızlı) |
| `.venv/bin/python scraper.py --limit 10` | Sadece ilk 10 ürünü dene (test için) |

---

## 6. Ne çıkacak? (çıktı)

Klasörde **`fiyatlar.csv`** oluşur. Excel ile aç. Sütunlar:

| Sütun | Anlamı | Örnek |
|---|---|---|
| `urun_adi` | Ürün adı (listenden) | Beher 250 ml |
| `url` | Ürün linki | https://... |
| `fiyat` | Sayı olarak fiyat | 97.75 |
| `fiyat_ham` | Sitede yazan haliyle | 97,75 |
| `para_birimi` | Genelde TRY | TRY |
| `kaynak` | Fiyat nereden bulundu | json-ld / meta / selector / selenium |
| `durum` | Sonuç (aşağıdaki tablo) | ok |
| `cekildigi_zaman` | Ne zaman çekildi | 2026-06-21T22:11 |

### "durum" ne anlama gelir, ne yapmalı?

| durum | Anlamı | Senin yapman gereken |
|---|---|---|
| `ok` | ✅ Fiyat başarıyla çekildi | Bir şey yok |
| `bulunamadi` | Ürün siteden kaldırılmış (link ölü / 404) | Ürünün yeni linkini bul, listeye gir |
| `stok_yok` | Ürün tükenmiş, fiyatı görünmüyor | Aynı ürünü stokta olan başka satıcıdan al |
| `manuel_gerekli` | Sayfa açılıyor ama fiyat alınamıyor (ör. üyelik arkasında) | Fiyatı siteden elle bak |
| `cloudflare_blocked` | Site bot korumasını geçirtmedi (ör. Decathlon) | Fiyatı elle bak |
| `403` / `503` / `timeout` | Site geçici engelledi / yanıt vermedi | Daha sonra tekrar çalıştır |

---

## 7. Fiyat dışında başka bilgi de istiyorsan

Bu araç **şu an sadece fiyatı** çıkarıyor (yanında: durum, para birimi, kaynak, zaman).
Ama her ürün sayfası zaten baştan sona indiriliyor — yani aynı sayfadan **başka bilgiler de
alınabilir**. Bunun için hazır bir "kutu işaretle" yeri yok; araca **küçük bir ekleme** yapmak
gerekiyor.

**Gerçekçi olarak eklenebilecekler** (her sitede hepsi olmayabilir):
- Sitedeki gerçek ürün adı / başlık
- Stok durumu (var / yok)
- Marka
- Ürün görseli (resmin linki)
- Ürün kodu (SKU / barkod)
- Eski fiyat / indirim oranı
- Kısa açıklama

**Yazılım bilmiyorsan ne yapacaksın:** Yeni sütun eklemeyi sen yapmazsın — AI asistanına
"şu bilgiyi de ekle" dersin, gerisini o halleder. Hazır metin **Bölüm 10**'da.

**Nereye ekleniyor (AI / teknik kişi için not):** Yeni bir bilgi sütunu eklemek `scraper.py`
içinde 3 küçük adımdır:
1. `OUTPUT_COLS` listesine yeni sütunun adını ekle (çıktıda görünmesi için).
2. Bilgiyi çeken küçük bir adım yaz (mevcut `extract_*` fonksiyonlarının yanına; sayfa
   `HTMLParser(html)` ile zaten ayrıştırılıyor, ek internet isteği gerekmez).
3. `make_row(...)` fonksiyonuna yeni alanı geçir.

> Not: İstenen bilgi bir sitede yoksa o satırda ilgili sütun **boş** kalır — bu normaldir,
> hata değildir.

---

## 8. Tekrar çalıştırma (önemli kolaylık)

Aracı tekrar çalıştırırsan, **zaten `ok` olan ürünleri atlar**, sadece eksik/hatalı olanları
yeniden dener. Yani:
- Yarıda kalırsa baştan başlamaz.
- Birkaç ürünün linkini düzeltip tekrar çalıştırınca sadece onları dener.

Baştan, sıfırdan çekmek istersen `fiyatlar.csv` dosyasını sil, sonra çalıştır.

---

## 9. Sık karşılaşılan durumlar

- **Chrome penceresi açıldı:** Normal. Kapatma, iş bitince kendi kapanır.
- **"undetected-chromedriver / uc çalışmadı" yazısı:** Sorun değil — araç otomatik olarak normal
  Chrome'a geçer ve devam eder.
- **Bazı ürünler `manuel_gerekli`/`bulunamadi`:** Bunlar aracın hatası değil; ürün kaldırılmış,
  tükenmiş veya fiyatı üyelik arkasında demektir (Bölüm 6 tablosu).
- **Decathlon hep `cloudflare_blocked`:** En sıkı bot koruması; tek ürün, elle bakmak en pratik.
- **Çok yavaş:** Bot korumalı siteler yavaştır. `--no-selenium` ile sadece hızlı kısmı
  çalıştırabilirsin (ama o siteler atlanır).

---

## 10. AI asistana ne söyleyeceksin (kopyala-yapıştır)

Bilgisayarda komut yazmak istemiyorsan, AI asistanına (Claude Code vb.) aşağıdakileri ver.

**İlk kez kurmak için:**
> `/Users/oktaykaypak/Documents/scraping` klasöründeki fiyat çekme aracını ilk kez kuracağız.
> README'deki Bölüm 4'teki kurulum komutlarını çalıştır.

**Normal çalıştırmak için:**
> `/Users/oktaykaypak/Documents/scraping` klasöründeki `scraper.py` aracını çalıştır.
> Bittiğinde `fiyatlar.csv` özetini bana söyle (kaç ürün ok, kaç tanesi sorunlu).

**eminisegitimi fiyatları da gelsin istiyorsan:**
> Aynı aracı çalıştır ama önce eminisegitimi giriş bilgilerimi kullan:
> e-posta: `...`, şifre: `...`. Bunları `EMINIS_EMAIL` / `EMINIS_PASS` olarak ayarla, sonra çalıştır.

**Listeyi güncelledim, tekrar çekmek için:**
> `fiyat çekme - Sayfa1.csv` dosyasını güncelledim. Aracı tekrar çalıştır; zaten çekilmiş
> ürünleri atlayıp sadece yenileri/eksikleri denesin.

**Fiyatın yanında başka bilgi de istiyorsan:**
> `/Users/oktaykaypak/Documents/scraping/scraper.py` aracında fiyatın yanında şu bilgileri de
> çekmeni istiyorum: **[ör. stok durumu, marka, ürün görseli linki, ürün kodu]**.
> KULLANIM.md Bölüm 7'deki 3 adımı izle: `OUTPUT_COLS`'a sütun ekle, çıkarım adımını yaz,
> `make_row`'a alanı geçir. Sonra çalıştırıp `fiyatlar.csv`'de yeni sütunları göster.
> (İstediğin bilgileri köşeli parantezin yerine yaz.)

---

## Özet (en kısa hali)

1. **Verdiğin:** ürün listesi (`fiyat çekme - Sayfa1.csv`) + (isteğe bağlı) eminisegitimi şifresi.
2. **Çalıştırma:** `.venv/bin/python scraper.py`
3. **Çıkan:** `fiyatlar.csv` — ürün, link, fiyat ve durum sütunlarıyla.
4. **Sorunlu satırlar** (`bulunamadi`, `stok_yok`, `manuel_gerekli`, `cloudflare_blocked`):
   aracın hatası değil, kaynak/site sorunu — Bölüm 6 tablosuna göre elle çözülür.
