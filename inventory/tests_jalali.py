from datetime import date, datetime, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.template import Context, Template
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import jalali
from .forms import AssetForm, VerificationForm
from .models import Asset, AssetType, Branch, Verification

User = get_user_model()


class ConversionTests(TestCase):
    def test_known_dates_both_ways(self):
        pairs = [(date(2026, 12, 9), "1405/09/18"), (date(2024, 3, 20), "1403/01/01"),
                 (date(2025, 3, 20), "1403/12/30"),  # ۳۰ اسفند سال کبیسه
                 (date(2025, 3, 21), "1404/01/01")]
        for gregorian, text in pairs:
            self.assertEqual(jalali.format_jdate(gregorian, fa=False), text)
            self.assertEqual(jalali.parse_jalali_date(text), gregorian)

    def test_persian_digits_in_and_out(self):
        self.assertEqual(jalali.format_jdate(date(2026, 12, 9)), "۱۴۰۵/۰۹/۱۸")
        self.assertEqual(jalali.parse_jalali_date("۱۴۰۵/۰۹/۱۸"), date(2026, 12, 9))
        self.assertEqual(jalali.parse_jalali_date("١٤٠٥-٠٩-١٨"), date(2026, 12, 9))  # ارقام عربی و جداکننده -
        self.assertEqual(jalali.format_jdate_long(date(2026, 12, 9)), "۱۸ آذر ۱۴۰۵")

    def test_invalid_input_is_rejected_with_clear_message(self):
        for bad in ["1404/12/30", "1405/13/01", "1405/02/32", "abc", "1405/9", "2026/12/09", "1200/01/01"]:
            with self.assertRaises(ValidationError, msg=bad):
                jalali.parse_jalali_date(bad)

    def test_datetime_parse_and_format_use_local_time(self):
        value = jalali.parse_jalali_datetime("1405/09/18 14:30")
        self.assertTrue(timezone.is_aware(value))
        self.assertEqual(timezone.localtime(value).strftime("%Y-%m-%d %H:%M"), "2026-12-09 14:30")
        self.assertEqual(jalali.format_jdatetime(value, fa=False), "1405/09/18 14:30")
        self.assertEqual(jalali.format_jdatetime(value), "۱۴۰۵/۰۹/۱۸ ۱۴:۳۰")
        with self.assertRaises(ValidationError):
            jalali.parse_jalali_datetime("1405/09/18")  # بدون ساعت
        with self.assertRaises(ValidationError):
            jalali.parse_jalali_datetime("1405/09/18 25:00")

    def test_late_evening_stays_on_same_local_day(self):
        value = jalali.parse_jalali_datetime("1405/09/18 23:50")
        self.assertEqual(jalali.format_jdate(value, fa=False), "1405/09/18")

    def test_humanize_days(self):
        cases = {0: "امروز", 1: "دیروز", 3: "۳ روز پیش", 14: "۲ هفته پیش", 60: "۲ ماه پیش", 800: "۲ سال پیش"}
        for days, text in cases.items():
            self.assertEqual(jalali.humanize_days(days), text)

    def test_template_filters(self):
        html = Template("{% load jalali %}{{ d|jdate }}|{{ dt|jdatetime }}|{{ n|fa }}|{{ none|jdate }}").render(
            Context({"d": date(2026, 12, 9), "dt": datetime(2026, 12, 9, 8, 5), "n": 1234, "none": None}))
        self.assertIn("۱۴۰۵/۰۹/۱۸", html)
        self.assertIn("۱۴۰۵/۰۹/۱۸ ۰۸:۰۵", html)
        self.assertIn("۱۲۳۴", html)
        self.assertTrue(html.endswith("|—"))


class FormFieldTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="مرکزی", city="کرمان")

    def asset_data(self, **extra):
        data = {"branch": self.branch.pk, "name": "PC", "asset_type": "desktop", "status": "active",
                "manufacturer": "", "model": "", "serial_number": "", "asset_tag": "", "hostname": "",
                "os": "", "location": "", "assigned_to": "", "notes": "",
                "last_cleaned_at": "", "os_installed_at": ""}
        data.update(extra)
        return data

    def test_asset_maintenance_dates_accept_jalali(self):
        form = AssetForm(self.asset_data(last_cleaned_at="1405/08/01", os_installed_at="۱۴۰۴/۰۱/۱۵"))
        self.assertTrue(form.is_valid(), form.errors)
        asset = form.save()
        self.assertEqual(asset.last_cleaned_at, jalali.parse_jalali_date("1405/08/01"))
        self.assertEqual(asset.os_installed_at, jalali.parse_jalali_date("1404/01/15"))

    def test_asset_dates_can_be_empty_and_are_shown_in_jalali_when_editing(self):
        asset = AssetForm(self.asset_data()).save()
        self.assertIsNone(asset.last_cleaned_at)
        asset.last_cleaned_at = date(2026, 12, 9)
        html = AssetForm(instance=asset)["last_cleaned_at"].as_widget()
        self.assertIn('value="1405/09/18"', html)
        self.assertIn("data-jdp", html)

    def test_future_and_gregorian_dates_are_rejected(self):
        tomorrow = jalali.format_jdate(timezone.localdate() + timedelta(days=2), fa=False)
        self.assertIn("last_cleaned_at", AssetForm(self.asset_data(last_cleaned_at=tomorrow)).errors)
        self.assertIn("os_installed_at", AssetForm(self.asset_data(os_installed_at="2026-12-09")).errors)

    def test_verification_form_jalali_datetime(self):
        asset = Asset.objects.create(branch=self.branch, name="PC", asset_type=AssetType.DESKTOP)
        form = VerificationForm({"verified_at": "1405/09/18 10:15", "method": "nmap", "outcome": "confirmed",
                                 "notes": "", "evidence_reference": ""})
        self.assertTrue(form.is_valid(), form.errors)
        v = form.save(commit=False); v.asset = asset; v.save()
        self.assertEqual(jalali.format_jdatetime(v.verified_at, fa=False), "1405/09/18 10:15")

    def test_verification_initial_is_now_in_jalali(self):
        html = VerificationForm()["verified_at"].as_widget()
        today = jalali.format_jdate(timezone.localdate(), fa=False)
        self.assertIn(today, html)


class BranchCodeAndMaintenanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="pass12345")

    def setUp(self):
        self.client.force_login(self.admin)

    def test_branch_code_is_optional_and_unique_only_when_set(self):
        url = reverse("inventory:branch_create")
        for name in ("الف", "ب"):  # دو شعبه بدون کد
            response = self.client.post(url, {"name": name, "code": "", "city": "کرمان", "is_active": "on"})
            self.assertEqual(response.status_code, 302)
        self.assertEqual(Branch.objects.filter(code="").count(), 2)
        self.client.post(url, {"name": "ج", "code": "  کد-۱ ", "city": "بم", "is_active": "on"})
        self.assertEqual(Branch.objects.get(name="ج").code, "کد-۱")
        response = self.client.post(url, {"name": "د", "code": "کد-۱", "city": "بم", "is_active": "on"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("code", response.context["form"].errors)

    def test_branch_without_code_renders_everywhere(self):
        branch = Branch.objects.create(name="بدون کد", city="کرمان")
        for name, args in [("inventory:branch_list", []), ("inventory:branch_detail", [branch.pk]),
                           ("inventory:branch_update", [branch.pk])]:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, name)

    def test_quick_mark_today(self):
        branch = Branch.objects.create(name="مرکزی", city="کرمان")
        asset = Asset.objects.create(branch=branch, name="PC", asset_type=AssetType.DESKTOP)
        self.client.post(reverse("inventory:asset_mark", args=[asset.pk, "cleaned"]))
        self.client.post(reverse("inventory:asset_mark", args=[asset.pk, "os"]))
        asset.refresh_from_db()
        self.assertEqual((asset.last_cleaned_at, asset.os_installed_at), (timezone.localdate(),) * 2)
        self.assertEqual(self.client.post(reverse("inventory:asset_mark", args=[asset.pk, "x"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("inventory:asset_mark", args=[asset.pk, "os"])).status_code, 405)

    def test_detail_shows_maintenance_in_jalali(self):
        branch = Branch.objects.create(name="مرکزی", city="کرمان")
        asset = Asset.objects.create(branch=branch, name="PC", asset_type=AssetType.DESKTOP,
                                     last_cleaned_at=date(2026, 12, 9))
        response = self.client.get(reverse("inventory:asset_detail", args=[asset.pk]))
        self.assertContains(response, "۱۸ آذر ۱۴۰۵")
        self.assertContains(response, "ثبت نشده")  # تعویض سیستم‌عامل خالی است
