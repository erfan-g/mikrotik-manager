"""Operation log endpoints (`/api/logs`)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.models import LogLevel
from app.schemas.schemas import OperationLogRead
from app.services import log_service

router = APIRouter()


@router.get(
    "",
    response_model=list[OperationLogRead],
    summary="فهرست لاگ‌های عملیاتی و خطاهای سامانه | List Operation Logs",
    description=(
        "جستجو و دریافت تاریخچه لاگ‌های عملیاتی، تراکنش‌های شارژ و خطاهای ثبت‌شده در سامانه.\n\n"
        "تمام پارامترهای query اختیاری هستند:\n"
        "- `action`: عنوان اکشن، مانند `charge.success`، `user.sync`، `device.create`.\n"
        "- `level`: سطح اهمیت (`info`، `warning` یا `error`).\n"
        "- `request_id`: فیلتر رخدادهای مرتبط با یک درخواست شارژ خاص.\n"
        "- `limit` و `offset`: پارامترهای کنترل صفحه‌بندی."
    ),
)
def list_logs(
    action: Optional[str] = Query(
        default=None,
        description="عنوان اکشن مورد نظر جهت فیلتر (مانند charge.success یا device.create)",
        examples=["charge.success"],
    ),
    level: Optional[LogLevel] = Query(
        default=None,
        description="سطح لاگ (info، warning، error)",
        examples=[LogLevel.INFO],
    ),
    request_id: Optional[str] = Query(
        default=None,
        description="شناسه یکتای درخواست شارژ برای ردیابی رخدادهای آن",
        examples=["charge-2026-0001"],
    ),
    limit: int = Query(default=100, ge=1, le=500, description="حداکثر تعداد رکوردهای خروجی", examples=[100]),
    offset: int = Query(default=0, ge=0, description="تعداد رکوردهای رد شده جهت صفحه‌بندی", examples=[0]),
    db: Session = Depends(get_db),
):
    """List operation and error logs."""
    return log_service.list_logs(
        db,
        action=action,
        level=level,
        request_id=request_id,
        limit=limit,
        offset=offset,
    )
