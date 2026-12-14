import csv
import io
import os
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventory.models import (Asset, AssetType, Branch, NetworkInterface, Verification,
                              VerificationMethod, VerificationOutcome)
from reports.exports import safe_cell

User = get_user_model()


def parse_csv(response):
    text = response.content.decode("utf-8")
    assert text.startswith("\ufeff"), "BOM لازم است تا Excel فارسی را درست باز کند"
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


class ReportsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="pass12345")
        cls.plain = User.objects.create_user("plain", password="pass12345")

    def setUp(self):
        self.client.force_login(self.admin)
        self.b1 = Branch.objects.create(name="مرکزی", city="کرمان")
        self.b2 = Branch.objects.create(name="بم", city="بم")
        self.pc = Asset.objects.create(branch=self.b1, name="PC-1", asset_type=AssetType.DESKTOP,
                                       hostname="=cmd|' /C calc'!A0")
        Asset.objects.create(branch=self.b1, name="PC-2", asset_type=AssetType.DESKTOP)
        Asset.objects.create(branch=self.b1, name="Router", asset_type=AssetType.ROUTER)
        Asset.objects.create(branch=self.b2, name="Printer", asset_type=AssetType.PRINTER)
        NetworkInterface.objects.create(asset=self.pc, name="Ethernet", ip_address="192.168.1.63",
                                        mac_address="24:6A:0E:18:8E:17", subnet_mask="255.255.255.0")
        Verification.objects.create(asset=self.pc, method=VerificationMethod.NMAP,
                                    outcome=VerificationOutcome.CONFIRMED, verified_by=self.admin,
                                    verified_at=timezone.now() - timedelta(days=1))

    def test_permissions(self):
        urls = [reverse("reports:reports"), reverse("reports:export_assets"), reverse("reports:export_interfaces")]
        self.client.logout()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302, url)
        self.client.force_login(self.plain)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_report_matrix(self):
        response = self.client.get(reverse("reports:reports"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["type_headers"], ["Desktop", "Router", "Printer"])
        rows = {r["branch"]: r for r in response.context["matrix_rows"]}
        self.assertEqual(rows["مرکزی"]["cells"], [2, 1, 0])
        self.assertEqual(rows["مرکزی"]["total"], 3)
        self.assertEqual(rows["بم"]["cells"], [0, 0, 1])
        self.assertEqual(response.context["type_totals"], [2, 1, 1])
        self.assertEqual(response.context["grand_total"], 4)
        self.assertEqual(response.context["review_total"], 3)  # PC-1 بررسی شده؛ بقیه نه

    def test_report_page_renders_when_empty(self):
        Asset.objects.all().delete()
        self.assertEqual(self.client.get(reverse("reports:reports")).status_code, 200)

    def test_assets_csv_content_and_jalali_dates(self):
        response = self.client.get(reverse("reports:export_assets"))
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertRegex(response["Content-Disposition"], r'assets-14\d\d-\d\d-\d\d\.csv')
        rows = parse_csv(response)
        header, body = rows[0], rows[1:]
        self.assertEqual(len(body), 4)
        pc = next(r for r in body if r[1] == "PC-1")
        col = {name: i for i, name in enumerate(header)}
        self.assertEqual(pc[col["IP اصلی"]], "192.168.1.63")
        self.assertEqual(pc[col["MAC اصلی"]], "24:6A:0E:18:8E:17")
        self.assertRegex(pc[col["آخرین بررسی (شمسی)"]], r"^14\d\d/\d\d/\d\d$")
        self.assertEqual(pc[col["نتیجه آخرین بررسی"]], "تأییدشده")
        self.assertEqual(pc[col["نیازمند بررسی"]], "خیر")

    def test_csv_blocks_formula_injection(self):
        rows = parse_csv(self.client.get(reverse("reports:export_assets")))
        pc = next(r for r in rows if r[1] == "PC-1")
        hostname = pc[rows[0].index("Hostname")]
        self.assertTrue(hostname.startswith("'="), hostname)
        for dangerous in ["=1+1", "+cmd", "-2", "@SUM(A1)"]:
            self.assertTrue(safe_cell(dangerous).startswith("'"))
        self.assertEqual(safe_cell("192.168.1.1"), "192.168.1.1")
        self.assertEqual(safe_cell(None), "")

    def test_csv_respects_filters(self):
        rows = parse_csv(self.client.get(reverse("reports:export_assets"), {"branch": self.b2.pk}))
        self.assertEqual([r[1] for r in rows[1:]], ["Printer"])
        rows = parse_csv(self.client.get(reverse("reports:export_assets"), {"q": "24-6a-0e"}))
        self.assertEqual([r[1] for r in rows[1:]], ["PC-1"])

    def test_interfaces_csv(self):
        rows = parse_csv(self.client.get(reverse("reports:export_interfaces")))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1], "PC-1")
        self.assertEqual(rows[1][rows[0].index("IP")], "192.168.1.63")


class ImportCommandTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="شعبه مرکزی", code="krm", city="کرمان")
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def run_import(self, content, *args):
        path = os.path.join(self.dir.name, "assets.csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(content)
        out, err = io.StringIO(), io.StringIO()
        call_command("import_assets", path, *args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    CSV = ("name,type,manufacturer,model,hostname,ip,mac,subnet_mask,gateway,source,status\n"
           "روتر اصلی,Router,MikroTik,RB4011,gw,192.168.1.254,78-9a-18-0e-dd-34,255.255.255.0,,nmap,\n"
           "PC-08,desktop,ASUS,,,192.168.1.8,58:11:22:dc:25:b2,,,arp,فعال\n"
           "پرینتر,چاپگر??,HP,,,,,,,,\n")

    def test_dry_run_saves_nothing(self):
        out, err = self.run_import(self.CSV, "--branch", "شعبه مرکزی")
        self.assertEqual(Asset.objects.count(), 0)
        self.assertIn("2 دستگاه جدید", out)
        self.assertIn("1 خطا", out)
        self.assertIn("سطر 4", err)
        self.assertIn("--commit", out)

    def test_commit_creates_assets_and_interfaces(self):
        self.run_import(self.CSV, "--branch", "krm", "--commit")  # با کد شعبه
        self.assertEqual(Asset.objects.count(), 2)
        router = Asset.objects.get(name="روتر اصلی")
        self.assertEqual((router.asset_type, router.manufacturer), ("router", "MikroTik"))
        nic = router.interfaces.get()
        self.assertEqual((nic.ip_address, nic.mac_address, nic.source, nic.is_primary),
                         ("192.168.1.254", "78:9A:18:0E:DD:34", "nmap", True))
        self.assertEqual(Asset.objects.get(name="PC-08").status, "active")

    def test_second_run_skips_existing(self):
        self.run_import(self.CSV, "--branch", "شعبه مرکزی", "--commit")
        out, _ = self.run_import(self.CSV, "--branch", "شعبه مرکزی", "--commit")
        self.assertIn("0 دستگاه جدید، 2 تکراری", out)
        self.assertEqual(Asset.objects.count(), 2)

    def test_bad_rows_are_reported_not_fatal(self):
        content = ("name,type,ip,mac\n"
                   "A,desktop,300.1.1.1,\n"
                   "B,desktop,192.168.1.5,zz\n"
                   "C,desktop,192.168.1.6,\n")
        out, err = self.run_import(content, "--branch", "شعبه مرکزی", "--commit")
        self.assertEqual(list(Asset.objects.values_list("name", flat=True)), ["C"])
        self.assertIn("سطر 2", err)
        self.assertIn("سطر 3", err)

    def test_unknown_branch_and_missing_header(self):
        _, err = self.run_import("name\nX\n", "--branch", "نامعلوم", "--commit")
        self.assertIn("پیدا نشد", err)
        with self.assertRaises(CommandError):
            self.run_import("title\nX\n", "--branch", "krm")

    def test_branch_column_in_file_overrides_default(self):
        other = Branch.objects.create(name="شعبه بم", city="بم")
        self.run_import("branch,name\nشعبه بم,PC-X\n", "--commit")
        self.assertEqual(Asset.objects.get(name="PC-X").branch, other)
