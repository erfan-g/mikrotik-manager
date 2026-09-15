# معماری سامانه مدیریت اینترنت MikroTik

این سند معماری فنی، ساختار لایه‌ای، جریان داده و دیاگرام‌های تعاملی پروژه را تشریح می‌کند.

---

## ۱. نمای کلی معماری سامانه (System Architecture Diagram)

دیاگرام زیر ساختار لایه‌ای نرم‌افزار، نحوه اتصال کلاینت‌ها، لایه امنیت، سرویس‌های کسب‌وکار و ارتباط سخت‌افزاری با روترهای MikroTik را نمایش می‌دهد:

```mermaid
flowchart TD
    subgraph Clients["۱. لایه کلاینت‌ها و سامانه‌های متصل‌شونده"]
        BPMS["سامانه BPMS و اتوماسیون اداری"]
        Portal["پورتال کاربران و سامانه CRM"]
        AdminDev["ابزارهای توسعه و مدیریت: Swagger UI / Postman / cURL"]
        Monitoring["سرویس‌های مانیتورینگ: Docker / Kubernetes Probes"]
    end

    subgraph SecurityGateway["۲. لایه ورود و امنیت (Security & Gateway)"]
        HealthRoute["مسیر عمومی /health (بدون احراز هویت)"]
        AuthMiddleware["ماژول امنیت verify_api_key با الگوریتم زمان‌ثابت"]
        HeaderCheck{"اعتبارسنجی هدرها: X-API-Key یا Authorization: Bearer"}
    end

    subgraph APILayer["۳. لایه روت‌ها و کنترلرها (app/api/routers)"]
        R_Mikrotik["دستگاه‌های میکروتیک: /api/mikrotiks"]
        R_Package["کاتالوگ بسته‌ها: /api/packages"]
        R_User["مدیریت کاربران و نشست‌ها: /api/users"]
        R_Internet["شارژ اینترنت با کلید یکتا: /api/internet"]
        R_Sync["همگام‌سازی و بازیابی: /api/sync"]
        R_Log["لاگ‌ها و رویدادها: /api/logs"]
    end

    subgraph ServiceLayer["۴. لایه منطق کسب‌وکار (app/services)"]
        S_Charge["سرویس شارژ (charge_service)\nتضمین عدم تکرار (Idempotency)\nمدیریت تراکنش"]
        S_User["سرویس کاربران (user_service)\nنگاشت سازمانی به روتر\nمدیریت سهمیه و تغییر گذرواژه"]
        S_Usage["سرویس مصرف و پایش (usage_service)\nکش اسنپ‌شات (Usage Snapshots)\nموتور کشف مغایرت (Conflict Engine)"]
        S_Sync["سرویس همگام‌سازی (sync_service)\nبازیابی در بحران (DR)\nرفع مغایرت‌ها (Reconciliation)"]
        S_Device["سرویس دستگاه‌ها (device_service)\nپایش اتصال و ثبت روترها"]
        S_Log["سرویس لاگ و حسابرسی (log_service)"]
    end

    subgraph DataLayer["۵. پایگاه‌داده رابطه‌ای (PostgreSQL)"]
        DB_Devices[("جدول devices")]
        DB_Packages[("جدول packages")]
        DB_Users[("جدول users & user_device_mappings")]
        DB_Charges[("جدول charge_requests")]
        DB_Snapshots[("جدول usage_snapshots")]
        DB_Logs[("جدول audit_logs")]
    end

    subgraph MikroTikIntegration["۶. کلاینت تخصصی روتر (UserManagerClient)"]
        RetryLogic["مکانیزم Retry با Exponential Backoff"]
        RouterOS_API["ارتباط امن با RouterOS API (پورت 8728/8729)"]
    end

    subgraph HardwareLayer["۷. روترهای فیزیکی MikroTik RouterOS v7"]
        subgraph RouterOS["سرویس User Manager v7"]
            UM_Users["/user-manager/user (حساب‌ها)"]
            UM_Profiles["/user-manager/profile (پروفایل‌ها)"]
            UM_Limits["/user-manager/limitation (محدودیت سرعت و حجم)"]
            UM_Sessions["/user-manager/session (نشست‌های فعال)"]
            UM_Schedulers["/system/scheduler (انقضای خودکار)"]
        end
    end

    %% تعامل کلاینت‌ها با درگاه ورودی
    Monitoring -->|GET /health| HealthRoute
    BPMS -->|HTTPS + X-API-Key| AuthMiddleware
    Portal -->|HTTPS + Bearer| AuthMiddleware
    AdminDev -->|HTTPS + API-Key| AuthMiddleware

    %% اعتبارسنجی
    AuthMiddleware --> HeaderCheck
    HeaderCheck -->|کلید معتبر| APILayer
    HeaderCheck -->|کلید نامعتبر یا خالی| Reject["HTTP 401 Unauthorized"]

    %% اتصال کنترلرها به سرویس‌ها
    R_Mikrotik --> S_Device
    R_Package --> S_Charge
    R_User --> S_User
    R_User --> S_Usage
    R_Internet --> S_Charge
    R_Sync --> S_Sync
    R_Log --> S_Log

    %% اتصال سرویس‌ها به پایگاه داده
    S_Device <--> DB_Devices
    S_User <--> DB_Users
    S_Charge <--> DB_Charges
    S_Charge <--> DB_Packages
    S_Usage <--> DB_Snapshots
    S_Sync <--> DB_Users
    S_Log --> DB_Logs

    %% ارتباط سرویس‌ها با کلاینت میکروتیک
    S_Charge --> UserManagerClient
    S_User --> UserManagerClient
    S_Usage --> UserManagerClient
    S_Sync --> UserManagerClient
    S_Device --> UserManagerClient

    UserManagerClient --> RetryLogic
    RetryLogic --> RouterOS_API
    RouterOS_API <--> RouterOS
```

