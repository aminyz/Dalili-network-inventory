import re

from django.db.models import Q, Value
from django.db.models.functions import Replace

from .jalali import to_en_digits, to_fa_digits
from .models import NetworkInterface
from .textnorm import normalize_text

_MAC_LIKE = re.compile(r"^[0-9A-Fa-f:\-.]+$")
_NOT_HEX = re.compile(r"[^0-9A-Fa-f]")


def search_assets(queryset, text):
    """جست‌وجوی یکپارچه: هر کلمه باید در یکی از فیلدها (نام، hostname، سریال، IP، MAC و ...) باشد.

    MAC را با هر جداکننده‌ای (: - .) می‌توان نوشت و بخشی از آن هم کافی است.
    """
    interfaces = NetworkInterface.objects.annotate(
        mac_plain=Replace("mac_address", Value(":"), Value("")))
    for raw in normalize_text(text or "").split():
        term = to_en_digits(raw)
        # نام‌ها ممکن است با ارقام فارسی یا انگلیسی ثبت شده باشند؛ هر دو را می‌گردیم
        condition = Q()
        for variant in {raw, term, to_fa_digits(term)}:
            condition |= (
                Q(name__icontains=variant) | Q(hostname__icontains=variant)
                | Q(serial_number__icontains=variant) | Q(asset_tag__icontains=variant)
                | Q(manufacturer__icontains=variant) | Q(model__icontains=variant)
                | Q(assigned_to__icontains=variant) | Q(location__icontains=variant)
            )
        interface_condition = Q(ip_address__icontains=term)
        if _MAC_LIKE.match(term):
            plain = _NOT_HEX.sub("", term).upper()
            if len(plain) >= 4:
                interface_condition |= Q(mac_plain__icontains=plain)
        condition |= Q(pk__in=interfaces.filter(interface_condition).values("asset_id"))
        queryset = queryset.filter(condition)
    return queryset
