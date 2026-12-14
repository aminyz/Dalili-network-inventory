"""ابزارهای تاریخ و ساعت شمسی (جلالی): تبدیل، نمایش، خواندن ورودی و فیلد فرم."""
import re
from datetime import date, datetime

import jdatetime
from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_TO_PERSIAN = str.maketrans("0123456789", PERSIAN_DIGITS)
# ارقام فارسی و عربی به انگلیسی
_TO_ENGLISH = str.maketrans(PERSIAN_DIGITS + "٠١٢٣٤٥٦٧٨٩", "0123456789" * 2)

MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
          "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]

MIN_YEAR, MAX_YEAR = 1300, 1500
_PATTERN = re.compile(
    r"^\s*(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})"
    r"(?:[\sT]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?\s*$")
EXAMPLE = "۱۴۰۵/۰۹/۱۸"


def to_fa_digits(value):
    return str(value).translate(_TO_PERSIAN)


def to_en_digits(value):
    return str(value).translate(_TO_ENGLISH)


def _as_date(value):
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        return value.date()
    return value


def to_jalali(value):
    """date یا datetime میلادی را به jdatetime.date تبدیل می‌کند."""
    return jdatetime.date.fromgregorian(date=_as_date(value))


def format_jdate(value, fa=True, sep="/"):
    """۱۴۰۵/۰۹/۱۸ (با fa=False ارقام انگلیسی)."""
    if not value:
        return ""
    j = to_jalali(value)
    text = f"{j.year:04d}{sep}{j.month:02d}{sep}{j.day:02d}"
    return to_fa_digits(text) if fa else text


def format_jdate_long(value, fa=True):
    """۱۸ آذر ۱۴۰۵"""
    if not value:
        return ""
    j = to_jalali(value)
    text = f"{j.day} {MONTHS[j.month - 1]} {j.year}"
    return to_fa_digits(text) if fa else text


def format_jdatetime(value, fa=True):
    """۱۴۰۵/۰۹/۱۸ ۱۴:۳۰ (ساعت به وقت محلی)."""
    if not value:
        return ""
    if isinstance(value, datetime) and timezone.is_aware(value):
        value = timezone.localtime(value)
    text = format_jdate(value, fa=False)
    if isinstance(value, datetime):
        text += f" {value:%H:%M}"
    return to_fa_digits(text) if fa else text


def humanize_days(days):
    if days < 0:
        return "در آینده"
    if days == 0:
        return "امروز"
    if days == 1:
        return "دیروز"
    if days < 7:
        text = f"{days} روز پیش"
    elif days < 30:
        text = f"{days // 7} هفته پیش"
    elif days < 365:
        text = f"{days // 30} ماه پیش"
    else:
        text = f"{days // 365} سال پیش"
    return to_fa_digits(text)


def days_ago(value):
    if not value:
        return ""
    return humanize_days((timezone.localdate() - _as_date(value)).days)


def _parse_parts(text):
    text = to_en_digits(text or "")
    match = _PATTERN.match(text)
    if not match:
        raise ValidationError(f"تاریخ شمسی را به این شکل وارد کنید: {EXAMPLE}", code="invalid")
    year, month, day, hour, minute, second = match.groups()
    year, month, day = int(year), int(month), int(day)
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise ValidationError(
            f"سال باید شمسی باشد (مثلاً {to_fa_digits(1405)}). تاریخ میلادی پذیرفته نمی‌شود.", code="invalid")
    return year, month, day, hour, minute, second


def parse_jalali_date(text):
    year, month, day, *_ = _parse_parts(text)
    try:
        return jdatetime.date(year, month, day).togregorian()
    except ValueError:
        raise ValidationError("این تاریخ در تقویم شمسی وجود ندارد.", code="invalid")


def parse_jalali_datetime(text):
    year, month, day, hour, minute, second = _parse_parts(text)
    if hour is None:
        raise ValidationError(f"ساعت را هم وارد کنید، مثلاً {EXAMPLE} ۱۴:۳۰", code="invalid")
    try:
        naive = jdatetime.datetime(year, month, day, int(hour), int(minute), int(second or 0)).togregorian()
    except ValueError:
        raise ValidationError("این تاریخ یا ساعت معتبر نیست.", code="invalid")
    return timezone.make_aware(naive, timezone.get_current_timezone())


class JalaliDateInput(forms.TextInput):
    """ورودی تاریخ شمسی با انتخابگر تاریخ (date-picker)."""

    input_type = "text"

    def __init__(self, attrs=None):
        base = {"data-jdp": "", "data-jdp-only-date": "", "autocomplete": "off",
                "dir": "ltr", "placeholder": "1405/09/18"}
        base.update(attrs or {})
        super().__init__(base)

    def format_value(self, value):
        # ارقام انگلیسی: انتخابگر فقط همین‌ها را می‌خواند و ماه جاری را درست باز می‌کند
        if isinstance(value, (date, datetime)):
            return format_jdate(value, fa=False)
        return value or ""


class JalaliDateTimeInput(forms.TextInput):
    """ورودی تاریخ و ساعت شمسی."""

    input_type = "text"

    def __init__(self, attrs=None):
        base = {"data-jdp": "", "autocomplete": "off", "dir": "ltr",
                "placeholder": "1405/09/18 14:30"}
        base.update(attrs or {})
        super().__init__(base)

    def format_value(self, value):
        if isinstance(value, (date, datetime)):
            return format_jdatetime(value, fa=False)
        return value or ""


class JalaliDateField(forms.Field):
    widget = JalaliDateInput

    def to_python(self, value):
        if value in self.empty_values or not str(value).strip():
            return None
        return parse_jalali_date(value)


class JalaliDateTimeField(forms.Field):
    widget = JalaliDateTimeInput

    def to_python(self, value):
        if value in self.empty_values or not str(value).strip():
            return None
        return parse_jalali_datetime(value)
