"""User endpoints (`/api/users`).

Users are owned by BPMS; this service keeps a local copy plus the mapping to the
MikroTik User Manager user, and exposes the live internet status.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.schemas import (
    BpmsUserCreate,
    BpmsUserRead,
    BpmsUserUpdate,
    InternetStatusRead,
    MappingRead,
    PasswordUpdate,
    SessionRead,
    SharedUsersUpdate,
    UsageSnapshotRead,
    UserSyncRequest,
    UserSyncResult,
)
from app.services import device_service, usage_service, user_service
from app.services.mikrotik_client import MikrotikError

router = APIRouter()


@router.post(
    "",
    response_model=BpmsUserRead,
    status_code=201,
    summary="ایجاد کاربر محلی | Create User",
    description=(
        "ایجاد کاربر جدید در پایگاه‌داده محلی (معمولاً کپی کاربران سازمانی از BPMS).\n\n"
        "**فیلدهای اجباری:** `username` (یکتا در سامane).\n\n"
        "**فیلدهای اختیاری:** `bpms_user_id` (شناسه یکتا در BPMS)، `full_name`، `password` و `is_active` (پیش‌فرض true)."
    ),
)
def create_user(payload: BpmsUserCreate, db: Session = Depends(get_db)):
    """Create a user locally (normally mirrored from BPMS)."""
    return user_service.create_user(
        db,
        username=payload.username,
        bpms_user_id=payload.bpms_user_id,
        full_name=payload.full_name,
        password=payload.password,
        is_active=payload.is_active,
    )


@router.get(
    "",
    response_model=list[BpmsUserRead],
    summary="فهرست کاربران | List Users",
    description="دریافت فهرست تمام کاربران ثبت‌شده در سامانه. پارامتر query اختیاری `only_active` امکان فیلتر کردن فقط کاربران فعال را فراهم می‌سازد.",
)
def list_users(
    only_active: bool = Query(
        default=False,
        description="در صورت true بودن، فقط کاربران فعال (is_active=True) نمایش داده می‌شوند",
        examples=[False],
    ),
    db: Session = Depends(get_db),
):
    """List known users."""
    return user_service.list_users(db, only_active=only_active)


@router.post(
    "/sync",
    response_model=UserSyncResult,
    summary="همگام‌سازی کاربران محلی با دستگاه MikroTik | Sync Users to Device",
    description=(
        "همگام‌سازی و ایجاد دستی کاربران فعال محلی روی یک روتر MikroTik خاص و به‌روزرسانی نگاشت‌ها (`MikrotikUserMapping`).\n\n"
        "**فیلدهای بدنه:**\n"
        "- `device_id` (اجباری): شناسه روتر مقصد.\n"
        "- `user_ids` (اختیاری): آرایه‌ای از شناسه‌های کاربران محلی (در صورت عدم ارسال، تمام کاربران فعال همگام می‌شوند).\n"
        "- `create_missing_on_device` (اختیاری، پیش‌فرض true): اگر کاربر روی دستگاه نباشد، در User Manager ایجاد خواهد شد."
    ),
)
def sync_users(payload: UserSyncRequest, db: Session = Depends(get_db)):
    """Synchronize users towards a MikroTik device and refresh mappings."""
    return user_service.sync_users_to_device(
        db,
        device_id=payload.device_id,
        user_ids=payload.user_ids,
        create_missing_on_device=payload.create_missing_on_device,
    )


@router.get(
    "/{user_id}",
    response_model=BpmsUserRead,
    summary="دریافت اطلاعات کاربر | Get User",
    description="دریافت اطلاعات و مشخصات پروفایل یک کاربر محلی بر اساس شناسه عددی کاربر.",
)
def get_user(
    user_id: int = Path(..., description="شناسه عددی کاربر در پایگاه‌داده", examples=[1]),
    db: Session = Depends(get_db),
):
    """Get a single user."""
    return user_service.get_user(db, user_id)


@router.put(
    "/{user_id}",
    response_model=BpmsUserRead,
    summary="به‌روزرسانی اطلاعات کاربر | Update User",
    description=(
        "ویرایش مشخصات کاربر در سامانه محلی.\n\n"
        "فیلدهای قابل تغییر: `bpms_user_id`، `full_name`، `password` و `is_active`.\n\n"
        "**توجه:** نام کاربری (`username`) پس از ایجاد غیرقابل تغییر است. برای تغییر گذرواژه روی دستگاه‌ها، از متد اختصاصی `PUT /{user_id}/password` استفاده کنید."
    ),
)
def update_user(
    payload: BpmsUserUpdate,
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    db: Session = Depends(get_db),
):
    """Update user information."""
    return user_service.update_user(db, user_id, payload.model_dump(exclude_unset=True))


@router.delete(
    "/{user_id}",
    status_code=204,
    summary="حذف کاربر و حذف اختیاری از روترها | Delete User",
    description=(
        "حذف کاربر از سامانه محلی.\n\n"
        "پارامتر query اختیاری `remove_on_devices` با پیش‌فرض `true` تعیین می‌کند که آیا اکانت کاربر "
        "از روی تمام روترهای MikroTik نگاشت‌شده نیز حذف شود یا خیر."
    ),
)
def delete_user(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    remove_on_devices: bool = Query(
        default=True,
        description="آیا کاربر از روی روترهای نگاشت‌شده نیز حذف شود؟",
        examples=[True],
    ),
    db: Session = Depends(get_db),
):
    """Delete a user and optionally remove it from every mapped device."""
    user_service.delete_user(db, user_id, remove_on_devices=remove_on_devices)
    return None


@router.put(
    "/{user_id}/password",
    response_model=BpmsUserRead,
    summary="تغییر گذرواژه کاربر و اعمال روی دستگاه‌ها | Change Password",
    description=(
        "تغییر گذرواژه کاربر در پایگاه‌داده محلی و انتشار آنی آن روی تمام روترهای MikroTik نگاشت‌شده به این کاربر.\n\n"
        "**فیلد اجباری بدنه:** `new_password`"
    ),
)
def change_password(
    payload: PasswordUpdate,
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    db: Session = Depends(get_db),
):
    """Change the user's password and propagate it to mapped devices."""
    return user_service.update_password(db, user_id, payload.new_password)


