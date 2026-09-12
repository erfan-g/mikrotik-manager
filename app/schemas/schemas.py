"""Pydantic schemas for the MikroTik <-> BPMS interface tool."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.models import (
    ChargeSource,
    ChargeStatus,
    LogLevel,
    MappingStatus,
    SyncJobStatus,
    SyncJobType,
)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------------- #
# MikroTik devices
# --------------------------------------------------------------------------- #
class MikrotikDeviceCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "office-router",
                    "host": "192.168.88.1",
                    "username": "api-user",
                    "password": "change-this-secret",
                    "api_port": 8728,
                    "use_ssl": False,
                }
            ]
        }
    )

    name: str = Field(
        description="نام یکتای دستگاه در سامانه جهت شناسایی و گزارش‌گیری",
        examples=["office-router"],
    )
    host: str = Field(
        description="آدرس IP یا نام دامنه (FQDN) روتر MikroTik",
        examples=["192.168.88.1"],
    )
    api_port: int = Field(
        default=8728,
        ge=1,
        le=65535,
        description="پورت RouterOS API (پیش‌فرض 8728 برای حالت عادی، 8729 برای SSL)",
        examples=[8728],
    )
    username: str = Field(
        description="نام کاربری حساب با دسترسی API در RouterOS",
        examples=["api-user"],
    )
    password: str = Field(
        description="گذرواژه حساب API در RouterOS (در پاسخ‌ها محرمانه خواهد ماند)",
        examples=["change-this-secret"],
    )
    use_ssl: bool = Field(
        default=False,
        description="استفاده از پروتکل امن SSL (api-ssl)",
        examples=[False],
    )


class MikrotikDeviceUpdate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "office-router-updated",
                    "host": "192.168.88.1",
                    "username": "api-user",
                    "password": "new-secret-password",
                    "api_port": 8728,
                    "use_ssl": False,
                    "is_active": True,
                }
            ]
        }
    )

    name: Optional[str] = Field(
        default=None,
        description="نام یکتای جدید دستگاه",
        examples=["office-router-updated"],
    )
    host: Optional[str] = Field(
        default=None,
        description="آدرس IP یا نام دامنه جدید",
        examples=["192.168.88.1"],
    )
    api_port: Optional[int] = Field(
        default=None,
        ge=1,
        le=65535,
        description="پورت جدید RouterOS API",
        examples=[8728],
    )
    username: Optional[str] = Field(
        default=None,
        description="نام کاربری جدید API",
        examples=["api-user"],
    )
    password: Optional[str] = Field(
        default=None,
        description="گذرواژه جدید API",
        examples=["new-secret-password"],
    )
    use_ssl: Optional[bool] = Field(
        default=None,
        description="فعال/غیرفعال بودن SSL",
        examples=[False],
    )
    is_active: Optional[bool] = Field(
        default=None,
        description="وضعیت فعال بودن دستگاه در سامانه",
        examples=[True],
    )


class MikrotikDeviceRead(ORMModel):
    id: int = Field(description="شناسه یکتای دستگاه در پایگاه‌داده", examples=[1])
    name: str = Field(description="نام دستگاه", examples=["office-router"])
    host: str = Field(description="آدرس میزبان روتر", examples=["192.168.88.1"])
    api_port: int = Field(description="پورت API", examples=[8728])
    username: str = Field(description="نام کاربری API", examples=["api-user"])
    use_ssl: bool = Field(description="استفاده از SSL", examples=[False])
    is_active: bool = Field(description="وضعیت فعال بودن", examples=[True])
    last_status: Optional[str] = Field(
        default=None,
        description="آخرین وضعیت ثبت‌شده اتصال (مثلاً connected یا error)",
        examples=["connected"],
    )
    last_identity: Optional[str] = Field(
        default=None,
        description="نام Identity دستگاه خوانده‌شده از MikroTik",
        examples=["MikroTik-Main"],
    )
    last_checked_at: Optional[datetime] = Field(
        default=None,
        description="زمان آخرین بررسی اتصال به دستگاه",
    )
    created_at: datetime = Field(description="زمان ایجاد رکورد دستگاه")


class DeviceHealth(BaseModel):
    status: str = Field(description="وضعیت کلی سلامت دستگاه", examples=["ok"])
    identity: Optional[str] = Field(
        default=None,
        description="نام دستگاه در سیستم MikroTik",
        examples=["MikroTik-Main"],
    )
    uptime: Optional[str] = Field(
        default=None,
        description="مدت زمان روشن بودن روتر",
        examples=["3w4d12h"],
    )
    version: Optional[str] = Field(
        default=None,
        description="نسخه RouterOS",
        examples=["7.15.2"],
    )
    user_manager: Optional[str] = Field(
        default=None,
        description="وضعیت در دسترس بودن User Manager",
        examples=["available"],
    )


# --------------------------------------------------------------------------- #
# Internet packages
# --------------------------------------------------------------------------- #
class InternetPackageCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "code": "20GB-30D",
                    "name": "بسته ۲۰ گیگ ۳۰ روزه",
                    "description": "بسته ماهانه استاندارد با سرعت ۱۰ مگابیت",
                    "data_limit_gb": 20.0,
                    "validity_days": 30,
                    "rate_limit": "10M/10M",
                    "shared_users": 1,
                    "is_active": True,
                }
            ]
        }
    )

    code: str = Field(
        description="کد تجاری یکتای بسته در کاتالوگ سراسری (مثلاً شناسه بسته در BPMS)",
        examples=["20GB-30D"],
    )
    name: str = Field(
        description="نام نمایشی و عنوان بسته اینترنت",
        examples=["بسته ۲۰ گیگ ۳۰ روزه"],
    )
    description: Optional[str] = Field(
        default=None,
        description="توضیحات تکمیلی یا جزئیات بسته",
        examples=["بسته ماهانه استاندارد با سرعت ۱۰ مگابیت"],
    )
    profile_name: Optional[str] = Field(
        default=None,
        description="نام پروفایل در MikroTik User Manager (پیش‌فرض: pkg_<code>)",
        examples=["pkg_20GB-30D"],
    )
    limitation_name: Optional[str] = Field(
        default=None,
        description="نام محدودیت در MikroTik User Manager (پیش‌فرض: lim_<code>)",
        examples=["lim_20GB-30D"],
    )
    data_limit_gb: Optional[float] = Field(
        default=None,
        gt=0,
        description="سقف حجم ترافیک مجاز بر حسب گیگابایت",
        examples=[20.0],
    )
    validity_days: Optional[int] = Field(
        default=None,
        ge=1,
        description="مدت زمان اعتبار بسته پس از اعمال بر حسب روز",
        examples=[30],
    )
    rate_limit: Optional[str] = Field(
        default=None,
        description=(
            "محدودیت سرعت با قالب دانلود/آپلود (مانند 10M/10M یا 10M/2M) که به "
            "rate-limit-rx و rate-limit-tx در User Manager v7 تبدیل می‌شود"
        ),
        examples=["10M/10M"],
    )
    shared_users: Optional[int] = Field(
        default=None,
        ge=1,
        description="حداکثر تعداد نشست‌های هم‌زمان مجاز برای کاربر",
        examples=[1],
    )
    is_active: bool = Field(
        default=True,
        description="فعال بودن بسته برای انتخاب در شارژهای جدید",
        examples=[True],
    )


class InternetPackageUpdate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "بسته ۲۰ گیگ ۳۰ روزه ویرایش‌شده",
                    "description": "تغییر سقف سرعت و حجم",
                    "data_limit_gb": 25.0,
                    "validity_days": 30,
                    "rate_limit": "20M/20M",
                    "shared_users": 1,
                    "is_active": True,
                }
            ]
        }
    )

    name: Optional[str] = Field(
        default=None,
        description="نام نمایشی جدید بسته",
        examples=["بسته ۲۰ گیگ ۳۰ روزه ویرایش‌شده"],
    )
    description: Optional[str] = Field(
        default=None,
        description="توضیحات جدید بسته",
        examples=["تغییر سقف سرعت و حجم"],
    )
    data_limit_gb: Optional[float] = Field(
        default=None,
        gt=0,
        description="سقف حجم جدید به گیگابایت",
        examples=[25.0],
    )
    validity_days: Optional[int] = Field(
        default=None,
        ge=1,
        description="مدت اعتبار جدید به روز",
        examples=[30],
    )
    rate_limit: Optional[str] = Field(
        default=None,
        description="سقف سرعت جدید (مانند 20M/20M)",
        examples=["20M/20M"],
    )
    shared_users: Optional[int] = Field(
        default=None,
        ge=1,
        description="سقف جدید نشست‌های هم‌زمان",
        examples=[1],
    )
    is_active: Optional[bool] = Field(
        default=None,
        description="فعال/غیرفعال کردن بسته",
        examples=[True],
    )


class InternetPackageRead(ORMModel):
    id: int = Field(description="شناسه یکتای بسته در پایگاه‌داده", examples=[1])
    code: str = Field(description="کد یکتای بسته", examples=["20GB-30D"])
    name: str = Field(description="نام بسته", examples=["بسته ۲۰ گیگ ۳۰ روزه"])
    description: Optional[str] = Field(default=None, description="توضیحات بسته")
    profile_name: str = Field(description="نام Profile در User Manager", examples=["pkg_20GB-30D"])
    limitation_name: Optional[str] = Field(
        default=None,
        description="نام Limitation در User Manager",
        examples=["lim_20GB-30D"],
    )
    data_limit_bytes: Optional[int] = Field(
        default=None,
        description="سقف حجم به بایت",
        examples=[21474836480],
    )
    validity_days: Optional[int] = Field(default=None, description="مدت اعتبار (روز)", examples=[30])
    rate_limit: Optional[str] = Field(default=None, description="محدودیت سرعت", examples=["10M/10M"])
    shared_users: Optional[int] = Field(default=None, description="تعداد نشست مجاز", examples=[1])
    is_active: bool = Field(description="فعال بودن بسته", examples=[True])
    synced_at: Optional[datetime] = Field(default=None, description="زمان آخرین همگام‌سازی")
    created_at: datetime = Field(description="زمان ثبت بسته")


# --------------------------------------------------------------------------- #
# Users and mappings
# --------------------------------------------------------------------------- #
class BpmsUserCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "username": "ali.ahmadi",
                    "bpms_user_id": "customer-1042",
                    "full_name": "علی احمدی",
                    "password": "user-secret",
                    "is_active": True,
                }
            ]
        }
    )

    username: str = Field(
        description="نام کاربری یکتا در سامانه و عنوان اکانت روی MikroTik",
        examples=["ali.ahmadi"],
    )
    bpms_user_id: Optional[str] = Field(
        default=None,
        description="شناسه کاربر در سامانه بیرونی یا BPMS",
        examples=["customer-1042"],
    )
    full_name: Optional[str] = Field(
        default=None,
        description="نام کامل یا نمایشی کاربر",
        examples=["علی احمدی"],
    )
    password: Optional[str] = Field(
        default=None,
        description="گذرواژه کاربر برای احراز هویت روی MikroTik",
        examples=["user-secret"],
    )
    is_active: bool = Field(
        default=True,
        description="وضعیت فعال بودن کاربر در سامانه",
        examples=[True],
    )


class BpmsUserUpdate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "bpms_user_id": "customer-1042",
                    "full_name": "علی احمدی ویرایش‌شده",
                    "password": "updated-password",
                    "is_active": True,
                }
            ]
        }
    )

    bpms_user_id: Optional[str] = Field(
        default=None,
        description="شناسه جدید کاربر در BPMS",
        examples=["customer-1042"],
    )
    full_name: Optional[str] = Field(
        default=None,
        description="نام کامل جدید",
        examples=["علی احمدی ویرایش‌شده"],
    )
    password: Optional[str] = Field(
        default=None,
        description="گذرواژه جدید (توجه: برای به‌روزرسانی روی روترها از PUT /password استفاده کنید)",
        examples=["updated-password"],
    )
    is_active: Optional[bool] = Field(
        default=None,
        description="فعال/غیرفعال کردن کاربر",
        examples=[True],
    )


class BpmsUserRead(ORMModel):
    id: int = Field(description="شناسه داخلی کاربر در سامانه", examples=[1])
    bpms_user_id: Optional[str] = Field(
        default=None,
        description="شناسه کاربر در سامانه بیرونی",
        examples=["customer-1042"],
    )
    username: str = Field(description="نام کاربری", examples=["ali.ahmadi"])
    full_name: Optional[str] = Field(default=None, description="نام کامل کاربر", examples=["علی احمدی"])
    is_active: bool = Field(description="فعال بودن کاربر", examples=[True])
    synced_at: Optional[datetime] = Field(default=None, description="زمان آخرین همگام‌سازی")
    created_at: datetime = Field(description="زمان ایجاد کاربر")


class MappingRead(ORMModel):
    id: int = Field(description="شناسه رکورد نگاشت", examples=[1])
    user_id: int = Field(description="شناسه کاربر محلی", examples=[1])
    device_id: int = Field(description="شناسه دستگاه روتر", examples=[1])
    mikrotik_username: str = Field(description="نام کاربری روی MikroTik", examples=["ali.ahmadi"])
    um_user_id: Optional[str] = Field(
        default=None,
        description="شناسه داخلی اکانت در MikroTik User Manager (مانند *1)",
        examples=["*1"],
    )
    status: MappingStatus = Field(
        description="وضعیت نگاشت (ACTIVE، DISABLED یا MISSING_ON_DEVICE)",
        examples=[MappingStatus.ACTIVE],
    )
    current_package_id: Optional[int] = Field(
        default=None,
        description="شناسه بسته فعال تخصیص‌یافته به کاربر",
        examples=[1],
    )
    valid_until: Optional[datetime] = Field(
        default=None,
        description="تاریخ انقضای دسترسی یا بسته کاربر",
    )
    last_synced_at: Optional[datetime] = Field(
        default=None,
        description="تاریخ و زمان آخرین همگام‌سازی نگاشت با روتر",
    )


class UserSyncRequest(BaseModel):
    """Manual synchronization of users towards a device."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "device_id": 1,
                    "user_ids": [1],
                    "create_missing_on_device": True,
                }
            ]
        }
    )

    device_id: int = Field(
        description="شناسه روتر MikroTik مقصد برای همگام‌سازی",
        examples=[1],
    )
    user_ids: Optional[list[int]] = Field(
        default=None,
        description="لیست شناسه‌های کاربران محلی (در صورت عدم ارسال، تمام کاربران فعال همگام می‌شوند)",
        examples=[[1]],
    )
    create_missing_on_device: bool = Field(
        default=True,
        description="در صورت true بودن، کاربرانی که روی روتر وجود ندارند روی روتر ساخته می‌شوند",
        examples=[True],
    )


