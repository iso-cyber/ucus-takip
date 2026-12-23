# UçuşAvcısı — Ücretsiz GitHub + Telegram Canlı Bilet Takip Paneli

Bu proje, **hiçbir sunucu ücreti ödemeden** GitHub Actions + GitHub Pages + SerpApi (ücretsiz kota) + Telegram Bot API ile gerçek gidiş-dönüş uçak bileti fiyatlarını takip eder ve hedef bütçenin altına düştüğünde telefonuna Telegram mesajı atar.

## Proje Dosyaları
- `index.html`: GitHub Pages üzerinde ücretsiz yayınlanan canlı takip paneli (`data/results.json` ve `config.json` dosyalarını okur).
- `config.json`: Takip edeceğin rotalar, kalkış/varış havalimanları, tarih aralığı, tatil gün sayısı ve hedef bütçe (TL).
- `scripts/check_flights.py`: Canlı fiyatları SerpApi (Google Flights) üzerinden sorgulayan ve Telegram mesajı atan Python betiği.
- `.github/workflows/check_flights.yml`: Günde 2 kez (TR 09:00 ve 21:00) otomatik çalışan GitHub Actions görevi.
- `data/results.json` & `data/history.json`: Otomatik güncellenen canlı fiyat ve geçmiş kayıtları.

## 5 Adımda Ücretsiz Kurulum

### 1. Telegram Botu Oluştur
1. Telegram'da **@BotFather** hesabına yazıp `/newbot` komutunu gönder.
2. Botuna bir ad ver ve sana verilen **`TELEGRAM_BOT_TOKEN`** değerini kopyala.
3. Oluşturduğun yeni botu açıp **Başlat / Start** butonuna bas.
4. `CHAT_ID` değerini öğrenmek için Telegram'da **@userinfobot** hesabına yaz; dönen sayısal kimlik senin **`TELEGRAM_CHAT_ID`** değerindir.

### 2. Ücretsiz SerpApi Anahtarı Al
1. `serpapi.com` üzerinden ücretsiz hesap aç (kredi kartı gerekmez, **ayda 250 ücretsiz arama**).
2. Dashboard'daki API Key değerini **`SERPAPI_KEY`** olarak kopyala.

> **Kota İpucu:** 3 rota × günde 2 kontrol = günde 6 arama = ayda ~180 arama (250 ücretsiz kotanın altında kalır). Daha fazla rota eklersen `.github/workflows/check_flights.yml` içindeki `cron` ifadesini günde 1 kez (`0 6 * * *`) olacak şekilde ayarlayabilirsin.

### 3. GitHub Deposu Oluştur & Dosyaları Yükle
1. GitHub'da yeni bir **Public** (herkese açık — GitHub Actions ücretsizdir) depo oluştur.
2. Bu klasördeki tüm dosyaları (`.github/` klasörü dahil) depoya yükle.

### 4. GitHub Secrets Ekle
Depoda **Settings → Secrets and variables → Actions → New repository secret** yolunu izleyip şu 3 gizli anahtarı ekle:
- `SERPAPI_KEY`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

### 5. GitHub Pages & İlk Test Çalıştırması
1. **Settings → Pages** altında Source olarak **Deploy from a branch** → `main` / `/ (root)` seçip kaydet. Panelin `https://KULLANICI_ADIN.github.io/DEPO_ADIN/` adresinde açılır.
2. **Actions** sekmesine gir, **Uçak Bileti Takip ve Telegram Bildirimi** iş akışını seçip **Run workflow** butonuna bas.
3. İlk çalıştırmadan sonra canlı fiyatlar panele düşer ve hedef altı fırsat varsa Telegram'a mesaj gelir.

## Yerelde Hızlı Test
```bash
pip install -r scripts/requirements.txt
python scripts/check_flights.py --dry-run
```
