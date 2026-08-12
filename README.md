# SMS Gateway

Android telefon orqali SMS yuboruvchi shlyuz. Mijoz tizimi API'ga so'rov
yuboradi, telefondagi ilova uni oladi va oddiy SIM karta orqali SMS jo'natadi.

```
Mijoz ilova ──POST /api/v1/sms──▶ Backend (navbat)
                                      │
                          GET /device/poll (har 10s)
                                      ▼
                              Android ilova
                                      │
                          SmsManager.sendMultipartTextMessage()
                                      ▼
                                 SIM karta ──▶ Abonent
                                      │
                          POST /device/report (sent / delivered / failed)
                                      ▼
                                  Backend
```

## Tarkibi

| Papka | Nimasi |
|---|---|
| [backend/](backend/) | FastAPI server: navbat, autentifikatsiya, limitlar, status |
| [android/](android/) | Kotlin ilova: polling servisi, SMS yuborish, hisobot |

## 1. Backendni ishga tushirish

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Mijoz uchun API kalit va telefon uchun token yarating:

```bash
cd backend && .venv/bin/python admin.py key-add "Mening ilovam" --limit 500
```

```bash
cd backend && .venv/bin/python admin.py device-add "Ish telefoni" --limit 60
```

Tokenlar faqat bir marta ko'rsatiladi — bazada faqat SHA-256 hash saqlanadi.
Nusxalab qo'ying.

Serverni ishga tushirish (`0.0.0.0` — telefon lokal tarmoqdan ulanishi uchun):

```bash
cd backend && .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Interaktiv hujjat: `http://localhost:8000/docs`

## 2. Telefonsiz sinash

Telefon protokolini aynan takrorlaydigan simulyator bor — SMS yubormaydi,
ekranga chiqaradi:

```bash
cd backend && .venv/bin/python simulate_phone.py --url http://127.0.0.1:8000 --token dv_SIZNING_TOKEN
```

Xato holatlarini sinash uchun `--fail-rate 0.3` qo'shing.

Boshqa terminalda SMS yuboring:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/sms -H "X-API-Key: sk_SIZNING_KALIT" -H "Content-Type: application/json" -d '{"phone":"+998901234567","text":"Salom"}'
```

## 3. APK'ni yig'ish va o'rnatish

```bash
cd android && ./gradlew assembleDebug
```

APK: `android/app/build/outputs/apk/debug/app-debug.apk`

Telefonga o'rnatish (USB debugging yoqilgan bo'lsin):

```bash
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
```

Ilovada:
1. **Server manzili** — kompyuteringizning lokal IP'si, masalan `http://192.168.1.10:8000`
   (`hostname -I` bilan bilib oling). `localhost` ishlamaydi — u telefonning
   o'zini bildiradi.
2. **Qurilma tokeni** — `admin.py device-add` bergan `dv_...` token.
3. **Ulanishni tekshirish** — SMS yubormasdan sozlamalarni tekshiradi.
4. **Batareya cheklovini olib tashlash** — busiz Android servisni uxlatib qo'yadi
   va SMS'lar kechikadi. Majburiy.
5. **Ishga tushirish** — SMS ruxsatini so'raydi va servisni yoqadi.

## API

Barcha mijoz so'rovlariga `X-API-Key` sarlavhasi kerak.

| Metod | Yo'l | Vazifa |
|---|---|---|
| `POST` | `/api/v1/sms` | Bitta SMS'ni navbatga qo'yadi |
| `POST` | `/api/v1/sms/bulk` | Ko'p SMS (bir so'rovda 100 tagacha) |
| `GET` | `/api/v1/sms/{uid}` | Bitta xabar holati |
| `GET` | `/api/v1/sms?status=pending` | Ro'yxat |
| `DELETE` | `/api/v1/sms/{uid}` | Yuborilmagan xabarni bekor qilish |
| `GET` | `/health` | Navbat va qurilmalar holati (kalitsiz) |

Qurilma endpointlari `X-Device-Token` talab qiladi: `/api/v1/device/poll`,
`/report`, `/heartbeat`.

### Xabar holatlari

`pending` → `claimed` → `sent` → `delivered`

Xato bo'lsa `pending` ga qaytadi va qayta uriniladi; `SMS_MAX_ATTEMPTS`
tugagach `failed`.

### Takroriy so'rovlardan himoya

`client_ref` bering — bir xil kalit va bir xil `client_ref` bilan qayta
so'rov yuborilsa yangi SMS yaratilmaydi, mavjudi qaytariladi. Tarmoq uzilib
so'rov ikki marta ketganda bir xil SMS ikki marta bormaydi.

```json
{"phone": "+998901234567", "text": "Kod: 4821", "client_ref": "order-1024"}
```

## Muhim cheklovlar

- **Play Store.** `SEND_SMS` ruxsati Play Store'da qattiq cheklangan. Ilovani
  APK sifatida to'g'ridan-to'g'ri o'rnating; Play Store'ga joylash deyarli
  imkonsiz.
- **Operator bloklashi.** Ko'p SMS yuborilsa operator SIM'ni spam deb bloklashi
  mumkin. Har bir qurilma uchun soatlik limit qo'yilgan (standart 60), SMS'lar
  orasida 2 soniya tanaffus bor. Real limitni operatoringiz bilan aniqlang.
- **Telefon doim yoqiq turishi kerak** — quvvatda va internetda. Batareya
  optimizatsiyasi albatta o'chirilgan bo'lsin.
- **HTTP shifrlanmagan.** Lokal tarmoq uchun shunday sozlangan. Serverni
  internetga chiqarsangiz HTTPS qo'ying (nginx + Let's Encrypt) va
  `android/app/src/main/res/xml/network_security_config.xml` faylini o'chiring —
  aks holda qurilma tokeni ochiq matnda uzatiladi.
- **SQLite** kichik yuklama uchun yetarli. Kuniga minglab SMS bo'lsa yoki bir
  nechta telefon ishlatilsa, PostgreSQL'ga o'ting (`SMS_DATABASE_URL`).

## Sozlamalar

`backend/.env.example` faylini `.env` deb nusxalang. Barcha o'zgaruvchilar
`SMS_` prefiksi bilan.

## Boshqaruv

```bash
cd backend && .venv/bin/python admin.py list
```

```bash
cd backend && .venv/bin/python admin.py disable device 1
```