class UserSyncResult(BaseModel):
    device_id: int = Field(description="شناسه دستگاه مقصد", examples=[1])
    processed: int = Field(description="تعداد کل کاربران بررسی‌شده", examples=[5])
    created_on_device: int = Field(description="تعداد کاربران ساخته‌شده روی روتر", examples=[2])
    already_present: int = Field(description="تعداد کاربران از قبل موجود روی روتر", examples=[3])
    failed: int = Field(description="تعداد کاربران با خطای همگام‌سازی", examples=[0])
    errors: list[str] = Field(
        default_factory=list,
        description="فهرست خطاهای رخ‌داده در فرآیند",
        examples=[[]],
    )


class MikrotikDeviceSyncResult(BaseModel):
    job_id: int = Field(description="شناسه جاب همگام‌سازی", examples=[10])
    device_id: int = Field(description="شناسه دستگاه روتر", examples=[1])
    status: SyncJobStatus = Field(description="وضعیت اجرای جاب", examples=[SyncJobStatus.SUCCESS])
    users_processed: int = Field(description="تعداد کاربران بررسی‌شده", examples=[12])
    users_created_on_device: int = Field(description="کاربران ایجادشده روی دستگاه", examples=[2])
    users_skipped_without_active_charge: int = Field(
        description="کاربران بدون شارژ فعال که روی دستگاه ایجاد نشدند",
        examples=[0],
    )
    users_already_on_device: int = Field(description="کاربران از قبل موجود روی دستگاه", examples=[10])
    packages_restored: int = Field(description="پروفایل‌های بازیابی‌شده روی روتر", examples=[2])
    mappings_synced: int = Field(description="نگاشت‌های به‌روزرسانی‌شده", examples=[12])
    snapshots_created: int = Field(description="snapshotهای ثبت‌شده مصرف", examples=[10])
    untracked_on_device: int = Field(
        description="کاربران ناشناس و ثبت‌نشده در دیتابیس که روی روتر وجود دارند",
        examples=[1],
    )
    errors: list[str] = Field(default_factory=list, description="لیست خطاها")
    started_at: datetime = Field(description="زمان شروع عملیات")
    finished_at: Optional[datetime] = Field(default=None, description="زمان پایان عملیات")