@router.get(
    "/{user_id}/mappings",
    response_model=list[MappingRead],
    summary="مشاهده نگاشت‌های کاربر به دستگاه‌ها | List User Mappings",
    description="دریافت وضعیت نگاشت‌های کاربر به روترهای مختلف MikroTik، شناسه داخلی روتر (`um_user_id`)، وضعیت نگاشت و بسته فعال.",
)
def list_mappings(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    db: Session = Depends(get_db),
):
    """List the MikroTik mappings of a user."""
    user_service.get_user(db, user_id)
    return user_service.list_mappings(db, user_id)


@router.get(
    "/{user_id}/internet-status",
    response_model=InternetStatusRead,
    summary="استعلام وضعیت مصرف و سهمیه اینترنت | Get Internet Status",
    description=(
        "دریافت سهمیه، حجم مصرف‌شده و حجم باقی‌مانده کاربر روی یک روتر مشخص.\n\n"
        "- `device_id` (اجباری): شناسه روتر مقصد.\n"
        "- `refresh` (اختیاری، پیش‌فرض false): اگر false باشد آخرین snapshot کش‌شده برمی‌گردد؛ اگر true باشد وضعیت مستقیماً از روی MikroTik استعلام می‌شود."
    ),
)
def internet_status(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    device_id: int = Query(..., description="شناسه روتر MikroTik مقصد", examples=[1]),
    refresh: bool = Query(
        default=False,
        description="اجبار به خواندن مستقیم و زنده از روتر به جای استفاده از کش",
        examples=[False],
    ),
    db: Session = Depends(get_db),
):
    """Return quota, consumption and remaining bytes for a user."""
    if not refresh:
        snapshot = usage_service.latest_snapshot(
            db, user_id=user_id, device_id=device_id
        )
        if snapshot:
            mapping = user_service.get_mapping(db, user_id, device_id)
            package = mapping.current_package if mapping else None
            return InternetStatusRead(
                user_id=user_id,
                device_id=device_id,
                username=mapping.mikrotik_username
                if mapping
                else user_service.get_user(db, user_id).username,
                exists_on_device=True,
                disabled=snapshot.disabled,
                profile=snapshot.profile_name,
                package_id=package.id if package else None,
                package_code=package.code if package else None,
                limit_bytes=snapshot.limit_bytes,
                consumed_bytes=snapshot.consumed_bytes,
                remaining_bytes=snapshot.remaining_bytes,
                valid_until=snapshot.valid_until,
                has_conflict=snapshot.has_conflict,
                conflict_detail=snapshot.conflict_detail,
                captured_at=snapshot.captured_at,
            )

    return usage_service.refresh_user_status(db, user_id=user_id, device_id=device_id)


