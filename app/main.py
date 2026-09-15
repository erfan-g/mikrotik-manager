import logging

from fastapi import Depends, FastAPI

from app.api.routers import main_router
from app.core.security import verify_api_key
from app.core.settings import settings
from app.db.database import engine
from app.models import models


def configure_logging() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
    )


TAGS_METADATA = [
    {
        "name": "system",
        "description": "سیستم و بررسی سلامت سرویس API.",
    },
    {
        "name": "mikrotiks",
        "description": (
            "مدیریت دستگاه‌های MikroTik، بررسی اتصال و سلامت RouterOS API، "
            "سرویس User Manager v7 و ثبت snapshotهای دسته‌ای کاربران دستگاه."
        ),
    },
    {
        "name": "packages",
        "description": (
            "کاتالوگ سراسری بسته‌های اینترنتی. بسته‌ها یک‌بار تعریف می‌شوند و Profile / Limitation متناظر "
            "با آن‌ها هنگام اعمال شارژ یا همگام‌سازی روی دستگاه مقصد ایجاد می‌گردد."
        ),
    },
    {
        "name": "users",
        "description": (
            "مدیریت کاربران محلی (همگام‌شده با BPMS)، نگاشت کاربر به روترها (mappings)، "
            "استعلام سهمیه و مصرف زنده، تغییر گذرواژه، قطع و مشاهده نشست‌ها و تنظیمات دسترسی."
        ),
    },
    {
        "name": "internet",
        "description": (
            "اعمال و شارژ بسته اینترنت با کلید یکتای Idempotency (`request_id`)، مشاهده فهرست شارژها، "
            "استعلام وضعیت شارژ، تلاش مجدد (retry) و حذف رکوردهای شارژ."
        ),
    },
    {
        "name": "sync",
        "description": (
            "فرآیندهای همگام‌سازی و reconciliation بین پایگاه‌داده و روترهای MikroTik. "
            "بازیابی کاربران و بسته‌های معتبر روی روتر و ثبت snapshot مصرف."
        ),
    },
    {
        "name": "logs",
        "description": "مشاهده و جستجوی لاگ‌های عملیاتی، تغییرات وضعیت و رخدادهای خطا در سامانه.",
    },
]

API_DESCRIPTION = """
### سامانه مدیریت اینترنت و واسط اتصال BPMS به MikroTik User Manager v7

این واسط نرم‌افزاری امکان یکپارچه‌سازی سامانه‌های سازمانی (مانند BPMS یا اتوماسیون اداری) با روترهای MikroTik (سرویس User Manager v7) را فراهم می‌آورد.

---

### ویژگی‌های کلیدی
- **کاتالوگ سراسری بسته‌ها (Global Catalog):** بسته‌ها مستقل از روترها تعریف شده و Profile / Limitation آنها هنگام اولین شارژ روی روتر مربوطه ایجاد می‌شود.
- **شارژ تکرارناپذیر (Idempotent Charging):** با استفاده از `request_id` یکتا، هیچ شارژی دوبار اعمال نخواهد شد.
- **شناسایی مغایرت‌ها (Conflict Detection):** تغییرات دستی انجام‌شده روی روتر توسط snapshotها کشف و ثبت می‌شوند.
- **پشتیبانی از شناسه‌های داخلی و خارجی:** امکان استفاده از `user_id` داخلی یا `bpms_user_id` سازمانی، و همچنین `package_id` یا `package_code`.
- **همگام‌سازی، بازیابی و رفع مغایرت (Reconciliation):** اصلاح مغایرت‌های دستی روتر و بازیابی کاربران و بسته‌های فعال در صورت خرابی یا جایگزینی روتر.

---

### قواعد عمومی درخواست‌ها
1. تمام بدنه‌های `POST`، `PUT` و `PATCH` در قالب `application/json` ارسال می‌شوند.
2. در درخواست‌های ویرایش (`PUT` و `PATCH`) حداقل یک فیلد باید ارسال شود.
3. در شارژ اینترنت، از هر جفت شناسه (`user_id` یا `bpms_user_id`) و (`package_id` یا `package_code`) فقط یکی را ارسال کنید.
4. **احراز هویت (Authentication):** تمام مسیرهای `/api/*` محافظت‌شده بوده و نیازمند کلید معتبر در هدر `X-API-Key` یا `Authorization: Bearer <key>` هستند. اندپوینت `/health` جهت پایش سلامت عمومی است.
"""


def create_app() -> FastAPI:
    configure_logging()

    app = FastAPI(
        title="MikroTik / BPMS Internet Management API",
        version="0.2.0",
        description=API_DESCRIPTION,
        openapi_tags=TAGS_METADATA,
    )

    @app.on_event("startup")
    def on_startup() -> None:
        # The project is still in development, so the schema is created
        # directly. Introduce migrations before the first real deployment.
        models.Base.metadata.create_all(bind=engine)

    @app.get(
        "/health",
        tags=["system"],
        summary="بررسی سلامت سیستم | Health Check",
        description="بررسی در دسترس بودن API و وضعیت اولیه سرویس بدون نیاز به ورودی یا احراز هویت.",
    )
    def health() -> dict[str, str]:
        return {"status": "ok", "app": settings.app_name}

    app.include_router(
        main_router,
        prefix="/api",
        dependencies=[Depends(verify_api_key)],
    )
    return app


app = create_app()
