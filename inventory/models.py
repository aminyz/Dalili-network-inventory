import ipaddress

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from simple_history.models import HistoricalRecords

from .validators import normalize_mac, validate_subnet_mask


class Branch(models.Model):
    name = models.CharField("نام شعبه", max_length=100, unique=True)
    code = models.SlugField("کد شعبه", max_length=20, unique=True,
                            help_text="حروف انگلیسی، عدد و خط تیره؛ مثل krm-01")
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

    def __str__(self):
        return self.name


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


class Asset(models.Model):
    # PROTECT: شعبه‌ای که دارایی دارد حذف نمی‌شود (جلوی پاک شدن اشتباهی را می‌گیرد)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT,
                               related_name="assets", verbose_name="شعبه")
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
    status = models.CharField("وضعیت", max_length=20, choices=AssetStatus.choices,
                              default=AssetStatus.ACTIVE)
    notes = models.TextField("توضیحات", blank=True,
                             help_text="هرگز رمز عبور دستگاه‌ها را اینجا ننویسید.")
    created_at = models.DateTimeField("تاریخ ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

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

    def clean(self):
        super().clean()
        # روی شعبه غیرفعال دارایی جدید ثبت نمی‌شود (دارایی‌های قبلی همچنان قابل ویرایش‌اند)
        if self.branch_id and not self.branch.is_active:
            moved_here = self._state.adding or Asset.objects.filter(pk=self.pk).exclude(
                branch_id=self.branch_id).exists()
            if moved_here:
                raise ValidationError({"branch": "این شعبه غیرفعال است؛ روی آن دارایی جدید ثبت نمی‌شود."})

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

    def clean(self):
        super().clean()
        errors = {}
        if self.verified_at and self.verified_at > timezone.now() + timezone.timedelta(minutes=5):
            errors["verified_at"] = "زمان بررسی نمی‌تواند در آینده باشد."
        if self.outcome == VerificationOutcome.DISCREPANCY and not (self.notes or "").strip():
            errors["notes"] = "برای نتیجه «مغایرت» توضیح لازم است."
        if errors:
            raise ValidationError(errors)