class DeviceSnapshotResult(BaseModel):
    device_id: int = Field(description="شناسه دستگاه", examples=[1])
    users_found_on_device: int = Field(description="تعداد کاربران یافته‌شده روی روتر", examples=[8])
    snapshots_created: int = Field(description="تعداد snapshotهای ایجادشده", examples=[7])
    untracked_on_device: int = Field(description="تعداد کاربران ناشناس در دیتابیس", examples=[1])
    errors: list[str] = Field(default_factory=list, description="لیست خطاهای رخداده")


class UsageSnapshotRead(ORMModel):
    id: int = Field(description="شناسه رکورد snapshot", examples=[101])
    user_id: int = Field(description="شناسه کاربر محلی", examples=[1])
    device_id: int = Field(description="شناسه دستگاه روتر", examples=[1])
    limit_bytes: Optional[int] = Field(
        default=None,
        description="سقف حجم کل سهمیه به بایت",
        examples=[21474836480],
    )
    consumed_bytes: int = Field(description="حجم مصرف‌شده تا این لحظه به بایت", examples=[5368709120])
    remaining_bytes: Optional[int] = Field(
        default=None,
        description="حجم باقی‌مانده سهمیه به بایت",
        examples=[16106127360],
    )
    valid_until: Optional[datetime] = Field(default=None, description="تاریخ انقضای اعتبار")
    profile_name: Optional[str] = Field(
        default=None,
        description="نام Profile فعال کاربر در User Manager",
        examples=["pkg_20GB-30D"],
    )
    disabled: bool = Field(description="غیرفعال بودن اکانت کاربر روی روتر", examples=[False])
    has_conflict: bool = Field(
        description="نشان‌دهنده مغایرت تنظیمات زنده روتر با تعریف بسته در پایگاه‌داده",
        examples=[False],
    )
    conflict_detail: Optional[str] = Field(default=None, description="شرح مغایرت در صورت وجود")
    captured_at: datetime = Field(description="زمان ثبت دقیق این snapshot")


