import ipaddress
import re

from django.core.exceptions import ValidationError

# فقط این کاراکترها در ورودی MAC مجاز هستند: رقم‌های هگز و جداکننده‌های رایج
_MAC_ALLOWED = re.compile(r"^[0-9A-Fa-f:\-.\s]+$")
_NOT_HEX = re.compile(r"[^0-9A-Fa-f]")


def normalize_mac(value):
    """هر قالب رایج MAC را به AA:BB:CC:DD:EE:FF تبدیل می‌کند.

    ورودی خالی، رشته خالی برمی‌گرداند. ورودی نامعتبر ValidationError می‌دهد.
    """
    value = (value or "").strip()
    if not value:
        return ""
    if not _MAC_ALLOWED.match(value):
        raise ValidationError("MAC فقط می‌تواند شامل ارقام هگز (0-9 و A-F) و جداکننده باشد.")
    digits = _NOT_HEX.sub("", value).upper()
    if len(digits) != 12:
        raise ValidationError("MAC باید ۱۲ رقم هگز باشد (مثلاً 78:9A:18:0E:DD:34).")
    if digits in {"000000000000", "FFFFFFFFFFFF"}:
        raise ValidationError("این MAC معتبر نیست (تماماً صفر یا broadcast).")
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def validate_subnet_mask(value):
    """ماسک باید به‌صورت نقطه‌ای و پیوسته باشد، مثل 255.255.255.0 (نه /24 و نه wildcard)."""
    if not value:
        return
    try:
        mask = ipaddress.IPv4Address(value)
        network = ipaddress.IPv4Network(f"0.0.0.0/{value}")
    except ValueError:
        raise ValidationError("ماسک زیرشبکه معتبر نیست (مثلاً 255.255.255.0).")
    # IPv4Network ماسک معکوس (wildcard) را هم می‌پذیرد؛ اینجا رد می‌شود
    if network.netmask != mask:
        raise ValidationError("ماسک زیرشبکه معتبر نیست (مثلاً 255.255.255.0).")
