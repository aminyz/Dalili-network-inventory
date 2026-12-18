import csv

from django.http import HttpResponse
from django.utils import timezone

from inventory.jalali import format_jdate, format_jdatetime
from inventory.models import AssetStatus, AssetType, NetworkInterface, VerificationOutcome

_DANGEROUS_START = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    """جلوگیری از «تزریق فرمول» در Excel: سلولی که با = + - @ شروع شود با ' پیش‌وند می‌گیرد."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_DANGEROUS_START):
        return "'" + text
    return text


def csv_response(filename_prefix, header, rows):
    """CSV با UTF-8 BOM تا Excel فارسی را درست باز کند. نام فایل شامل تاریخ شمسی است."""
    stamp = format_jdate(timezone.localdate(), fa=False).replace("/", "-")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename_prefix}-{stamp}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe_cell(cell) for cell in row])
    return response


ASSET_HEADER = [
    "شعبه", "نام دستگاه", "نوع", "سازنده", "مدل", "شماره سریال", "Asset Tag", "Hostname",
    "سیستم‌عامل", "IP اصلی", "MAC اصلی", "Subnet Mask", "Gateway", "وضعیت", "طبقه", "اتاق", "محل دقیق",
    "کاربر / مسئول", "آخرین بررسی (شمسی)", "نتیجه آخرین بررسی", "نیازمند بررسی",
    "آخرین تمیزکاری (شمسی)", "آخرین تعویض سیستم‌عامل (شمسی)",
]


def asset_rows(assets):
    types = dict(AssetType.choices)
    statuses = dict(AssetStatus.choices)
    outcomes = dict(VerificationOutcome.choices)
    for asset in assets:
        nic = asset.primary_interface
        yield [
            asset.branch.name, asset.name, types.get(asset.asset_type, ""), asset.manufacturer,
            asset.model, asset.serial_number, asset.asset_tag, asset.hostname, asset.os,
            nic.ip_address if nic else "", nic.mac_address if nic else "",
            nic.subnet_mask if nic else "", nic.gateway if nic else "",
            statuses.get(asset.status, ""), asset.floor.name if asset.floor_id else "",
            asset.room.name if asset.room_id else "", asset.location, asset.assigned_to,
            format_jdate(asset.last_verified_at, fa=False),
            outcomes.get(asset.last_outcome, "") if asset.last_outcome else "",
            "بله" if asset.needs_review else "خیر",
            format_jdate(asset.last_cleaned_at, fa=False),
            format_jdate(asset.os_installed_at, fa=False),
        ]


INTERFACE_HEADER = [
    "شعبه", "دستگاه", "نوع دستگاه", "رابط", "IP", "MAC", "Subnet Mask", "Gateway",
    "نوع تخصیص IP", "رابط اصلی", "منبع اطلاعات", "آخرین مشاهده (شمسی)",
]


def interface_rows():
    queryset = NetworkInterface.objects.select_related("asset", "asset__branch").order_by(
        "asset__branch__name", "asset__name", "-is_primary", "name")
    types = dict(AssetType.choices)
    for nic in queryset:
        yield [
            nic.asset.branch.name, nic.asset.name, types.get(nic.asset.asset_type, ""), nic.name,
            nic.ip_address, nic.mac_address, nic.subnet_mask, nic.gateway,
            nic.get_ip_assignment_display(), "بله" if nic.is_primary else "خیر",
            nic.get_source_display(), format_jdatetime(nic.last_seen_at, fa=False),
        ]
