from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.forms.models import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from . import security
from .jalali import JalaliDateField, JalaliDateTimeField, format_jdate
from .models import Asset, Branch, Floor, NetworkInterface, Room, SecurityEvent, Verification
from .textnorm import latin_digits, normalize_text


def jalali_today():
    return format_jdate(timezone.localdate(), fa=False)


class BootstrapFormMixin:
    """کلاس‌های Bootstrap را روی همه فیلدهای فرم می‌گذارد."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect)):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f'{widget.attrs.get("class", "")} {css}'.strip()


class PersianTextMixin:
    """ی و ک عربی را به فارسی تبدیل می‌کند تا جست‌وجو و تکراری‌یابی دچار مشکل نشود."""

    def clean(self):
        cleaned = super().clean()
        for name, value in list((cleaned or {}).items()):
            if isinstance(value, str) and not isinstance(
                    self.fields[name].widget, forms.PasswordInput):
                cleaned[name] = normalize_text(value)
        return cleaned


class StyledAuthenticationForm(BootstrapFormMixin, AuthenticationForm):
    """ورود با قفل موقت پس از چند تلاش ناموفق."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "نام کاربری"
        self.fields["password"].label = "رمز عبور"
        self.fields["username"].widget.attrs.update({"autofocus": True, "dir": "ltr", "autocapitalize": "none"})
        self.fields["password"].widget.attrs.update({"dir": "ltr"})

    def clean(self):
        username = (self.cleaned_data.get("username") or "").strip()
        key = security.lock_key(self.request, username)
        if security.is_locked(key):
            self._log(SecurityEvent.Kind.LOGIN_LOCKED, username)
            raise ValidationError(
                "به‌دلیل تلاش‌های ناموفق زیاد، ورود موقتاً قفل شده است. چند دقیقه بعد دوباره تلاش کنید.",
                code="locked")
        try:
            cleaned = super().clean()
        except ValidationError:
            security.register_failure(key)
            self._log(SecurityEvent.Kind.LOGIN_FAILED, username)
            raise
        security.clear_failures(key)
        return cleaned

    def _log(self, kind, username):
        from django.contrib.auth import get_user_model
        # نام کاربری ناموجود ذخیره نمی‌شود (ممکن است کسی رمزش را اشتباهی آنجا نوشته باشد)
        user = get_user_model().objects.filter(username__iexact=username).first()
        security.log_event(self.request, kind, subject=user,
                           detail="" if user else "نام کاربری ناموجود")


class StyledPasswordChangeForm(BootstrapFormMixin, PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "رمز فعلی"
        self.fields["new_password1"].label = "رمز جدید"
        self.fields["new_password2"].label = "تکرار رمز جدید"
        for field in self.fields.values():
            field.widget.attrs["dir"] = "ltr"
        self.fields["old_password"].widget.attrs.pop("autofocus", None)


class BranchForm(PersianTextMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Branch
        fields = ["name", "code", "city", "address", "notes", "is_active"]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 3}),
            "code": forms.TextInput(attrs={"dir": "ltr"}),
        }

    def clean_code(self):
        code = self.cleaned_data["code"].strip()
        if code and Branch.objects.filter(code=code).exclude(pk=self.instance.pk).exists():
            raise ValidationError("شعبه دیگری با این کد ثبت شده است.")
        return code

    def clean_name(self):
        return self.cleaned_data["name"].strip()


class BaseInterfaceFormSet(BaseInlineFormSet):
    """فرم‌ست رابط‌های شبکه: حداکثر یک رابط اصلی و بدون MAC تکراری در یک دستگاه."""

    def clean(self):
        super().clean()
        primaries = 0
        seen_macs = set()
        for form in self.forms:
            cleaned = getattr(form, "cleaned_data", None)
            if not cleaned or cleaned.get("DELETE") or form.errors:
                continue
            if cleaned.get("is_primary"):
                primaries += 1
            mac = form.instance.mac_address  # در اعتبارسنجی مدل نرمال شده است
            if mac:
                if mac in seen_macs:
                    raise ValidationError(f"MAC {mac} برای این دستگاه دو بار وارد شده است.")
                seen_macs.add(mac)
        if primaries > 1:
            raise ValidationError("فقط یک رابط شبکه می‌تواند «رابط اصلی» باشد.")


