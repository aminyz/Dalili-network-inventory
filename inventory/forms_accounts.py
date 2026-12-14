import re
import secrets

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .forms import BootstrapFormMixin, PersianTextMixin
from .models import Asset, UserProfile

User = get_user_model()
USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,30}$")
# بدون حروف و ارقام شبیه هم (0/O، 1/l/I) تا خواندن رمز موقت برای کاربر راحت باشد
_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_temp_password(length=12):
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


class DevicesField(forms.ModelMultipleChoiceField):
    """دستگاه‌هایی که کاربر اجازه دیدنشان را دارد (در قالب، گروه‌بندی‌شده بر اساس شعبه نمایش داده می‌شود)."""

    def __init__(self, **kwargs):
        super().__init__(queryset=Asset.objects.select_related("branch"), required=False,
                         label="دستگاه‌های مجاز", **kwargs)


class UserCreateForm(PersianTextMixin, BootstrapFormMixin, forms.Form):
    username = forms.CharField(label="نام کاربری", max_length=30,
                               help_text="حروف کوچک انگلیسی، عدد، نقطه، خط تیره و زیرخط؛ حداقل ۳ حرف")
    first_name = forms.CharField(label="نام", max_length=60)
    last_name = forms.CharField(label="نام خانوادگی", max_length=60)
    password = forms.CharField(
        label="رمز عبور", required=False, strip=False, widget=forms.PasswordInput(render_value=False),
        help_text="اگر خالی بماند، یک رمز موقت قوی ساخته و فقط یک‌بار به شما نشان داده می‌شود.")
    is_active = forms.BooleanField(label="حساب فعال باشد", required=False, initial=True)
    devices = DevicesField()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({"dir": "ltr", "autocapitalize": "none"})
        self.fields["password"].widget.attrs.update({"dir": "ltr", "autocomplete": "new-password"})

    def clean_username(self):
        username = self.cleaned_data["username"].strip().lower()
        if not USERNAME_RE.match(username):
            raise ValidationError("نام کاربری فقط می‌تواند شامل حروف کوچک انگلیسی، عدد و . _ - باشد (۳ تا ۳۰ کاراکتر).")
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("این نام کاربری قبلاً ثبت شده است.")
        return username

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        if password and "username" in cleaned:
            candidate = User(username=cleaned["username"], first_name=cleaned.get("first_name", ""),
                             last_name=cleaned.get("last_name", ""))
            try:
                validate_password(password, candidate)
            except ValidationError as error:
                self.add_error("password", error)
        return cleaned

    def save(self):
        """کاربر عادی می‌سازد (بدون دسترسی مدیریتی). رمز متن‌ساده را فقط برای نمایش یک‌باره برمی‌گرداند."""
        data = self.cleaned_data
        password = data.get("password") or generate_temp_password()
        user = User.objects.create_user(
            username=data["username"], password=password, first_name=data["first_name"],
            last_name=data["last_name"], is_active=data.get("is_active", False),
            is_staff=False, is_superuser=False)
        UserProfile.objects.create(user=user, must_change_password=True)
        user.authorized_assets.set(data["devices"])
        return user, password


class UserUpdateForm(PersianTextMixin, BootstrapFormMixin, forms.Form):
    first_name = forms.CharField(label="نام", max_length=60)
    last_name = forms.CharField(label="نام خانوادگی", max_length=60)
    is_active = forms.BooleanField(label="حساب فعال باشد", required=False)
    devices = DevicesField()

    def __init__(self, *args, user, **kwargs):
        self.user = user
        initial = kwargs.setdefault("initial", {})
        initial.update(first_name=user.first_name, last_name=user.last_name, is_active=user.is_active,
                       devices=list(user.authorized_assets.values_list("pk", flat=True)))
        super().__init__(*args, **kwargs)

    def save(self):
        data = self.cleaned_data
        self.user.first_name, self.user.last_name = data["first_name"], data["last_name"]
        self.user.is_active = data.get("is_active", False)
        self.user.save()
        self.user.authorized_assets.set(data["devices"])
        return self.user


class PasswordResetForm(BootstrapFormMixin, forms.Form):
    password = forms.CharField(
        label="رمز جدید", required=False, strip=False, widget=forms.PasswordInput(render_value=False),
        help_text="اگر خالی بماند، یک رمز موقت قوی ساخته می‌شود. کاربر در اولین ورود باید رمز را عوض کند.")

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["password"].widget.attrs.update({"dir": "ltr", "autocomplete": "new-password"})

    def clean_password(self):
        password = self.cleaned_data["password"]
        if password:
            try:
                validate_password(password, self.user)
            except ValidationError as error:
                raise ValidationError(error.messages)
        return password
