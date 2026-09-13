"""Internet charge endpoints (`/api/internet`)."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.models import ChargeStatus
from app.schemas.schemas import ChargeCreate, ChargeRead
from app.services import charge_service

router = APIRouter()


@router.post(
    "/charge",
    response_model=ChargeRead,
    summary="اعمال بسته اینترنتی برای کاربر (Idempotent) | Charge User Internet Package",
    description=(
        "اعمال بسته اینترنتی برای یک کاربر روی دستگاه MikroTik هدف.\n\n"
        "### قواعد مهم شارژ:\n"
        "1. **ضد شارژ تکراری (Idempotency):** فیلد `request_id` کلید یکتا است؛ ارسال مجدد همان شناسه هیچ‌گاه کاربر را دوباره شارژ نمی‌کند بلکه نتیجه قبلی را برمی‌گرداند.\n"
        "2. **شناسه‌های کاربر:** حداقل یکی از `user_id` (شناسه داخلی) یا `bpms_user_id` (شناسه سازمانی) باید ارسال شود.\n"
        "3. **شناسه‌های بسته:** حداقل یکی از `package_id` (شناسه داخلی) یا `package_code` (کد تجاری مانند `20GB-30D`) باید ارسال شود.\n"
        "4. **دستگاه مقصد:** فیلد `device_id` الزامی است. Profile و Limitation متناظر با بسته به صورت خودکار روی User Manager دستگاه هدف ایجاد یا به‌روزرسانی می‌شوند.\n"
        "5. **شناسه فاکتور/پرداخت:** فیلد `transaction_id` اختیاری است ولی در صورت ارسال باید در سامانه یکتا باشد.\n"
        "6. **منبع درخواست:** فیلد `source` می‌تواند `manual` یا `bpms` باشد (پیش‌فرض: `manual`)."
    ),
)
def charge(payload: ChargeCreate, db: Session = Depends(get_db)):
    """Apply an internet package to a user."""
    result = charge_service.create_charge(
        db,
        request_id=payload.request_id,
        transaction_id=payload.transaction_id,
        user_id=payload.user_id,
        bpms_user_id=payload.bpms_user_id,
        device_id=payload.device_id,
        package_id=payload.package_id,
        package_code=payload.package_code,
        source=payload.source,
    )
    if result.status == ChargeStatus.FAILED:
        raise HTTPException(
            status_code=502,
            detail=result.last_error or "Cannot connect to MikroTik device",
        )
    return result


@router.get(
    "/charges",
    response_model=list[ChargeRead],
    summary="فهرست درخواست‌های شارژ اینترنت | List Charges",
    description="دریافت فهرست درخواست‌های شارژ اینترنت با امکان فیلتر بر اساس کاربر، دستگاه، وضعیت (pending، in_progress، success یا failed) و صفحه‌بندی.",
)
def list_charges(
    user_id: Optional[int] = Query(default=None, description="فیلتر بر اساس شناسه کاربر", examples=[1]),
    device_id: Optional[int] = Query(default=None, description="فیلتر بر اساس شناسه دستگاه", examples=[1]),
    status: Optional[ChargeStatus] = Query(default=None, description="فیلتر بر اساس وضعیت شارژ", examples=[ChargeStatus.SUCCESS]),
    limit: int = Query(default=100, ge=1, le=500, description="حداکثر تعداد رکوردهای خروجی", examples=[100]),
    offset: int = Query(default=0, ge=0, description="تعداد رکوردهای رد شده جهت صفحه‌بندی", examples=[0]),
    db: Session = Depends(get_db),
):
    """List charge requests."""
    return charge_service.list_charges(
        db,
        user_id=user_id,
        device_id=device_id,
        status=status,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/charges/{request_id}",
    response_model=ChargeRead,
    summary="دریافت نتیجه درخواست شارژ | Get Charge Record",
    description="استعلام وضعیت و نتیجه اجرای یک درخواست شارژ خاص با استفاده از شناسه یکتای `request_id`.",
)
def get_charge(
    request_id: str = Path(..., description="شناسه یکتای درخواست شارژ (request_id)", examples=["charge-2026-0001"]),
    db: Session = Depends(get_db),
):
    """Get the result of a charge request."""
    return charge_service.get_charge(db, request_id)


@router.post(
    "/charges/{request_id}/retry",
    response_model=ChargeRead,
    summary="تلاش مجدد برای شارژ ناموفق یا معلق | Retry Charge",
    description="اجرای مجدد عملیات شارژ برای درخواست‌هایی که در وضعیت `pending` یا `failed` قرار دارند. (درخواست‌های موفق خطای 409 برمی‌گردانند)",
)
def retry_charge(
    request_id: str = Path(..., description="شناسه یکتای درخواست شارژ", examples=["charge-2026-0001"]),
    db: Session = Depends(get_db),
):
    """Retry a pending or failed charge request."""
    result = charge_service.retry_charge(db, request_id)
    if result.status == ChargeStatus.FAILED:
        raise HTTPException(
            status_code=502,
            detail=result.last_error or "Cannot connect to MikroTik device",
        )
    return result


@router.delete(
    "/charges/{request_id}",
    status_code=204,
    summary="حذف رکورد درخواست شارژ از پایگاه‌داده | Delete Charge Record",
    description=(
        "حذف رکورد شارژ از پایگاه‌داده محلی.\n\n"
        "**نکته مهم:** این متد تغییری در دسترسی زنده و فعال روتر MikroTik ایجاد نمی‌کند؛ "
        "اما رکورد حذف‌شده در همگام‌سازی‌های (Sync) آینده مبنای بازیابی کاربر قرار نخواهد گرفت."
    ),
)
def delete_charge(
    request_id: str = Path(..., description="شناسه یکتای درخواست شارژ", examples=["charge-2026-0001"]),
    db: Session = Depends(get_db),
):
    """Delete a charge record without changing live RouterOS access."""
    charge_service.delete_charge(db, request_id)
