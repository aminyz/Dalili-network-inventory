import ipaddress
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import BooleanField, Case, OuterRef, Q, Subquery, Value, When
from django.utils import timezone
from simple_history.models import HistoricalRecords

from .validators import normalize_mac, validate_subnet_mask


def new_qr_token():
    """توکن تصادفی و غیرقابل حدس برای QR هر دستگاه (۹۶ بیت)."""
    return secrets.token_urlsafe(12)


class Branch(models.Model):
    name = models.CharField("نام شعبه", max_length=100, unique=True)
    code = models.CharField("کد شعبه", max_length=20, blank=True,
                            help_text="اختیاری؛ هر چیزی که برای شناسایی شعبه مفید است (مثل krm-01)")
    city = models.CharField("شهر", max_length=100)
    address = models.TextField("آدرس", blank=True)
    notes = models.TextField("توضیحات", blank=True)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField("تاریخ ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["name"]
        verbose_name = "شعبه"
        verbose_name_plural = "شعب"
        constraints = [
            # کد شعبه اختیاری است؛ فقط وقتی پر باشد یکتا است
            models.UniqueConstraint(
                fields=["code"], condition=~Q(code=""), name="uniq_branch_code_when_set",
                violation_error_message="شعبه دیگری با این کد ثبت شده است.",
            ),
        ]

    def __str__(self):
        return self.name


class Floor(models.Model):
    """طبقه‌ی یک شعبه (برای نمای سلسله‌مراتبی)."""

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="floors", verbose_name="شعبه")
    name = models.CharField("نام طبقه", max_length=60, help_text="مثل همکف، طبقه اول، زیرزمین")
    level = models.SmallIntegerField("شماره طبقه", default=0,
                                     help_text="برای ترتیب: زیرزمین ‎-1‎، همکف 0، طبقه اول 1 و ...")
    created_at = models.DateTimeField(auto_now_add=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["branch__name", "level", "name"]
        verbose_name = "طبقه"
        verbose_name_plural = "طبقه‌ها"
        constraints = [
            models.UniqueConstraint(fields=["branch", "name"], name="uniq_floor_name_per_branch",
                                    violation_error_message="در این شعبه طبقه‌ای با این نام وجود دارد."),
        ]

    def __str__(self):
        return f"{self.branch} / {self.name}"


class Room(models.Model):
    floor = models.ForeignKey(Floor, on_delete=models.CASCADE, related_name="rooms", verbose_name="طبقه")
    name = models.CharField("نام اتاق", max_length=60)
    created_at = models.DateTimeField(auto_now_add=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["floor__level", "name"]
        verbose_name = "اتاق"
        verbose_name_plural = "اتاق‌ها"
        constraints = [
            models.UniqueConstraint(fields=["floor", "name"], name="uniq_room_name_per_floor",
                                    violation_error_message="در این طبقه اتاقی با این نام وجود دارد."),
        ]

    def __str__(self):
        return f"{self.floor.name} / {self.name}"


class AssetType(models.TextChoices):
    DESKTOP = "desktop", "Desktop"
    LAPTOP = "laptop", "Laptop"
    SERVER = "server", "Server"
    ROUTER = "router", "Router"
    SWITCH = "switch", "Switch"
    FIREWALL = "firewall", "Firewall"
    ACCESS_POINT = "access_point", "Access Point"
    PRINTER = "printer", "Printer"
    DVR_NVR = "dvr_nvr", "DVR/NVR"
    IP_PHONE = "ip_phone", "IP Phone"
    MODEM = "modem", "Modem"
    OTHER = "other", "Other"


class AssetStatus(models.TextChoices):
    ACTIVE = "active", "فعال"
    IN_STORAGE = "in_storage", "در انبار"
    UNDER_REPAIR = "under_repair", "در تعمیر"
    RETIRED = "retired", "کنار گذاشته‌شده"


class AssetQuerySet(models.QuerySet):
    def with_review_info(self):
        """آخرین بررسی و «نیازمند بررسی بودن» را روی هر دارایی محاسبه می‌کند.

        یک دارایی فعال «نیازمند بررسی» است اگر: هرگز بررسی نشده، یا نتیجه آخرین
        بررسی‌اش «تأییدشده» نبوده، یا آخرین بررسی‌اش قدیمی‌تر از REVIEW_INTERVAL_DAYS روز باشد.
        """
        days = getattr(settings, "REVIEW_INTERVAL_DAYS", 90)
        threshold = timezone.now() - timedelta(days=days)
        latest = Verification.objects.filter(asset=OuterRef("pk")).order_by("-verified_at")
        return self.annotate(
            last_verified_at=Subquery(latest.values("verified_at")[:1]),
            last_outcome=Subquery(latest.values("outcome")[:1]),
        ).annotate(
            needs_review=Case(
                When(status=AssetStatus.ACTIVE, last_verified_at__isnull=True, then=Value(True)),
                When(status=AssetStatus.ACTIVE, last_verified_at__lt=threshold, then=Value(True)),
                When(Q(status=AssetStatus.ACTIVE) & ~Q(last_outcome=VerificationOutcome.CONFIRMED),
                     then=Value(True)),
                default=Value(False),
                output_field=BooleanField(),
            )
        )


class Asset(models.Model):
    # PROTECT: شعبه‌ای که دارایی دارد حذف نمی‌شود (جلوی پاک شدن اشتباهی را می‌گیرد)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT,
                               related_name="assets", verbose_name="شعبه")
    floor = models.ForeignKey(Floor, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="assets", verbose_name="طبقه")
    room = models.ForeignKey(Room, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="assets", verbose_name="اتاق")
    name = models.CharField("نام دستگاه", max_length=150)
    asset_type = models.CharField("نوع", max_length=20, choices=AssetType.choices)
    manufacturer = models.CharField("سازنده", max_length=100, blank=True)
    model = models.CharField("مدل", max_length=100, blank=True)
    serial_number = models.CharField("شماره سریال", max_length=100, blank=True)
    asset_tag = models.CharField("Asset Tag", max_length=50, blank=True)
    hostname = models.CharField("Hostname", max_length=100, blank=True)
    os = models.CharField("سیستم‌عامل", max_length=100, blank=True)
    location = models.CharField("محل قرارگیری", max_length=150, blank=True,
                                help_text="مثلاً: طبقه ۲، اتاق ۵")
    assigned_to = models.CharField("کاربر / مسئول", max_length=100, blank=True)
    # دسترسی به اطلاعات دستگاه: فقط ادمین‌ها و کاربرانی که مدیریت صراحتاً تعریف کرده است
    authorized_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="authorized_assets",
        verbose_name="کاربران مجاز")
    # توکن QR؛ برای دستگاه‌های قدیمی هنگام اولین نیاز ساخته می‌شود
    qr_token = models.CharField("توکن QR", max_length=32, unique=True, null=True, blank=True,
                                editable=False)
    last_cleaned_at = models.DateField("آخرین بازدید تمیزکاری", null=True, blank=True)
    os_installed_at = models.DateField("آخرین تعویض سیستم‌عامل", null=True, blank=True,
                                       help_text="تاریخ آخرین نصب یا نصب مجدد سیستم‌عامل")
    status = models.CharField("وضعیت", max_length=20, choices=AssetStatus.choices,
                              default=AssetStatus.ACTIVE)
    notes = models.TextField("توضیحات", blank=True,
                             help_text="هرگز رمز عبور دستگاه‌ها را اینجا ننویسید.")
    created_at = models.DateTimeField("تاریخ ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    objects = AssetQuerySet.as_manager()
    history = HistoricalRecords()

    class Meta:
        ordering = ["branch__name", "name"]
        verbose_name = "دارایی"
        verbose_name_plural = "دارایی‌ها"
        constraints = [
            # سریال و Asset Tag فقط وقتی پر باشند یکتا هستند
            models.UniqueConstraint(
                fields=["serial_number"], condition=~Q(serial_number=""),
                name="uniq_asset_serial_when_set",
                violation_error_message="دارایی دیگری با این شماره سریال ثبت شده است.",
            ),
            models.UniqueConstraint(
                fields=["asset_tag"], condition=~Q(asset_tag=""),
                name="uniq_asset_tag_when_set",
                violation_error_message="دارایی دیگری با این Asset Tag ثبت شده است.",
            ),
        ]
        indexes = [
            models.Index(fields=["name"]),
            models.Index(fields=["hostname"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.branch})"

    def save(self, *args, **kwargs):
        if not self.qr_token:
            self.qr_token = new_qr_token()
        super().save(*args, **kwargs)

    def ensure_qr_token(self, regenerate=False):
        """توکن QR را (در صورت نبودن یا درخواست صدور مجدد) می‌سازد و ذخیره می‌کند."""
        if regenerate or not self.qr_token:
            self.qr_token = new_qr_token()
            self.save(update_fields=["qr_token", "updated_at"])
        return self.qr_token

    def clean(self):
        super().clean()
        errors = {}
        if self.room_id:
            if self.floor_id and self.floor_id != self.room.floor_id:
                errors["room"] = "این اتاق متعلق به طبقه انتخاب‌شده نیست."
            elif not self.floor_id:
                self.floor = self.room.floor  # طبقه از روی اتاق پر می‌شود
        if self.floor_id and self.branch_id and self.floor.branch_id != self.branch_id:
            errors["floor"] = "این طبقه متعلق به شعبه انتخاب‌شده نیست."
        if errors:
            raise ValidationError(errors)
        # روی شعبه غیرفعال دارایی جدید ثبت نمی‌شود (دارایی‌های قبلی همچنان قابل ویرایش‌اند)
        if self.branch_id and not self.branch.is_active:
            moved_here = self._state.adding or Asset.objects.filter(pk=self.pk).exclude(
                branch_id=self.branch_id).exists()
            if moved_here:
                raise ValidationError({"branch": "این شعبه غیرفعال است؛ روی آن دارایی جدید ثبت نمی‌شود."})

    @property
    def status_tone(self):
        return {"active": "ok", "under_repair": "warn"}.get(self.status, "muted")

    @property
    def primary_interface(self):
        interfaces = list(self.interfaces.all())
        for interface in interfaces:
            if interface.is_primary:
                return interface
        return interfaces[0] if interfaces else None


class IPAssignment(models.TextChoices):
    STATIC = "static", "ثابت"
    DHCP = "dhcp", "DHCP"
    UNKNOWN = "unknown", "نامعلوم"


class InfoSource(models.TextChoices):
    MANUAL = "manual", "ثبت دستی"
    NMAP = "nmap", "اسکن Nmap"
    ARP = "arp", "جدول ARP"
    DEVICE_PANEL = "device_panel", "پنل مدیریتی دستگاه"
    DHCP_SERVER = "dhcp_server", "سرور DHCP"
    OTHER = "other", "سایر"


class NetworkInterface(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE,
                              related_name="interfaces", verbose_name="دارایی")
    name = models.CharField("نام رابط", max_length=50, help_text="مثل Ethernet، Wi-Fi، Gi0/1")
    mac_address = models.CharField("MAC Address", max_length=17, blank=True)
    ip_address = models.GenericIPAddressField("IP Address", protocol="IPv4", null=True, blank=True)
    subnet_mask = models.CharField("Subnet Mask", max_length=15, blank=True,
                                   validators=[validate_subnet_mask])
    gateway = models.GenericIPAddressField("Default Gateway", protocol="IPv4", null=True, blank=True)
    ip_assignment = models.CharField("نوع تخصیص IP", max_length=10,
                                     choices=IPAssignment.choices, default=IPAssignment.UNKNOWN)
    is_primary = models.BooleanField("رابط اصلی", default=False)
    source = models.CharField("منبع اطلاعات", max_length=20,
                              choices=InfoSource.choices, default=InfoSource.MANUAL)
    last_seen_at = models.DateTimeField("آخرین زمان مشاهده", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["-is_primary", "name"]
        verbose_name = "رابط شبکه"
        verbose_name_plural = "رابط‌های شبکه"
        constraints = [
            # حداکثر یک رابط اصلی برای هر دارایی (محافظ سطح دیتابیس)
            models.UniqueConstraint(
                fields=["asset"], condition=Q(is_primary=True),
                name="one_primary_interface_per_asset",
            ),
            # یک MAC روی یک دارایی دوبار ثبت نشود. روی چند دارایی مجاز است (مثلاً زیررابط‌های روتر)
            models.UniqueConstraint(
                fields=["asset", "mac_address"], condition=~Q(mac_address=""),
                name="uniq_mac_per_asset",
                violation_error_message="این MAC قبلاً برای همین دستگاه ثبت شده است.",
            ),
        ]
        indexes = [
            models.Index(fields=["ip_address"]),
            models.Index(fields=["mac_address"]),
        ]

    def __str__(self):
        return f"{self.asset.name} / {self.name}"

    def get_constraints(self):
        # قاعده «یک رابط اصلی» را save() مدیریت می‌کند (رابط اصلی قبلی را برمی‌دارد) تا
        # جابه‌جایی رابط اصلی در یک فرم ممکن باشد؛ بررسی‌اش در اعتبارسنجی مدل کنار گذاشته
        # می‌شود، اما محدودیت دیتابیس همچنان فعال است.
        return [
            (model, [c for c in constraints if c.name != "one_primary_interface_per_asset"])
            for model, constraints in super().get_constraints()
        ]

    def clean(self):
        super().clean()
        self.mac_address = normalize_mac(self.mac_address)
        if self.ip_address and self.subnet_mask and self.gateway:
            network = ipaddress.ip_network(f"{self.ip_address}/{self.subnet_mask}", strict=False)
            if ipaddress.ip_address(self.gateway) not in network:
                raise ValidationError({"gateway": f"Gateway باید داخل شبکه {network} باشد."})

    def save(self, *args, **kwargs):
        self.mac_address = normalize_mac(self.mac_address)
        siblings = NetworkInterface.objects.filter(asset_id=self.asset_id).exclude(pk=self.pk)
        if self.is_primary:
            siblings.filter(is_primary=True).update(is_primary=False)
        elif not siblings.exists():
            # اولین رابط یک دارایی خودکار «اصلی» می‌شود
            self.is_primary = True
        super().save(*args, **kwargs)


class VerificationMethod(models.TextChoices):
    PHYSICAL = "physical", "بازدید فیزیکی"
    NMAP = "nmap", "اسکن Nmap"
    ARP = "arp", "جدول ARP"
    DEVICE_PANEL = "device_panel", "پنل مدیریتی دستگاه"
    SNMP = "snmp", "SNMP"
    ASK_USER = "ask_user", "پرسش از کاربر"
    DOCS = "docs", "مستندات"
    OTHER = "other", "سایر"


class VerificationOutcome(models.TextChoices):
    CONFIRMED = "confirmed", "تأییدشده"
    DISCREPANCY = "discrepancy", "مغایرت"
    NOT_FOUND = "not_found", "پیدا نشد"


class Verification(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE,
                              related_name="verifications", verbose_name="دارایی")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="+",
                                    verbose_name="بررسی‌کننده")
    verified_at = models.DateTimeField("زمان بررسی", default=timezone.now)
    method = models.CharField("روش بررسی", max_length=20, choices=VerificationMethod.choices)
    outcome = models.CharField("نتیجه", max_length=20, choices=VerificationOutcome.choices,
                               default=VerificationOutcome.CONFIRMED)
    notes = models.TextField("توضیحات", blank=True)
    evidence_reference = models.CharField("مرجع شواهد", max_length=200, blank=True,
                                          help_text="مثلاً نام فایل خروجی اسکن")
    created_at = models.DateTimeField(auto_now_add=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["-verified_at"]
        verbose_name = "بررسی"
        verbose_name_plural = "بررسی‌ها"
        indexes = [models.Index(fields=["-verified_at"])]

    def __str__(self):
        return f"{self.asset.name} - {self.get_outcome_display()} - {self.verified_at:%Y-%m-%d}"

    @property
    def outcome_tone(self):
        return {"confirmed": "ok", "discrepancy": "warn", "not_found": "danger"}.get(self.outcome, "muted")

    def clean(self):
        super().clean()
        errors = {}
        if self.verified_at and self.verified_at > timezone.now() + timezone.timedelta(minutes=5):
            errors["verified_at"] = "زمان بررسی نمی‌تواند در آینده باشد."
        if self.outcome == VerificationOutcome.DISCREPANCY and not (self.notes or "").strip():
            errors["notes"] = "برای نتیجه «مغایرت» توضیح لازم است."
        if errors:
            raise ValidationError(errors)


class UserProfile(models.Model):
    """اطلاعات امنیتی کاربرانی که مدیریت می‌سازد."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    must_change_password = models.BooleanField("تغییر رمز در اولین ورود", default=False)

    def __str__(self):
        return f"profile:{self.user_id}"


class SecurityEvent(models.Model):
    """ردپای رویدادهای امنیتی: ورود، اسکن QR و کارهای مدیریتی روی کاربران."""

    class Kind(models.TextChoices):
        LOGIN_OK = "login_ok", "ورود موفق"
        LOGIN_FAILED = "login_failed", "ورود ناموفق"
        LOGIN_LOCKED = "login_locked", "قفل شدن ورود"
        PASSWORD_CHANGED = "password_changed", "تغییر رمز توسط کاربر"
        USER_CREATED = "user_created", "ساخت کاربر"
        USER_UPDATED = "user_updated", "ویرایش کاربر یا دسترسی‌ها"
        PASSWORD_RESET = "password_reset", "بازنشانی رمز توسط مدیر"
        USER_ENABLED = "user_enabled", "فعال‌سازی کاربر"
        USER_DISABLED = "user_disabled", "غیرفعال‌سازی کاربر"
        USER_DELETED = "user_deleted", "حذف کاربر"
        QR_GRANTED = "qr_granted", "اسکن QR (مجاز)"
        QR_DENIED = "qr_denied", "اسکن QR (رد شد)"
        QR_REGENERATED = "qr_regenerated", "صدور مجدد QR"

    kind = models.CharField(max_length=20, choices=Kind.choices, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                              blank=True, related_name="+")
    subject = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                blank=True, related_name="+")
    asset = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    detail = models.CharField(max_length=200, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "رویداد امنیتی"
        verbose_name_plural = "رویدادهای امنیتی"