class InternetStatusRead(BaseModel):
    user_id: int = Field(description="شناسه کاربر", examples=[1])
    device_id: int = Field(description="شناسه دستگاه", examples=[1])
    username: str = Field(description="نام کاربری در User Manager", examples=["ali.ahmadi"])
    exists_on_device: bool = Field(description="وجود کاربر روی دستگاه روتر", examples=[True])
    disabled: Optional[bool] = Field(default=None, description="وضعیت غیرفعال بودن", examples=[False])
    profile: Optional[str] = Field(
        default=None,
        description="پروفایل جاری کاربر در User Manager",
        examples=["pkg_20GB-30D"],
    )
    package_id: Optional[int] = Field(default=None, description="شناسه بسته فعال", examples=[1])
    package_code: Optional[str] = Field(default=None, description="کد تجاری بسته", examples=["20GB-30D"])
    limit_bytes: Optional[int] = Field(
        default=None,
        description="سقف حجم سهمیه به بایت",
        examples=[21474836480],
    )
    consumed_bytes: int = Field(default=0, description="حجم مصرف‌شده به بایت", examples=[5368709120])
    remaining_bytes: Optional[int] = Field(
        default=None,
        description="حجم باقی‌مانده به بایت",
        examples=[16106127360],
    )
    active_sessions: int = Field(default=0, description="تعداد نشست‌های فعال در حال حاضر", examples=[1])
    valid_until: Optional[datetime] = Field(default=None, description="اعتبار زمانی تا")
    has_conflict: bool = Field(default=False, description="وجود مغایرت تنظیمات با روتر", examples=[False])
    conflict_detail: Optional[str] = Field(default=None, description="جزئیات مغایرت")
    captured_at: datetime = Field(description="زمان خواندن وضعیت")


