from django import template
from django.utils.html import format_html

from .. import jalali

register = template.Library()


@register.filter
def jdate(value):
    """۱۴۰۵/۰۹/۱۸"""
    if not value:
        return "—"
    return format_html('<bdi dir="ltr">{}</bdi>', jalali.format_jdate(value))


@register.filter
def jdate_long(value):
    """۱۸ آذر ۱۴۰۵"""
    return jalali.format_jdate_long(value) if value else "—"


@register.filter(name="jdatetime")
def jdatetime_filter(value):
    """۱۴۰۵/۰۹/۱۸ ۱۴:۳۰"""
    if not value:
        return "—"
    return format_html('<bdi dir="ltr">{}</bdi>', jalali.format_jdatetime(value))


@register.filter
def jago(value):
    """۳ روز پیش"""
    return jalali.days_ago(value)


@register.filter
def fa(value):
    """ارقام فارسی (برای شمارش‌ها؛ IP و MAC را با این فیلتر نمایش ندهید)."""
    return jalali.to_fa_digits(value)
