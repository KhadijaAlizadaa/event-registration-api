# Event Registration API

Tədbirlərə qeydiyyat üçün sadə REST API.

**Texnologiyalar:** Python 3.10+, FastAPI, SQLite (daxili `sqlite3` modulu).

## İşə salınması

```bash
git clone https://github.com/KhadijaAlizadaa/event-registration-api.git
cd event-registration-api

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

uvicorn main:app --reload
```

API `http://127.0.0.1:8000` ünvanında işləyir. Verilənlər bazası (`events.db`) ilk işə salınmada avtomatik yaranır.
İnteraktiv sənədləşmə: `http://127.0.0.1:8000/docs`

Testləri işə salmaq üçün: `python -m pytest -q`

## Endpoint-lər və nümunə sorğular

### 1. POST /events — yeni tədbir yaradır

```bash
curl -X POST http://127.0.0.1:8000/events \
  -H "Content-Type: application/json" \
  -d '{"name": "Python Meetup", "date": "2026-12-31T18:00:00", "capacity": 2}'
```

Cavab `201 Created`:

```json
{"id": 1, "name": "Python Meetup", "date": "2026-12-31T18:00:00", "capacity": 2}
```

### 2. POST /events/{id}/registrations — qeydiyyat

```bash
curl -X POST http://127.0.0.1:8000/events/1/registrations \
  -H "Content-Type: application/json" \
  -d '{"name": "Əli Məmmədov", "email": "ali@example.com"}'
```

Cavab `201 Created`:

```json
{"id": 1, "event_id": 1, "name": "Əli Məmmədov", "email": "ali@example.com"}
```

### 3. GET /events/{id} — tədbir məlumatı

```bash
curl http://127.0.0.1:8000/events/1
```

Cavab `200 OK`:

```json
{
  "id": 1, "name": "Python Meetup", "date": "2026-12-31T18:00:00",
  "capacity": 2, "registered_count": 1, "remaining_spots": 1
}
```

## Xəta cavabları

Bütün xətalar `{"error": "qısa izah"}` formatındadır.

| Status | Hansı hallarda |
|--------|----------------|
| 404 | Verilən ID-yə uyğun tədbir yoxdur |
| 409 | Tədbirdə boş yer qalmayıb **və ya** bu e-poçt ilə həmin tədbirə artıq qeydiyyatdan keçilib |
| 422 | Yanlış / çatışmayan məlumat (boş ad, yanlış tarix, `capacity <= 0`, yanlış e-poçt formatı) |

E-poçt ünvanları kiçik hərfə çevrilərək saxlanılır, yəni `Ali@X.com` və `ali@x.com` eyni ünvan sayılır.

## Əlavə suallara cavablar

### 1. İki nəfər son boş yerə eyni anda qeydiyyatdan keçməyə çalışarsa nə baş verir?

Yalnız biri qeydiyyatdan keçir, digəri `409` xətası alır. Qeydiyyat endpoint-i `BEGIN IMMEDIATE` ilə başlayan bir transaksiya içində işləyir: bu, SQLite-da yazma kilidini dərhal alır, ona görə ikinci sorğu birincinin transaksiyası bitənə qədər gözləyir. Beləliklə "boş yer var?" yoxlaması və `INSERT` bölünməz bir addım kimi icra olunur və iki sorğu eyni boş yeri görə bilmir. Eyni e-poçtla təkrar qeydiyyatın qarşısını isə əlavə olaraq verilənlər bazası səviyyəsində `UNIQUE (event_id, email)` məhdudiyyəti alır. Bunu testdə 3 yerlik tədbirə eyni anda 20 sorğu göndərərək yoxladım: dəqiq 3-ü uğurlu, 17-si rədd edildi.

### 2. 100 000 nəfər bir dəqiqə ərzində qeydiyyata cəhd etsə, ilk hansı problem yaranar?

İlk problem verilənlər bazasında yazma növbəsi olar. Mənim həllimdə hər qeydiyyat yazma kilidi tələb edir və SQLite eyni anda yalnız bir yazıcıya icazə verir; saniyədə təxminən 1 700 sorğu gələndə sorğular növbəyə yığılacaq və timeout xətaları başlayacaq. Həll üçün əvvəlcə SQLite-ı PostgreSQL-ə dəyişərdim, orada `SELECT ... FOR UPDATE` ilə yalnız həmin tədbirin sətri kilidlənir. Sonra yerlərin sayını Redis-də atomik `DECR` əməliyyatı ilə saxlayıb yer qalmayanda sorğunu bazaya çatmadan rədd edərdim, qeydiyyatları isə növbə (queue) vasitəsilə bazaya yazardım. Bundan əlavə, API-ni bir neçə nüsxədə işlədib load balancer və rate limiting əlavə edərdim.

