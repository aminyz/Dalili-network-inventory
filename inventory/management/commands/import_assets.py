"""ورود دسته‌جمعی دارایی‌ها از فایل CSV.

نمونه:
    python manage.py import_assets assets.csv --branch "شعبه مرکزی"            (فقط بررسی، چیزی ذخیره نمی‌شود)
    python manage.py import_assets assets.csv --branch "شعبه مرکزی" --commit   (ذخیره واقعی)

ستون‌های CSV (فقط name لازم است؛ ترتیب مهم نیست):
    branch, name, type, manufacturer, model, serial_number, asset_tag, hostname, os, status,
    floor, room, location, assigned_to, ip, mac, subnet_mask, gateway, ip_assignment, source, notes
اگر ستون branch نباشد یا خالی باشد، مقدار --branch استفاده می‌شود (نام یا کد شعبه).
هر ردیف یک دستگاه با حداکثر یک رابط شبکه است. دستگاهی که در همان شعبه با همان نام وجود دارد رد می‌شود.
"""
import csv

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from inventory.models import (Asset, AssetStatus, AssetType, Branch, Floor, InfoSource, IPAssignment,
                              NetworkInterface, Room)


def _lookup(choices):
    """نگاشت مقدار، برچسب و حروف کوچک آن‌ها به کلید داخلی."""
    table = {}
    for key, label in choices:
        for alias in (key, label, key.replace("_", " "), label.replace(" ", "")):
            table[str(alias).strip().lower()] = key
    return table


TYPES = _lookup(AssetType.choices)
STATUSES = _lookup(AssetStatus.choices)
SOURCES = _lookup(InfoSource.choices)
ASSIGNMENTS = _lookup(IPAssignment.choices)


def pick(table, value, default, label):
    value = (value or "").strip().lower()
    if not value:
        return default
    if value not in table:
        raise ValueError(f"مقدار «{value}» برای {label} معتبر نیست")
    return table[value]


class Command(BaseCommand):
    help = "ورود دسته‌جمعی دارایی‌ها از CSV (پیش‌فرض: فقط بررسی؛ برای ذخیره --commit بزنید)"

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--branch", help="نام یا کد شعبه برای ردیف‌هایی که ستون branch ندارند")
        parser.add_argument("--commit", action="store_true", help="تغییرات واقعاً ذخیره شود")
        parser.add_argument("--encoding", default="utf-8-sig")

    def find_branch(self, text):
        text = (text or "").strip()
        branch = Branch.objects.filter(name=text).first() or (
            Branch.objects.filter(code=text).first() if text else None)
        if not branch:
            raise ValueError(f"شعبه «{text}» پیدا نشد")
        if not branch.is_active:
            raise ValueError(f"شعبه «{branch.name}» غیرفعال است")
        return branch

    def handle(self, *args, **options):
        try:
            handle = open(options["file"], newline="", encoding=options["encoding"])
        except OSError as error:
            raise CommandError(f"فایل باز نشد: {error}")
        with handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            raise CommandError("فایل خالی است")
        if "name" not in rows[0]:
            raise CommandError("ستون name در سطر اول (هدر) فایل پیدا نشد")

        created, skipped, errors = [], [], []
        with transaction.atomic():
            for number, raw in enumerate(rows, start=2):  # سطر ۱ هدر است
                row = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
                try:
                    with transaction.atomic():
                        result = self.import_row(row, options["branch"])
                except (ValueError, ValidationError) as error:
                    message = "؛ ".join(error.messages) if isinstance(error, ValidationError) else str(error)
                    errors.append((number, row.get("name", ""), message))
                    continue
                (created if result == "created" else skipped).append((number, row["name"]))
            if not options["commit"]:
                transaction.set_rollback(True)

        for number, name in skipped:
            self.stdout.write(f"  سطر {number}: «{name}» از قبل وجود دارد؛ رد شد")
        for number, name, message in errors:
            self.stderr.write(f"  سطر {number}: «{name}» ← {message}")
        mode = "ذخیره شد" if options["commit"] else "فقط بررسی شد (چیزی ذخیره نشد؛ برای ذخیره --commit بزنید)"
        self.stdout.write(self.style.SUCCESS(
            f"{len(created)} دستگاه جدید، {len(skipped)} تکراری، {len(errors)} خطا. {mode}"))

    def import_row(self, row, default_branch):
        if not row.get("name"):
            raise ValueError("ستون name خالی است")
        branch = self.find_branch(row.get("branch") or default_branch)
        if Asset.objects.filter(branch=branch, name=row["name"]).exists():
            return "skipped"

        asset = Asset(
            branch=branch, name=row["name"],
            asset_type=pick(TYPES, row.get("type"), AssetType.OTHER, "type"),
            status=pick(STATUSES, row.get("status"), AssetStatus.ACTIVE, "status"),
            manufacturer=row.get("manufacturer", ""), model=row.get("model", ""),
            serial_number=row.get("serial_number", ""), asset_tag=row.get("asset_tag", ""),
            hostname=row.get("hostname", ""), os=row.get("os", ""), location=row.get("location", ""),
            assigned_to=row.get("assigned_to", ""), notes=row.get("notes", ""),
        )
        if row.get("floor"):
            asset.floor, _ = Floor.objects.get_or_create(branch=branch, name=row["floor"])
            if row.get("room"):
                asset.room, _ = Room.objects.get_or_create(floor=asset.floor, name=row["room"])
        asset.full_clean()
        asset.save()

        if any(row.get(k) for k in ("ip", "mac", "subnet_mask", "gateway")):
            nic = NetworkInterface(
                asset=asset, name=row.get("interface") or "Ethernet",
                mac_address=row.get("mac", ""), ip_address=row.get("ip") or None,
                subnet_mask=row.get("subnet_mask", ""), gateway=row.get("gateway") or None,
                ip_assignment=pick(ASSIGNMENTS, row.get("ip_assignment"), IPAssignment.UNKNOWN, "ip_assignment"),
                source=pick(SOURCES, row.get("source"), InfoSource.MANUAL, "source"),
            )
            nic.full_clean()
            nic.save()
        return "created"