class PasswordUpdate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "new_password": "new-user-secret"
                }
            ]
        }
    )

    new_password: str = Field(
        description="گذرواژه جدید کاربر (در دیتابیس و روی تمام روترهای نگاشت‌شده اعمال می‌شود)",
        examples=["new-user-secret"],
    )


class SharedUsersUpdate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "shared_users": 1
                }
            ]
        }
    )

    shared_users: Optional[int] = Field(
        default=None,
        ge=1,
        description="حداکثر تعداد نشست‌های هم‌زمان مجاز برای کاربر (shared-users در User Manager)",
        examples=[1],
    )


class SessionRead(BaseModel):
    id: Optional[str] = Field(default=None, description="شناسه نشست در User Manager", examples=["*3A"])
    user: Optional[str] = Field(default=None, description="نام کاربری", examples=["ali.ahmadi"])
    address: Optional[str] = Field(default=None, description="آدرس IP کلاینت متصل", examples=["192.168.88.245"])
    nas: Optional[str] = Field(default=None, description="شناسه یا نام NAS سرور", examples=["nas1"])
    started: Optional[str] = Field(default=None, description="زمان شروع نشست")
    ended: Optional[str] = Field(default=None, description="زمان پایان نشست")
    active: bool = Field(default=False, description="آیا نشست هم‌اکنون فعال است؟", examples=[True])
    uptime: Optional[str] = Field(default=None, description="مدت زمان اتصال", examples=["01:42:18"])
    bytes_in: Optional[str] = Field(default=None, description="بایت‌های دریافتی", examples=["1452360"])
    bytes_out: Optional[str] = Field(default=None, description="بایت‌های ارسالی", examples=["891240"])
    download: Optional[str] = Field(default=None, description="حجم دانلود", examples=["1.38 MiB"])
    upload: Optional[str] = Field(default=None, description="حجم آپلود", examples=["870.35 KiB"])