class DataAttrSelect(forms.Select):
    """لیست کشویی که هر گزینه‌اش data-attribute دارد (برای فیلتر طبقه و اتاق بر اساس شعبه، سمت مرورگر)."""

    def __init__(self, *args, option_attrs=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.option_attrs = option_attrs or {}

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        option["attrs"].update(self.option_attrs.get(str(value), {}))
        return option


class AssetForm(PersianTextMixin, BootstrapFormMixin, forms.ModelForm):
    last_cleaned_at = JalaliDateField(label="آخرین بازدید تمیزکاری", required=False)
    os_installed_at = JalaliDateField(
        label="آخرین تعویض سیستم‌عامل", required=False,
        help_text="تاریخ آخرین نصب یا نصب مجدد سیستم‌عامل")

    class Meta:
        model = Asset
        fields = ["branch", "name", "asset_type", "status", "manufacturer", "model",
                  "serial_number", "asset_tag", "hostname", "os", "floor", "room", "location",
                  "assigned_to", "last_cleaned_at", "os_installed_at", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def _not_future(self, field):
        value = self.cleaned_data.get(field)
        if value and value > timezone.localdate():
            raise ValidationError("تاریخ نمی‌تواند در آینده باشد.")
        return value

    def clean_last_cleaned_at(self):
        return self._not_future("last_cleaned_at")

    def clean_os_installed_at(self):
        return self._not_future("os_installed_at")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # فقط شعبه‌های فعال (به‌علاوه شعبه فعلی دارایی در حالت ویرایش)
        self.fields["branch"].queryset = Branch.objects.filter(
            Q(is_active=True) | Q(pk=self.instance.branch_id))
        self.fields["branch"].empty_label = "انتخاب شعبه…"
        floors = list(Floor.objects.all())
        rooms = list(Room.objects.select_related("floor"))
        self.fields["floor"] = forms.ModelChoiceField(
            queryset=Floor.objects.all(), required=False, label="طبقه", empty_label="—",
            widget=DataAttrSelect(option_attrs={str(f.pk): {"data-branch": str(f.branch_id)} for f in floors}))
        self.fields["room"] = forms.ModelChoiceField(
            queryset=Room.objects.all(), required=False, label="اتاق", empty_label="—",
            widget=DataAttrSelect(option_attrs={
                str(r.pk): {"data-branch": str(r.floor.branch_id), "data-floor": str(r.floor_id)} for r in rooms}))
        for name in ("floor", "room"):
            self.fields[name].widget.attrs["class"] = "form-select"
        # ترتیب فیلدها مثل قبل است؛ کلاس‌دهی فیلدهای تازه
        self.order_fields(self.Meta.fields)
        for name in ("serial_number", "asset_tag", "hostname"):
            self.fields[name].widget.attrs["dir"] = "ltr"
        for name in ("last_cleaned_at", "os_installed_at"):
            self.fields[name].widget.attrs["data-jdp-max-date"] = jalali_today()

    def _check_unique_when_set(self, field, message):
        value = self.cleaned_data.get(field, "")
        if value and Asset.objects.filter(**{field: value}).exclude(pk=self.instance.pk).exists():
            raise ValidationError(message)
        return value

    def _latin(self, field):
        value = latin_digits(self.cleaned_data.get(field, ""))
        self.cleaned_data[field] = value
        return value

    def clean_serial_number(self):
        self._latin("serial_number")
        return self._check_unique_when_set("serial_number", "دارایی دیگری با این شماره سریال ثبت شده است.")

    def clean_asset_tag(self):
        self._latin("asset_tag")
        return self._check_unique_when_set("asset_tag", "دارایی دیگری با این Asset Tag ثبت شده است.")

    def clean_hostname(self):
        return self._latin("hostname")


class NetworkInterfaceForm(PersianTextMixin, BootstrapFormMixin, forms.ModelForm):
    last_seen_at = JalaliDateTimeField(label="آخرین زمان مشاهده", required=False)

    class Meta:
        model = NetworkInterface
        fields = ["name", "mac_address", "ip_address", "subnet_mask", "gateway",
                  "ip_assignment", "is_primary", "source", "last_seen_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound:
            self.data = self.data.copy()
            for name in ("mac_address", "ip_address", "subnet_mask", "gateway"):
                key = self.add_prefix(name)
                if key in self.data:
                    self.data[key] = latin_digits(self.data[key])
        placeholders = {"mac_address": "AA:BB:CC:DD:EE:FF", "ip_address": "192.168.1.10",
                        "subnet_mask": "255.255.255.0", "gateway": "192.168.1.254"}
        for name, text in placeholders.items():
            self.fields[name].widget.attrs.update({"dir": "ltr", "placeholder": text})


InterfaceFormSet = inlineformset_factory(
    Asset, NetworkInterface, form=NetworkInterfaceForm, formset=BaseInterfaceFormSet,
    extra=1, can_delete=True)


class VerificationForm(PersianTextMixin, BootstrapFormMixin, forms.ModelForm):
    verified_at = JalaliDateTimeField(label="زمان بررسی")

    class Meta:
        model = Verification
        fields = ["verified_at", "method", "outcome", "notes", "evidence_reference"]
        widgets = {
            "outcome": forms.RadioSelect,
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["verified_at"].widget.attrs["data-jdp-max-date"] = jalali_today()
        if not self.instance.pk:
            now = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
            self.initial.setdefault("verified_at", now)


class FloorForm(PersianTextMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Floor
        fields = ["name", "level"]

    def __init__(self, *args, branch, **kwargs):
        self.branch = branch
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        clash = Floor.objects.filter(branch=self.branch, name=name).exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError("در این شعبه طبقه‌ای با این نام وجود دارد.")
        return name


class RoomForm(PersianTextMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Room
        fields = ["name"]

    def __init__(self, *args, floor, **kwargs):
        self.floor = floor
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        clash = Room.objects.filter(floor=self.floor, name=name).exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError("در این طبقه اتاقی با این نام وجود دارد.")
        return name