@router.get(
    "/{user_id}/snapshots",
    response_model=list[UsageSnapshotRead],
    summary="تاریخچه snapshotهای مصرف کاربر | List Usage Snapshots",
    description=(
        "دریافت سوابق زمانی snapshotهای ثبت‌شده از مصرف و سهمیه کاربر، مرتب‌شده از جدیدترین به قدیمی‌ترین.\n\n"
        "پارامترهای `device_id` و `limit` (پیش‌فرض 50، حداکثر 500) اختیاری هستند."
    ),
)
def list_snapshots(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    device_id: Optional[int] = Query(default=None, description="فیلتر بر اساس دستگاه خاص", examples=[1]),
    limit: int = Query(default=50, ge=1, le=500, description="حداکثر تعداد رکوردهای خروجی", examples=[50]),
    db: Session = Depends(get_db),
):
    """Return stored usage snapshots, newest first."""
    user_service.get_user(db, user_id)
    return usage_service.list_snapshots(
        db, user_id=user_id, device_id=device_id, limit=limit
    )


@router.post(
    "/{user_id}/refresh",
    response_model=InternetStatusRead,
    summary="خواندن زنده وضعیت از روتر و ثبت snapshot | Refresh Internet Status",
    description=(
        "خواندن زنده وضعیت کاربر مستقیماً از روی روتر، تطبیق با بسته مورد انتظار در دیتابیس، "
        "کشف مغایرت‌ها (`conflict`) و ثبت یک رکورد snapshot جدید."
    ),
)
def refresh_status(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    device_id: int = Query(..., description="شناسه روتر MikroTik مقصد", examples=[1]),
    db: Session = Depends(get_db),
):
    """Read the live state from the device, store a snapshot and detect conflicts."""
    return usage_service.refresh_user_status(db, user_id=user_id, device_id=device_id)


# --------------------------------------------------------------------------- #
# Device-side user operations
# --------------------------------------------------------------------------- #
def _client_and_username(db: Session, user_id: int, device_id: int):
    user = user_service.get_user(db, user_id)
    device = device_service.get_device(db, device_id)
    mapping = user_service.get_mapping(db, user.id, device.id)
    username = mapping.mikrotik_username if mapping else user.username
    return device, device_service.get_client(device), username


@router.get(
    "/{user_id}/sessions",
    response_model=list[SessionRead],
    summary="فهرست نشست‌های کاربر در User Manager | List User Sessions",
    description="مشاهده فهرست تاریخچه یا نشست‌های فعال کاربر در MikroTik User Manager. پارامتر `active` به صورت اختیاری برای فیلتر کردن فقط نشست‌های متصل جاری به کار می‌رود.",
)
def list_sessions(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    device_id: int = Query(..., description="شناسه روتر MikroTik مقصد", examples=[1]),
    active: bool = Query(
        default=False,
        description="فیلتر فقط نشست‌های جاری و متصل فعال",
        examples=[False],
    ),
    db: Session = Depends(get_db),
):
    """List User Manager sessions of a user."""
    device, client, username = _client_and_username(db, user_id, device_id)
    try:
        return client.list_sessions(username, active_only=active)
    except MikrotikError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
        )


