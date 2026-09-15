"""MikroTik device endpoints (`/api/mikrotiks`)."""

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import (
    DeviceHealth,
    DeviceSnapshotResult,
    InternetStatusRead,
    MikrotikDeviceCreate,
    MikrotikDeviceRead,
    MikrotikDeviceUpdate,
)
from app.services import device_service, usage_service

router = APIRouter()


@router.post(
    "",
    response_model=MikrotikDeviceRead,
    status_code=201,
    summary="ثبت دستگاه جدید | Create Device",
    description=(
        "ثبت دستگاه MikroTik جدید در سامانه.\n\n"
        "**فیلدهای اجباری:** `name`، `host`، `username`، `password`.\n\n"
        "**فیلدهای اختیاری:** `api_port` (پیش‌فرض 8728) و `use_ssl` (پیش‌فرض false).\n\n"
        "**نکته امنیتی:** قبل از ذخیره نهایی در پایگاه‌داده، صحت اتصال به دستگاه ارزیابی می‌شود."
    ),
)
def create_mikrotik(payload: MikrotikDeviceCreate, db: Session = Depends(get_db)):
    """Register a new MikroTik device (connectivity is verified first)."""
    return device_service.create_device(
        db,
        name=payload.name,
        host=payload.host,
        api_port=payload.api_port,
        username=payload.username,
        password=payload.password,
        use_ssl=payload.use_ssl,
    )


@router.get(
    "",
    response_model=list[MikrotikDeviceRead],
    summary="فهرست دستگاه‌ها | List Devices",
    description="دریافت فهرست کامل دستگاه‌های MikroTik ثبت‌شده در سامانه به همراه آخرین وضعیت بررسی اتصال.",
)
def list_mikrotiks(db: Session = Depends(get_db)):
    """List all configured MikroTik devices."""
    return device_service.list_devices(db)


@router.get(
    "/{device_id}",
    response_model=MikrotikDeviceRead,
    summary="دریافت اطلاعات یک دستگاه | Get Device",
    description="دریافت مشخصات و تنظیمات اتصال یک دستگاه MikroTik بر اساس شناسه دستگاه.",
)
def get_mikrotik(
    device_id: int = Path(..., description="شناسه عددی دستگاه در پایگاه‌داده", examples=[1]),
    db: Session = Depends(get_db),
):
    """Get a single MikroTik device."""
    return device_service.get_device(db, device_id)


@router.put(
    "/{device_id}",
    response_model=MikrotikDeviceRead,
    summary="به‌روزرسانی تنظیمات دستگاه | Update Device",
    description=(
        "به‌روزرسانی تنظیمات اتصال یا نام یک دستگاه MikroTik.\n\n"
        "تمام فیلدها اختیاری هستند ولی حداقل یک فیلد باید ارسال شود. "
        "در صورت تغییر اطلاعات ارتباطی، اتصال مجدداً اعتبارسنجی می‌شود."
    ),
)
def update_mikrotik(
    payload: MikrotikDeviceUpdate,
    device_id: int = Path(..., description="شناسه عددی دستگاه", examples=[1]),
    db: Session = Depends(get_db),
):
    """Update device connection settings."""
    return device_service.update_device(
        db, device_id, payload.model_dump(exclude_unset=True)
    )


@router.delete(
    "/{device_id}",
    status_code=204,
    summary="حذف دستگاه | Delete Device",
    description="حذف تنظیمات دستگاه MikroTik از سامانه. (کاربران و تنظیمات موجود روی روتر دست‌نخورده باقی می‌مانند)",
)
def delete_mikrotik(
    device_id: int = Path(..., description="شناسه عددی دستگاه", examples=[1]),
    db: Session = Depends(get_db),
):
    """Delete a MikroTik device configuration."""
    device_service.delete_device(db, device_id)
    return None


@router.post(
    "/{device_id}/snapshots",
    response_model=list[InternetStatusRead],
    summary="خواندن زنده وضعیت و ثبت snapshot تمام کاربران دستگاه | Refresh Device Users & Snapshots",
    description=(
        "خواندن زنده وضعیت تمام کاربران این دستگاه از روی MikroTik User Manager v7، "
        "به‌روزرسانی وضعیت نگاشت‌ها، کشف مغایرت‌ها (`conflict`)، ثبت snapshotهای جدید "
        "و بازگرداندن وضعیت کامل مصرف و سهمیه همه کاربران دستگاه (دقیقاً مشابه `/api/users/{id}/refresh` ولی برای تمام کاربران)."
    ),
)
def capture_snapshots(
    device_id: int = Path(..., description="شناسه عددی دستگاه", examples=[1]),
    db: Session = Depends(get_db),
):
    """Refresh live status and capture usage snapshots for all users on a device."""
    return usage_service.capture_device_snapshots(db, device_id=device_id)


@router.get(
    "/{device_id}/snapshots",
    response_model=list[InternetStatusRead],
    summary="مشاهده وضعیت و snapshotهای کاربران دستگاه | Get Device Users Status",
    description=(
        "دریافت وضعیت مصرف، سهمیه و مغایرت‌های تمام کاربران این دستگاه.\n\n"
        "- `refresh` (اختیاری، پیش‌فرض false): اگر false باشد آخرین snapshot کش‌شده هر کاربر بازگردانده می‌شود؛ "
        "اگر true باشد وضعیت مجدداً به صورت زنده از روتر استعلام و به‌روزرسانی می‌شود."
    ),
)
def get_device_snapshots(
    device_id: int = Path(..., description="شناسه عددی دستگاه", examples=[1]),
    refresh: bool = Query(
        default=False,
        description="استعلام زنده از روتر به جای استفاده از آخرین snapshotهای کش‌شده",
        examples=[False],
    ),
    db: Session = Depends(get_db),
):
    """Return current quota and consumption for all users on a device."""
    return usage_service.get_device_users_status(db, device_id=device_id, refresh=refresh)


@router.get(
    "/{device_id}/health",
    response_model=DeviceHealth,
    summary="بررسی اتصال و وضعیت User Manager | Device Health",
    description="بررسی زنده اتصال به روتر، زمان روشن بودن (uptime)، نسخه سیستم‌عامل RouterOS و در دسترس بودن سرویس User Manager.",
)
def mikrotik_health(
    device_id: int = Path(..., description="شناسه عددی دستگاه", examples=[1]),
    db: Session = Depends(get_db),
):
    """Check connectivity and User Manager availability of a device."""
    return device_service.get_device_health(db, device_id)
