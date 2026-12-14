"""یکسان‌سازی متن فارسی تا جست‌وجو و تکراری‌یابی درست کار کند."""
from .jalali import to_en_digits

_ARABIC_TO_PERSIAN = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "\u200f": "", "\u200e": "",
})


def normalize_text(value):
    """ی و ک عربی را به فارسی تبدیل می‌کند (ارقام را دست نمی‌زند)."""
    return str(value).translate(_ARABIC_TO_PERSIAN) if value else value


def latin_digits(value):
    """برای فیلدهای فنی (IP، MAC، سریال، hostname): ارقام فارسی و عربی → انگلیسی."""
    return to_en_digits(value) if value else value