@router.delete(
    "/{user_id}/sessions",
    summary="قطع نشست‌های فعال کاربر | Terminate Active Sessions",
    description="قطع آنی و بلافاصله تمام نشست‌های فعال (active sessions) کاربر روی روتر مقصد.",
)
def terminate_sessions(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    device_id: int = Query(..., description="شناسه روتر MikroTik مقصد", examples=[1]),
    db: Session = Depends(get_db),
):
    """Terminate all active sessions of a user."""
    device, client, username = _client_and_username(db, user_id, device_id)
    try:
        return {"username": username, "terminated": client.terminate_sessions(username)}
    except MikrotikError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
        )


@router.post(
    "/{user_id}/enable",
    summary="فعال‌کردن کاربر روی روتر | Enable User",
    description="فعال‌سازی اکانت کاربر روی روتر مقصد در MikroTik User Manager (`disabled=no`).",
)
def enable_user(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    device_id: int = Query(..., description="شناسه روتر MikroTik مقصد", examples=[1]),
    db: Session = Depends(get_db),
):
    """Enable the user on the device."""
    device, client, username = _client_and_username(db, user_id, device_id)
    try:
        client.enable_user(username)
    except MikrotikError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
        )
    return {"username": username, "enabled": True}


@router.post(
    "/{user_id}/disable",
    summary="غیرفعال‌کردن کاربر و قطع نشست‌ها | Disable User",
    description="غیرفعال‌سازی اکانت کاربر روی روتر مقصد (`disabled=yes`) و قطع فوری تمام نشست‌های فعال متصل به این اکانت.",
)
def disable_user(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    device_id: int = Query(..., description="شناسه روتر MikroTik مقصد", examples=[1]),
    db: Session = Depends(get_db),
):
    """Disable the user on the device and drop active sessions."""
    device, client, username = _client_and_username(db, user_id, device_id)
    try:
        client.disable_user(username)
    except MikrotikError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
        )
    return {"username": username, "enabled": False}


@router.post(
    "/{user_id}/reset-usage",
    summary="بازنشانی شمارنده مصرف کاربر در User Manager | Reset User Usage",
    description="صفر کردن شمارنده‌های آپلود و دانلود کاربر در MikroTik User Manager (در صورت پشتیبانی دستگاه).",
)
def reset_usage(
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    device_id: int = Query(..., description="شناسه روتر MikroTik مقصد", examples=[1]),
    db: Session = Depends(get_db),
):
    """Reset accounting counters of the user."""
    device, client, username = _client_and_username(db, user_id, device_id)
    try:
        client.reset_usage(username)
    except MikrotikError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
        )
    return {"username": username, "reset": True}


@router.patch(
    "/{user_id}/shared-users",
    summary="تعیین سقف نشست‌های هم‌زمان کاربر | Set Shared Users",
    description="تنظیم حداکثر تعداد ارتباط‌ها و نشست‌های هم‌زمان مجاز برای کاربر روی روتر مقصد (`shared-users`). مقدار باید عدد صحیح مثبت (حداقل 1) باشد.",
)
def update_shared_users(
    payload: SharedUsersUpdate,
    user_id: int = Path(..., description="شناسه عددی کاربر", examples=[1]),
    device_id: int = Query(..., description="شناسه روتر MikroTik مقصد", examples=[1]),
    db: Session = Depends(get_db),
):
    """Set the maximum number of simultaneous sessions for the user."""
    device, client, username = _client_and_username(db, user_id, device_id)
    try:
        client.set_shared_users(username, payload.shared_users)
    except MikrotikError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot connect to MikroTik device '{device.name}': {exc}",
        )
    return {"username": username, "shared_users": payload.shared_users}
