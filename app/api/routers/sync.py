"""Database-to-MikroTik reconciliation endpoints (`/api/sync`)."""

from typing import Optional

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import MikrotikDeviceSyncResult, MikrotikSyncStatusRead
from app.services import sync_service

router = APIRouter()


@router.post(
    "/mikrotiks/{device_id}",
    response_model=MikrotikDeviceSyncResult,
    summary="همگام‌سازی و بازیابی کامل دستگاه MikroTik | Reconcile / Sync Device",
    description=(
        "اجرای فرآیند کامل بازیابی و همگام‌سازی (Reconciliation) پایگاه‌داده با روتر MikroTik:\n\n"
        "1. **بازیابی کاربران:** تمام کاربران فعال پایگاه‌داده و بسته‌های معتبر شارژشده که روی روتر وجود ندارند مجدداً روی User Manager ساخته می‌شوند.\n"
        "2. **به‌روزرسانی وضعیت:** کاربران موجود روی روتر خوانده شده و نگاشت‌ها (`mappings`) و آخرین snapshot مصرف آن‌ها ذخیره می‌شود.\n"
        "3. **حفظ کاربران روتر:** کاربران موجود روی روتر که در دیتابیس سامانه تعریف نشده‌اند دست‌نخورده باقی مانده و به عنوان `untracked_on_device` گزارش می‌شوند."
    ),
)
def sync_mikrotik_device(
    device_id: int = Path(..., description="شناسه روتر MikroTik مقصد برای همگام‌سازی", examples=[1]),
    db: Session = Depends(get_db),
):
    """Restore active database users and assigned packages missing on a device."""
    return sync_service.sync_mikrotik_device(db, device_id=device_id)


@router.get(
    "/status",
    response_model=MikrotikSyncStatusRead,
    summary="مشاهده وضعیت فرآیندهای همگام‌سازی | Get Sync Status",
    description="دریافت وضعیت عملیات‌های همگام‌سازی (جاری، آخرین اجرا و تاریخچه اجراهای اخیر) به همراه آمار کاربران پردازش‌شده و خطاها.",
)
def sync_status(
    device_id: Optional[int] = Query(default=None, description="فیلتر بر اساس دستگاه خاص", examples=[1]),
    limit: int = Query(default=20, ge=1, le=100, description="حداکثر تعداد جاب‌های تاریخچه", examples=[20]),
    db: Session = Depends(get_db),
):
    """Return current, latest, and recent MikroTik synchronization jobs."""
    return sync_service.get_sync_status(db, device_id=device_id, limit=limit)
