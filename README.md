# AWS-WEBse Crypto Intelligence Service

Python tabanlı bu servis, kripto piyasası ve haber kaynaklarından veri toplayıp doğrulayan, JSON tabanlı depolama yapan ve GPT Action entegrasyonu için güvenli uçlar sunan bir mimari sağlar. Bybit, Binance ve CoinMarketCap API’lerinden piyasa verisi çekerken; CoinDesk, The Block, Cointelegraph gibi yayınlardan RSS/HTML ile haber derlemesi yapar, olay kümeleri üretir ve tüm çıktıları Vercel Blob/S3 uyumlu depoda saklar.

## Özellikler
- **Piyasa Snapshot’ları**: Çoklu borsa, çoklu sembol ve değişken periyotta normalize OHLC+kapanış verileri.
- **Haber Toplayıcı**: RSS öncelikli, gerekirse HTML fallback, robots.txt uyumlu, site başına hız limiti 0.5 QPS.
- **Çok-kaynak teyit**: RapidFuzz benzerliği, NER ipuçları ve kaynak ağırlıkları ile skorlanan kümeler.
- **Depolama**: İlişkisel DB yok; tüm çıktılar `news/`, `market/`, `logs/` altında JSON olarak tutulur, TTL rotasyonu desteklenir.
- **Güvenlik**: Tüm POST uçları `X-Signature` başlığı ile HMAC-SHA256 doğrulaması ister, CORS izinli originlere sınırlıdır.
- **Gözlemlenebilirlik**: structlog tabanlı JSON loglar, request-id bağlamı ve latency ölçümleri ile.

## Hızlı Kurulum
1. Python 3.11 ortamı oluşturun ve bağımlılıkları kurun:
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Ortam değişkenlerini ayarlayın:
   ```bash
   cp .env.example .env
   # HMAC_SHARED_SECRET ve API anahtarlarını doldurun
   ```
3. Geliştirme sırasında JSON kayıtları `.var/blob-store/` altında tutulur.
4. Sağlık kontrolü için yerel fonksiyonu çalıştırın (örnek):
   ```bash
   HMAC_SHARED_SECRET=localsecret pytest -k health
   ```

## Testler
- Hızlı duman testi:
  ```bash
  HMAC_SHARED_SECRET=localsecret pytest
  ```
- Testler async olduğundan `pytest-asyncio` otomatik yüklenir.

## Vercel Dağıtımı
1. `.env` içindeki üretim değerlerini (API anahtarları, Blob erişimi, HMAC) Vercel Project Environment’a ekleyin.
2. `vercel deploy` komutuyla yayınlayın; `vercel.json` Python 3.11 runtime ve haftalık temizlik cron’unu (`/api/admin_cleanup`, Pazartesi 03:00 UTC) ayarlar.
3. Uzun süren işler için endpointler kısa, idempotent parçalar halinde tasarlanmıştır.

## Depolama Seçenekleri
- **Local (Development)**: `.var/blob-store/` dizini otomatik oluşturulur.
- **Vercel Blob/S3**: `BLOB_BASE_URL`, `BLOB_ACCESS_KEY`, `BLOB_SECRET_KEY`, `BLOB_BUCKET` değişkenlerini doldurun. İsteğe göre `_list` uçlu basit HTTP yetkilendirmesi veya önceden imzalı URL’lerle entegrasyon sağlanabilir.
- Her kayıt meta verisinde `created_at`, `ttl_days`, `schema_version` alanları bulunur.

## API Uçları
- `GET /api/health`
  ```json
  {"status": "ok", "time": "2025-09-28T00:00:00Z", "version": "0.1.0"}
  ```
- `POST /api/market_fetch`
  ```json
  {
    "exchanges": ["bybit", "binance", "cmc"],
    "symbols": ["BTCUSDT", "SOLUSDT"],
    "granularity": "1h",
    "limit": 200
  }
  ```
- `POST /api/news_fetch`
  ```json
  {
    "sources": ["coindesk", "cryptopanic", "messari"],
    "since": "2025-09-28T00:00:00Z",
    "max_per_source": 50
  }
  ```
- `POST /api/analyze_news`
  ```json
  {
    "items": [/* NewsItem listesi */],
    "confirm_window_minutes": 180,
    "similarity_threshold": 0.82
  }
  ```
- `GET /api/store_list?prefix=news/&limit=50`
- `POST /api/admin_cleanup` (HMAC imzalı; `{"dry_run": true}` desteklenir)

Tüm POST çağrıları için:
```
X-Signature: HMAC_SHA256(body, HMAC_SHARED_SECRET)
Content-Type: application/json
```

## GPT Action Manifest Örneği
```json
{
  "schema_version": "v1",
  "name_for_human": "AWS-WEBse Crypto Service",
  "name_for_model": "aws_webse",
  "description_for_model": "Fetch crypto market snapshots, aggregate news, confirm multi-source events.",
  "auth": {
    "type": "custom",
    "authorization_type": "x-signature",
    "verification_tokens": {"hmac_secret": "${HMAC_SHARED_SECRET}"}
  },
  "api": {
    "type": "openapi",
    "url": "https://your-domain/.well-known/openapi.json"
  }
}
```

OpenAPI şeması `src/schemas.py` içindeki `build_openapi_schema()` fonksiyonuyla dinamik olarak üretilebilir.

## İzleme ve Loglama
- Tüm uçlar `structlog` ile JSON loglama yapar; request-id, latency, item sayısı kayıt altına alınır.
- Log objeleri hem stdout hem de `logs/{yyyy-mm-dd}/{request_id}.json` anahtarlarına yazılmaya hazırdır (ek geliştirme için şablon sağlanmıştır).

## Uyum & Etik Notlar
- Kod başındaki banner’da belirtildiği üzere yalnızca kamuya açık içerik işlenir.
- `urllib.robotparser` kullanımı ile robots.txt kurallarına uyulur; yasaklı sayfalara erişilmez.
- Hız limitleri (token bucket) ile hedef siteler üzerinde aşırı yük oluşturulmaz.
- HTML kazıma yalnızca RSS bulunamadığında devreye girer.

## Sonraki Adımlar
1. Ürün ortamı için Secrets Manager veya Vercel Env’e gizli anahtarların aktarılması.
2. Vercel Blob veya S3 tarafında `_list`, `PUT`, `DELETE` uçlarının yetkilendirmesinin test edilmesi.
3. GPT Action manifestinin OpenAI’e kaydedilmesi ve HMAC doğrulamasının manuel test edilmesi.