# --------------------------------------------------------------------------- #
# Charge requests
# --------------------------------------------------------------------------- #
class ChargeCreate(BaseModel):
    """Apply an internet package to a user.

    ``request_id`` is the idempotency key: replaying the same request never
    charges the user twice.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "request_id": "charge-2026-0001",
                    "transaction_id": "invoice-98021",
                    "user_id": 1,
                    "device_id": 1,
                    "package_id": 1,
                    "source": "manual",
                },
                {
                    "request_id": "charge-2026-0002",
                    "transaction_id": "invoice-98022",
                    "bpms_user_id": "customer-1042",
                    "device_id": 1,
                    "package_code": "20GB-30D",
                    "source": "bpms",
                },
            ]
        }
    )

    request_id: str = Field(
        min_length=1,
        max_length=120,
        description="شناسه یکتای Idempotency با طول ۱ تا ۱۲۰ برای جلوگیری قطعی از شارژ تکراری",
        examples=["charge-2026-0001"],
    )
    transaction_id: Optional[str] = Field(
        default=None,
        max_length=120,
        description="شناسه پرداخت، فاکتور یا تراکنش در سامانه بیرونی (در صورت ارسال باید یکتا باشد)",
        examples=["invoice-98021"],
    )
    user_id: Optional[int] = Field(
        default=None,
        description="شناسه داخلی کاربر در سامانه (در صورت ارسال، بر bpms_user_id اولویت دارد)",
        examples=[1],
    )
    bpms_user_id: Optional[str] = Field(
        default=None,
        description="شناسه کاربر در سامانه BPMS یا سیستم بیرونی (در صورت عدم ارسال user_id)",
        examples=["customer-1042"],
    )
    device_id: int = Field(
        description="شناسه روتر MikroTik مقصد که بسته باید روی آن اعمال شود",
        examples=[1],
    )
    package_id: Optional[int] = Field(
        default=None,
        description="شناسه داخلی بسته اینترنت در کاتالوگ (در صورت ارسال، بر package_code اولویت دارد)",
        examples=[1],
    )
    package_code: Optional[str] = Field(
        default=None,
        description="کد تجاری بسته در کاتالوگ سراسری (مانند 20GB-30D)",
        examples=["20GB-30D"],
    )
    source: ChargeSource = Field(
        default=ChargeSource.MANUAL,
        description="منبع ایجاد شارژ (manual برای رابط دستی و bpms برای فرآیندهای خودکار)",
        examples=[ChargeSource.MANUAL],
    )

    @model_validator(mode="after")
    def _check_identifiers(self) -> "ChargeCreate":
        if self.user_id is None and not self.bpms_user_id:
            raise ValueError("Either user_id or bpms_user_id must be provided")
        if self.package_id is None and not self.package_code:
            raise ValueError("Either package_id or package_code must be provided")
        return self


class ChargeRead(ORMModel):
    id: int = Field(description="شناسه رکورد شارژ", examples=[1])
    request_id: str = Field(description="شناسه یکتای idempotency", examples=["charge-2026-0001"])
    transaction_id: Optional[str] = Field(default=None, description="شناسه فاکتور یا پرداخت", examples=["invoice-98021"])
    user_id: int = Field(description="شناسه کاربر", examples=[1])
    device_id: int = Field(description="شناسه روتر مقصد", examples=[1])
    package_id: int = Field(description="شناسه بسته اعمال‌شده", examples=[1])
    source: ChargeSource = Field(description="منبع شارژ", examples=[ChargeSource.MANUAL])
    status: ChargeStatus = Field(description="وضعیت شارژ (pending، in_progress، success، failed)", examples=[ChargeStatus.SUCCESS])
    attempts: int = Field(description="تعداد دفعات تلاش برای اعمال", examples=[1])
    last_error: Optional[str] = Field(default=None, description="آخرین خطای ثبت‌شده")
    result: Optional[dict[str, Any]] = Field(default=None, description="جزئیات فنی خروجی روتر MikroTik")
    valid_until: Optional[datetime] = Field(default=None, description="تاریخ انقضای بسته شارژشده")
    applied_at: Optional[datetime] = Field(default=None, description="زمان موفقیت‌آمیز اعمال شارژ")
    created_at: datetime = Field(description="زمان ثبت درخواست شارژ")


# --------------------------------------------------------------------------- #
# Sync jobs and logs
# --------------------------------------------------------------------------- #
class SyncJobRead(ORMModel):
    id: int = Field(description="شناسه جاب همگام‌سازی", examples=[1])
    job_type: SyncJobType = Field(description="نوع جاب", examples=[SyncJobType.MIKROTIK_PULL])
    status: SyncJobStatus = Field(description="وضعیت اجرا", examples=[SyncJobStatus.SUCCESS])
    device_id: Optional[int] = Field(default=None, description="شناسه دستگاه مربوطه", examples=[1])
    items_processed: int = Field(description="تعداد موارد پردازش‌شده", examples=[10])
    items_failed: int = Field(description="تعداد موارد با خطا", examples=[0])
    detail: Optional[dict[str, Any]] = Field(default=None, description="جزئیات گزارش جاب")
    error: Optional[str] = Field(default=None, description="شرح خطا در صورت ناموفق بودن")
    started_at: datetime = Field(description="زمان شروع")
    finished_at: Optional[datetime] = Field(default=None, description="زمان خاتمه")


class OperationLogRead(ORMModel):
    id: int = Field(description="شناسه لاگ", examples=[501])
    level: LogLevel = Field(description="سطح اهمیت لاگ (info، warning، error)", examples=[LogLevel.INFO])
    action: str = Field(description="عنوان اکشن انجام‌شده", examples=["charge.success"])
    entity_type: Optional[str] = Field(default=None, description="نوع موجودیت مرتبط", examples=["charge_request"])
    entity_id: Optional[str] = Field(default=None, description="شناسه موجودیت مرتبط", examples=["1"])
    request_id: Optional[str] = Field(default=None, description="شناسه درخواست شارژ مرتبط", examples=["charge-2026-0001"])
    message: Optional[str] = Field(default=None, description="متن پیام لاگ", examples=["Package applied successfully"])
    payload: Optional[dict[str, Any]] = Field(default=None, description="داده‌های جزئیات لاگ")
    created_at: datetime = Field(description="زمان ثبت لاگ")


class MikrotikSyncStatusRead(BaseModel):
    status: str = Field(description="وضعیت سرویس همگام‌سازی", examples=["idle"])
    current: Optional[SyncJobRead] = Field(default=None, description="جاب در حال اجرای جاری")
    latest: Optional[SyncJobRead] = Field(default=None, description="آخرین جاب اجراشده")
    recent: list[SyncJobRead] = Field(default_factory=list, description="تاریخچه جاب‌های اخیر")