---

## ۲. دیاگرام توالی فرآیند شارژ تکرارناپذیر (Idempotent Charging Sequence)

این دیاگرام توالی دقیق یک درخواست شارژ از زمان ارسال توسط BPMS تا اعمال روی سخت‌افزار و ثبت در دیتابیس را نشان می‌دهد:

```mermaid
sequenceDiagram
    autonumber
    actor Client as سامانه کلاینت (BPMS / CRM)
    participant Auth as فیلتر احراز هویت (Security)
    participant API as کنترلر شارژ (/api/internet/charge)
    participant Service as سرویس شارژ (ChargeService)
    participant DB as پایگاه‌داده (PostgreSQL)
    participant ClientMK as کلاینت میکروتیک (UserManagerClient)
    participant Router as روتر MikroTik RouterOS v7

    Client->>Auth: POST /api/internet/charge (هدر X-API-Key و شناسه request_id)
    alt کلید غایب یا نامعتبر است
        Auth-->>Client: 401 Unauthorized (با هدر WWW-Authenticate)
    else کلید معتبر است
        Auth->>API: انتقال درخواست تأییدشده به کنترلر
        API->>Service: فراخوانی charge(db, payload)
        Service->>DB: بررسی وجود request_id در جدول charge_requests

        alt درخواست تکراری است (Idempotency Hit)
            DB-->>Service: بازگرداندن رکورد شارژ قبلی
            Service-->>Client: بازگرداندن پاسخ قبلی بدون تغییر مجدد روتر
        else درخواست جدید است
            Service->>DB: ایجاد رکورد با وضعیت pending
            Service->>ClientMK: تطبیق یا ایجاد Profile و Limitation متناظر بسته
            ClientMK->>Router: استعلام و ایجاد /user-manager/profile و limitation
            Router-->>ClientMK: تأیید پیکربندی بسته روی دستگاه
            
            Service->>ClientMK: تخصیص Profile به کاربر و زمان‌بندی غیرفعال‌سازی
            ClientMK->>Router: انتساب /user-manager/user-profile و ساخت Scheduler
            
            alt روتر در دسترس نیست یا با خطا مواجه شد
                Router-->>ClientMK: خطای اتصال یا قطعی روتر
                ClientMK-->>Service: خطای MikrotikConnectionError
                Service->>DB: علامت‌گذاری شارژ به عنوان failed و Rollback دیتابیس
                Service-->>Client: 502 Bad Gateway (عدم توانایی برقراری ارتباط با روتر)
            else عملیات با موفقیت انجام شد
                Router-->>ClientMK: تایید اعمال پروفایل و نشست
                Service->>DB: به‌روزرسانی شارژ به وضعیت success
                Service->>DB: ثبت لاگ موفقیت در audit_logs
                Service-->>Client: 200 OK (جزییات شارژ، حجم و انقضا)
            end
        end
    end
```

