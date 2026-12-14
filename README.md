# مرجع دارایی‌های IT

سامانه تحت وب داخلی برای ثبت و مدیریت تجهیزات IT شعب: دارایی‌ها، رابط‌های شبکه (IP/MAC)، سابقه بررسی،
گزارش‌ها، کاربران و QR روی دستگاه‌ها. ساخته‌شده با Django و Bootstrap، تاریخ و ساعت شمسی، و بدون نیاز به اینترنت.

> ⚠️ این پروژه اطلاعات حساس زیرساخت را نگه می‌دارد. مخزن را **Private** نگه دارید و `db.sqlite3`، `.env` و فایل‌های اسکن را هرگز commit نکنید (در `.gitignore` هستند).

## اجرا (Windows / CMD)

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        (و مقادیر را پر کنید)
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

سپس `http://127.0.0.1:8000/` را باز کنید. تست‌ها: `python manage.py test`

## تنظیمات `.env`

| متغیر | توضیح |
|---|---|
| `DJANGO_SECRET_KEY` | کلید مخفی (برای هر محیط یکتا) |
| `DJANGO_DEBUG` | `True` فقط در توسعه |
| `DJANGO_ALLOWED_HOSTS` | مثل `127.0.0.1,localhost` |
| `SITE_BASE_URL` | آدرس نهایی و ثابت سرور که داخل QR چاپ می‌شود |

## ساختار

- `inventory/` شعب، دارایی‌ها، رابط‌های شبکه، بررسی‌ها، کاربران، QR، گزارش امنیتی
- `reports/` داشبورد، گزارش‌ها، خروجی CSV
- `templates/`، `static/` رابط کاربری (Bootstrap RTL، وزیرمتن، انتخابگر تاریخ شمسی؛ همه محلی)
- `docs/` نقشه راه و راهنمای امنیتی

## دسترسی‌ها (خلاصه)

- فقط **ادمین‌های اصلی IT** (`createsuperuser`) به همه‌چیز دسترسی دارند و کاربر می‌سازند.
- کاربران عادی را فقط ادمین می‌سازد و فقط **دستگاه‌هایی** را می‌بینند که برایشان تعیین شده؛ آن هم نمای کوتاه‌شده.
- هیچ‌کس بدون حساب تعریف‌شده، حتی مالک دستگاه، به هیچ اطلاعاتی دسترسی ندارد.

جزئیات: `docs/SECURITY.md`. برنامه ادامه کار: `docs/ROADMAP.md`.

## دستورهای مفید

```
python manage.py import_assets فایل.csv --branch "نام شعبه"            # بررسی بدون ذخیره
python manage.py import_assets فایل.csv --branch "نام شعبه" --commit    # ذخیره
```
