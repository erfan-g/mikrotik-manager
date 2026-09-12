"""Internet package catalog endpoints (`/api/packages`)."""

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import (
    InternetPackageCreate,
    InternetPackageRead,
    InternetPackageUpdate,
)
from app.services import package_service

router = APIRouter()


@router.post(
    "",
    response_model=InternetPackageRead,
    status_code=201,
    summary="ایجاد بسته اینترنتی جدید در کاتالوگ | Create Package",
    description=(
        "تعریف یک بسته اینترنتی در کاتالوگ سراسری سامانه.\n\n"
        "**فیلدهای اجباری:** `code` (کد یکتا در کاتالوگ) و `name` (نام بسته).\n\n"
        "**فیلدهای اختیاری:** `description`، `data_limit_gb`، `validity_days`، `rate_limit`، `shared_users`، `profile_name`، `limitation_name` و `is_active`.\n\n"
        "**نکته معماری:** بسته یک موجودیت سراسری است و به روتر خاصی محدود نیست؛ Profile و Limitation متناظر با آن در اولین استفاده در عملیات شارژ یا همگام‌سازی روی روتر مقصد ایجاد می‌شود.\n\n"
        "**قالب سرعت:** پارامتر `rate_limit` با ساختار `دانلود/آپلود` (مانند `10M/10M` یا `10M/2M`) ارسال شود تا به `rate-limit-rx` و `rate-limit-tx` در MikroTik User Manager v7 نگاشت شود."
    ),
)
def create_package(payload: InternetPackageCreate, db: Session = Depends(get_db)):
    """Define a global internet package."""
    return package_service.create_package(
        db,
        code=payload.code,
        name=payload.name,
        description=payload.description,
        profile_name=payload.profile_name,
        limitation_name=payload.limitation_name,
        data_limit_gb=payload.data_limit_gb,
        validity_days=payload.validity_days,
        rate_limit=payload.rate_limit,
        shared_users=payload.shared_users,
        is_active=payload.is_active,
    )


@router.get(
    "",
    response_model=list[InternetPackageRead],
    summary="فهرست بسته‌های اینترنتی سراسری | List Packages",
    description="دریافت فهرست تمام بسته‌های تعریف‌شده در کاتالوگ سراسری. با استفاده از فیلتر `only_active` می‌توان فقط بسته‌های قابل استفاده را مشاهده کرد.",
)
def list_packages(
    only_active: bool = Query(
        default=False,
        description="فیلتر فقط بسته‌های فعال (در صورت true، بسته‌های غیرفعال برگردانده نمی‌شوند)",
        examples=[True],
    ),
    db: Session = Depends(get_db),
):
    """List global internet packages."""
    return package_service.list_packages(db, only_active=only_active)


@router.get(
    "/{package_id}",
    response_model=InternetPackageRead,
    summary="دریافت اطلاعات یک بسته اینترنتی | Get Package",
    description="دریافت مشخصات کامل و پارامترهای فنی یک بسته اینترنتی از روی شناسه عددی آن.",
)
def get_package(
    package_id: int = Path(..., description="شناسه عددی بسته در پایگاه‌داده", examples=[1]),
    db: Session = Depends(get_db),
):
    """Get a single package."""
    return package_service.get_package(db, package_id)


@router.put(
    "/{package_id}",
    response_model=InternetPackageRead,
    summary="به‌روزرسانی تعریف بسته اینترنتی | Update Package",
    description=(
        "به‌روزرسانی مشخصات یک بسته در کاتالوگ سراسری.\n\n"
        "فیلدهای قابل ویرایش: `name`، `description`، `data_limit_gb`، `validity_days`، `rate_limit`، `shared_users` و `is_active`.\n\n"
        "**نکته:** تغییرات در اولین شارژ بعدی یا عملیات همگام‌سازی (sync) روی روترها اعمال خواهد شد."
    ),
)
def update_package(
    payload: InternetPackageUpdate,
    package_id: int = Path(..., description="شناسه عددی بسته", examples=[1]),
    db: Session = Depends(get_db),
):
    """Update a global package; changes apply on the next charge or sync."""
    return package_service.update_package(
        db, package_id, payload.model_dump(exclude_unset=True)
    )


@router.delete(
    "/{package_id}",
    status_code=204,
    summary="حذف بسته اینترنتی از کاتالوگ | Delete Package",
    description="حذف تعریف بسته از کاتالوگ محلی. توجه: این عملیات Profile یا Limitationهای ساخته‌شده قبلی روی دستگاه‌های MikroTik را پاک نمی‌کند.",
)
def delete_package(
    package_id: int = Path(..., description="شناسه عددی بسته", examples=[1]),
    db: Session = Depends(get_db),
):
    """Delete a global package definition without deleting device profiles."""
    package_service.delete_package(db, package_id)
    return None
