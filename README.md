# Umidjon AI

Telegramdagi navbatchi yordamchi. Matnli murojaatlar PostgreSQL bazasida saqlanadi. Navbatchilik yoqilganda bot xabarni qabul qilganini bildiradi. Qaytganingizda /admin orqali yozganlar va suhbatlar tarixini oching.

## Windows 11

Arxivni `C:\PersonalAI` ichiga oching. PostgreSQL’da `personalai` bazasini yarating yoki mavjud bazani ishlating.

```powershell
cd C:\PersonalAI\UmidjonAI
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

`.env` faylida BotFather tokenini `BOT_TOKEN` ga, o‘zingizning raqamli Telegram ID’ingizni `ADMIN_ID` ga yozing. `DATABASE_URL` dagi foydalanuvchi nomi, parol va portni PostgreSQL sozlamalaringizga moslang. Telegram Business ulangan bo‘lsa `BUSINESS_ENABLED=true` ni qo‘ying.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe main.py
```

## Suhbatni tekshirish

1. Admin akkauntda botni shaxsiy chatda oching va `/admin` yuboring. Sozlamalar tugmasi navbatchilik rejimini almashtiradi. Dastlab navbatchilik yoqilgan.
2. Boshqa akkauntdan botga matn yozing. Bot xabarni saqlab, navbatchilik javobini yuboradi.
3. Admin menyusida **Men yo‘qligimda** ni oching va yuboruvchini tanlang. Eski va yangi xabar tugmalari orqali suhbatni o‘qing.
4. **Suhbatlar tarixi** bo‘limida avvalgi versiyada saqlangan suhbatlar ham ko‘rinadi. **Men yo‘qligimda** bo‘limi yangilangan versiyada navbatchilik payti kelgan deb belgilangan suhbatlarni ko‘rsatadi.
5. Admin shaxsiy bot chatiga javob yuborish uchun `/send TELEGRAM_ID xabar` buyrug‘idan foydalanishi mumkin.