---

## ۳. شرح تفصیلی لایه‌های معماری

### ۳.۱. لایه امنیت و درگاه ورودی (`app/core/security.py`)
- **احراز هویت دوگانه:** پشتیبانی هم‌زمان از هدر `X-API-Key` و هدر استاندارد `Authorization: Bearer <token>`.
- **مقاومت در برابر Timing Attack:** استفاده از `secrets.compare_digest` جهت جلوگیری از تحلیل زمانی برای حدس‌زدن کلیدها.
- **چرخش بدون قطعی کلیدها (Key Rotation):** پشتیبانی از چندین کلید معتبر از طریق متغیر محیطی `API_KEYS`.
- **تفکیک مسیرهای عمومی:** مسیر `/health` بدون احراز هویت باز است تا پروب‌های Docker و Kubernetes دچار مشکل نشوند.
- **یکپارچگی با Swagger UI:** فعال‌بودن دکمه سبز **Authorize** در مسیر `/docs` با هر دو روش API Key و Bearer.

### ۳.۲. لایه وب و کنترلرها (`app/api/routers/`)
- پیاده‌سازی‌شده با **FastAPI** جهت اعتبارسنجی ورودی‌ها با **Pydantic** و تولید خودکار مستندات OpenAPI.
- تقسیم منطقی به ۶ روتر: `mikrotiks`، `packages`، `users`، `internet`، `sync` و `logs`.

### ۳.۳. لایه منطق کسب‌وکار (`app/services/`)
- **`charge_service.py`:** مدیریت اتمیک شارژ با کلید یکتای `request_id` و پیشگیری کامل از دوبار شارژ شدن.
- **`user_service.py`:** نگاشت کاربران سازمانی به کاربران روتر، مدیریت رمز عبور، فعال/غیرفعال‌سازی و مدیریت نشست‌ها. در صورت عدم دسترسی به میکروتیک، تراکنش دیتابیس Rollback شده و خطای صریح ۵۰۲ بازگردانده می‌شود.
- **`usage_service.py`:** الگوی کش اسنپ‌شات برای جلوگیری از ترافیک سنگین به روتر و کشف مغایرت‌های تنظیماتی روتر با پایگاه‌داده در زمان استعلام وضعیت (Refresh) یا ثبت اسنپ‌شات.
- **`sync_service.py`:** همگام‌سازی دوطرفه، بازیابی سیستم در شرایط بحران (Disaster Recovery) و رفع خودکار مغایرت‌ها (Reconciliation)؛ بازگرداندن پروفایل مصوب به روتر و بازتنظیم زمان‌بند انقضا در صورت بروز هرگونه دستکاری دستی در روتر.
- **`device_service.py`:** ثبت، اعتبارسنجی و بررسی سلامت روترها.
- **`log_service.py`:** ثبت سابقه رویدادها، تغییرات و هشدارهای امنیتی در جدول `audit_logs`.

### ۳.۴. لایه اتصال سخت‌افزاری (`app/services/mikrotik_client.py`)
- **کلاس `UserManagerClient`:** واسط اختصاصی اتصال به RouterOS API (پورت‌های 8728 و 8729 برای SSL).
- **مکانیزم تاب‌آوری (Resilience):** منطق تلاش مجدد (Retry) با Exponential Backoff برای کنترل ناپایداری‌های موقت شبکه.
- **جداسازی خطاها:** تبدیل خطاهای سخت‌افزاری به `MikrotikConnectionError` و در نتیجه بازگشت کد خطای تمیز `502 Bad Gateway` به سمت کلاینت.

### ۳.۵. لایه ذخیره‌سازی داده (PostgreSQL)
- **`devices`:** مشخصات روترها، آدرس IP و پورت API.
- **`packages`:** کاتالوگ سراسری بسته‌ها (حجم، اعتبار، محدودیت سرعت و تعداد نشست همزمان).
- **`users` و `user_device_mappings`:** مشخصات هویتی کاربران و نگاشت شناسه `bpms_user_id` به دستگاه مقصد.
- **`charge_requests`:** تاریخچه و وضعیت شارژها با کلید تکرارناپذیر `request_id`.
- **`usage_snapshots`:** اسنپ‌شات‌های مصرف برای رسم نمودار و کشف مغایرت.
- **`audit_logs`:** لاگ‌های عملیاتی و حسابرسی سامانه.
