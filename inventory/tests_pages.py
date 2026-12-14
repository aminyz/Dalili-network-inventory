from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (Asset, AssetStatus, AssetType, Branch, NetworkInterface, Verification,
                     VerificationMethod, VerificationOutcome)
from .jalali import format_jdatetime
from .search import search_assets

User = get_user_model()


def branch(**kw):
    data = {"name": "شعبه مرکزی", "code": "krm-01", "city": "کرمان"}
    data.update(kw)
    return Branch.objects.create(**data)


def asset(b=None, **kw):
    data = {"branch": b or Branch.objects.first() or branch(), "name": "PC-01", "asset_type": AssetType.DESKTOP}
    data.update(kw)
    return Asset.objects.create(**data)


def verify(a, outcome=VerificationOutcome.CONFIRMED, days_ago=0, notes=""):
    return Verification.objects.create(
        asset=a, method=VerificationMethod.NMAP, outcome=outcome, notes=notes,
        verified_at=timezone.now() - timedelta(days=days_ago))


class SearchTests(TestCase):
    def setUp(self):
        self.b = branch()
        self.router = asset(self.b, name="روتر اصلی", asset_type=AssetType.ROUTER,
                            manufacturer="MikroTik", serial_number="SN-ROUTER-1")
        NetworkInterface.objects.create(asset=self.router, name="ether1",
                                        ip_address="192.168.1.254", mac_address="78:9A:18:0E:DD:34")
        self.pc = asset(self.b, name="PC-Accounting", hostname="acc-01")
        NetworkInterface.objects.create(asset=self.pc, name="Ethernet", ip_address="192.168.1.63")

    def names(self, text):
        return sorted(search_assets(Asset.objects.all(), text).values_list("name", flat=True))

    def test_by_name_hostname_serial_manufacturer(self):
        self.assertEqual(self.names("accounting"), ["PC-Accounting"])
        self.assertEqual(self.names("acc-01"), ["PC-Accounting"])
        self.assertEqual(self.names("sn-router"), ["روتر اصلی"])
        self.assertEqual(self.names("mikrotik"), ["روتر اصلی"])

    def test_by_ip_full_and_partial(self):
        self.assertEqual(self.names("192.168.1.254"), ["روتر اصلی"])
        self.assertEqual(self.names(".63"), ["PC-Accounting"])
        self.assertEqual(len(self.names("192.168.1")), 2)

    def test_mac_with_any_separator_and_partial(self):
        for text in ["78:9A:18:0E:DD:34", "78-9a-18-0e-dd-34", "789a.180e.dd34", "789A180EDD34", "18:0e:dd"]:
            self.assertEqual(self.names(text), ["روتر اصلی"], text)

    def test_multiple_terms_are_and(self):
        self.assertEqual(self.names("mikrotik 254"), ["روتر اصلی"])
        self.assertEqual(self.names("mikrotik 63"), [])

    def test_empty_search_returns_all(self):
        self.assertEqual(len(self.names("")), 2)


class NeedsReviewTests(TestCase):
    def review(self, a):
        return Asset.objects.with_review_info().get(pk=a.pk).needs_review

    def test_never_verified_active_asset_needs_review(self):
        self.assertTrue(self.review(asset()))

    def test_recent_confirmed_is_ok(self):
        a = asset(); verify(a, days_ago=5)
        self.assertFalse(self.review(a))

    def test_old_confirmed_needs_review(self):
        a = asset(); verify(a, days_ago=120)
        self.assertTrue(self.review(a))

    def test_last_non_confirmed_needs_review(self):
        a = asset(); verify(a, days_ago=10); verify(a, VerificationOutcome.DISCREPANCY, days_ago=1, notes="مغایرت MAC")
        self.assertTrue(self.review(a))

    def test_latest_verification_wins(self):
        a = asset(); verify(a, VerificationOutcome.NOT_FOUND, days_ago=20); verify(a, days_ago=1)
        self.assertFalse(self.review(a))

    def test_inactive_status_never_needs_review(self):
        for status in (AssetStatus.IN_STORAGE, AssetStatus.RETIRED, AssetStatus.UNDER_REPAIR):
            self.assertFalse(self.review(asset(name=status, status=status)))


class AssetPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="pass12345")
        cls.plain = User.objects.create_user("plain", password="pass12345")

    def setUp(self):
        self.client.force_login(self.admin)
        self.b = branch()

    def payload(self, interfaces=(), **extra):
        data = {"branch": self.b.pk, "name": "PC-Test", "asset_type": "desktop", "status": "active",
                "manufacturer": "", "model": "", "serial_number": "", "asset_tag": "", "hostname": "",
                "os": "", "location": "", "assigned_to": "", "notes": "",
                "interfaces-TOTAL_FORMS": len(interfaces), "interfaces-INITIAL_FORMS": 0,
                "interfaces-MIN_NUM_FORMS": 0, "interfaces-MAX_NUM_FORMS": 1000}
        data.update(extra)
        for i, nic in enumerate(interfaces):
            row = {"name": "Ethernet", "ip_assignment": "unknown", "source": "manual"}
            row.update(nic)
            for key, value in row.items():
                data[f"interfaces-{i}-{key}"] = value
        return data

    def test_anonymous_and_plain_user_blocked(self):
        a = asset(self.b)
        urls = [reverse("inventory:asset_list"), reverse("inventory:asset_create"),
                reverse("inventory:asset_detail", args=[a.pk]), reverse("inventory:asset_update", args=[a.pk]),
                reverse("inventory:asset_delete", args=[a.pk]), reverse("inventory:verification_list"),
                reverse("inventory:verification_create", args=[a.pk])]
        self.client.logout()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302, url)
        self.client.force_login(self.plain)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_list_filters_and_search(self):
        other = branch(name="شعبه بم", code="bam-01", city="بم")
        asset(self.b, name="A", asset_type=AssetType.ROUTER)
        asset(other, name="B", asset_type=AssetType.PRINTER, status=AssetStatus.RETIRED)
        url = reverse("inventory:asset_list")
        count = lambda **p: self.client.get(url, p).context["page_obj"].paginator.count
        self.assertEqual(count(), 2)
        self.assertEqual(count(branch=other.pk), 1)
        self.assertEqual(count(type="router"), 1)
        self.assertEqual(count(status="retired"), 1)
        self.assertEqual(count(q="A"), 1)
        self.assertEqual(count(review="1"), 1)  # دارایی بازنشسته هرگز «نیازمند بررسی» نیست

    def test_list_pagination_keeps_filters(self):
        for i in range(30):
            asset(self.b, name=f"PC-{i:02d}")
        response = self.client.get(reverse("inventory:asset_list"), {"q": "PC"})
        self.assertEqual(len(response.context["assets"]), 25)
        self.assertContains(response, "?q=PC&page=2")

    def test_create_asset_with_interfaces(self):
        response = self.client.post(reverse("inventory:asset_create"), self.payload([
            {"name": "Ethernet", "mac_address": "24-6a-0e-18-8e-17", "ip_address": "192.168.1.63",
             "subnet_mask": "255.255.255.0", "gateway": "192.168.1.254", "is_primary": "on"},
            {"name": "Wi-Fi", "mac_address": "94:BB:43:99:7A:4D"},
        ]))
        created = Asset.objects.get(name="PC-Test")
        self.assertRedirects(response, reverse("inventory:asset_detail", args=[created.pk]))
        self.assertEqual(created.interfaces.count(), 2)
        self.assertEqual(created.primary_interface.mac_address, "24:6A:0E:18:8E:17")

    def test_create_prefills_branch_from_query(self):
        response = self.client.get(reverse("inventory:asset_create"), {"branch": self.b.pk})
        self.assertEqual(response.context["form"].initial["branch"], str(self.b.pk))

    def test_empty_interface_row_is_ignored(self):
        self.client.post(reverse("inventory:asset_create"), self.payload([{"name": ""}]))
        self.assertEqual(Asset.objects.get(name="PC-Test").interfaces.count(), 0)

    def test_duplicate_mac_in_one_submission_is_reported(self):
        response = self.client.post(reverse("inventory:asset_create"), self.payload([
            {"name": "Ethernet", "mac_address": "24:6A:0E:18:8E:17"},
            {"name": "Wi-Fi", "mac_address": "24-6a-0e-18-8e-17"},
        ]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "دو بار وارد شده")
        self.assertFalse(Asset.objects.filter(name="PC-Test").exists())

    def test_two_primaries_and_bad_values_are_reported(self):
        response = self.client.post(reverse("inventory:asset_create"), self.payload([
            {"name": "A", "is_primary": "on"}, {"name": "B", "is_primary": "on"}]))
        self.assertContains(response, "فقط یک رابط شبکه می‌تواند")
        response = self.client.post(reverse("inventory:asset_create"), self.payload([
            {"name": "A", "ip_address": "300.1.1.1", "subnet_mask": "255.0.255.0", "mac_address": "zz"}]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Asset.objects.filter(name="PC-Test").exists())

    def test_duplicate_serial_shows_error_on_form(self):
        asset(self.b, name="Old", serial_number="SN1")
        response = self.client.post(reverse("inventory:asset_create"), self.payload(serial_number="SN1"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("serial_number", response.context["form"].errors)
        self.assertContains(response, "دارایی دیگری با این شماره سریال")

    def test_inactive_branch_not_offered_for_new_asset(self):
        branch(name="غیرفعال", code="off-01", city="بم", is_active=False)
        form = self.client.get(reverse("inventory:asset_create")).context["form"]
        self.assertEqual(list(form.fields["branch"].queryset), [self.b])

    def test_update_swaps_primary_and_deletes_interface(self):
        a = asset(self.b)
        first = NetworkInterface.objects.create(asset=a, name="Ethernet", mac_address="24:6A:0E:18:8E:17")
        second = NetworkInterface.objects.create(asset=a, name="Wi-Fi", mac_address="94:BB:43:99:7A:4D")
        extra = {"interfaces-TOTAL_FORMS": 2, "interfaces-INITIAL_FORMS": 2,
                 "interfaces-0-id": first.pk, "interfaces-0-asset": a.pk, "interfaces-0-name": "Ethernet",
                 "interfaces-0-mac_address": first.mac_address, "interfaces-0-ip_assignment": "unknown",
                 "interfaces-0-source": "manual", "interfaces-0-DELETE": "on",
                 "interfaces-1-id": second.pk, "interfaces-1-asset": a.pk, "interfaces-1-name": "Wi-Fi",
                 "interfaces-1-mac_address": second.mac_address, "interfaces-1-ip_assignment": "unknown",
                 "interfaces-1-source": "manual", "interfaces-1-is_primary": "on"}
        data = self.payload(name="PC-01", **extra)
        data["interfaces-TOTAL_FORMS"] = 2
        data["interfaces-INITIAL_FORMS"] = 2
        response = self.client.post(reverse("inventory:asset_update", args=[a.pk]), data)
        self.assertRedirects(response, reverse("inventory:asset_detail", args=[a.pk]))
        self.assertEqual(list(a.interfaces.values_list("name", flat=True)), ["Wi-Fi"])
        self.assertTrue(a.interfaces.get().is_primary)

    def test_detail_shows_duplicate_ip_warning_and_history(self):
        a = asset(self.b, name="PC-A")
        c = asset(self.b, name="PC-B")
        NetworkInterface.objects.create(asset=a, name="Ethernet", ip_address="192.168.1.50")
        NetworkInterface.objects.create(asset=c, name="Ethernet", ip_address="192.168.1.50")
        response = self.client.get(reverse("inventory:asset_detail", args=[a.pk]))
        self.assertContains(response, "IP مشترک با")
        self.assertContains(response, "PC-B")

    def test_delete_asset_flow(self):
        a = asset(self.b)
        NetworkInterface.objects.create(asset=a, name="Ethernet")
        verify(a)
        page = self.client.get(reverse("inventory:asset_delete", args=[a.pk]))
        self.assertEqual((page.context["interface_count"], page.context["verification_count"]), (1, 1))
        response = self.client.post(reverse("inventory:asset_delete", args=[a.pk]))
        self.assertRedirects(response, reverse("inventory:branch_detail", args=[self.b.pk]))
        self.assertFalse(Asset.objects.filter(pk=a.pk).exists())

    def test_branch_page_links_to_asset_create(self):
        response = self.client.get(reverse("inventory:branch_detail", args=[self.b.pk]))
        self.assertContains(response, f"{reverse('inventory:asset_create')}?branch={self.b.pk}")


class VerificationPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="pass12345")

    def setUp(self):
        self.client.force_login(self.admin)
        self.asset = asset(branch())

    def post_data(self, **extra):
        data = {"verified_at": format_jdatetime(timezone.localtime() - timedelta(hours=1), fa=False),
                "method": "nmap", "outcome": "confirmed", "notes": "", "evidence_reference": ""}
        data.update(extra)
        return data

    def test_create_sets_user_and_asset(self):
        url = reverse("inventory:verification_create", args=[self.asset.pk])
        response = self.client.post(url, self.post_data(evidence_reference="07_ports_common.nmap"))
        self.assertRedirects(response, reverse("inventory:asset_detail", args=[self.asset.pk]))
        v = Verification.objects.get()
        self.assertEqual((v.asset, v.verified_by), (self.asset, self.admin))

    def test_create_page_defaults_to_last_used_method(self):
        Verification.objects.create(asset=self.asset, verified_by=self.admin, method="physical")
        response = self.client.get(reverse("inventory:verification_create", args=[self.asset.pk]))
        self.assertEqual(response.context["form"].initial["method"], "physical")

    def test_discrepancy_needs_notes_and_future_is_rejected(self):
        url = reverse("inventory:verification_create", args=[self.asset.pk])
        self.assertEqual(self.client.post(url, self.post_data(outcome="discrepancy")).status_code, 200)
        future = format_jdatetime(timezone.localtime() + timedelta(days=2), fa=False)
        self.assertEqual(self.client.post(url, self.post_data(verified_at=future)).status_code, 200)
        self.assertEqual(Verification.objects.count(), 0)

    def test_new_verification_clears_needs_review(self):
        self.assertTrue(Asset.objects.with_review_info().get().needs_review)
        self.client.post(reverse("inventory:verification_create", args=[self.asset.pk]), self.post_data())
        self.assertFalse(Asset.objects.with_review_info().get().needs_review)

    def test_edit_and_delete_verification(self):
        v = verify(self.asset)
        self.client.post(reverse("inventory:verification_update", args=[v.pk]),
                         self.post_data(outcome="discrepancy", notes="MAC متفاوت است"))
        v.refresh_from_db()
        self.assertEqual((v.outcome, v.notes), ("discrepancy", "MAC متفاوت است"))
        self.client.post(reverse("inventory:verification_delete", args=[v.pk]))
        self.assertEqual(Verification.objects.count(), 0)

    def test_list_filters(self):
        other = asset(branch(name="شعبه بم", code="bam-01", city="بم"), name="B")
        verify(self.asset); verify(other, VerificationOutcome.NOT_FOUND)
        url = reverse("inventory:verification_list")
        count = lambda **p: self.client.get(url, p).context["page_obj"].paginator.count
        self.assertEqual((count(), count(outcome="not_found"), count(branch=other.branch_id), count(q="PC")), (2, 1, 1, 1))


class DashboardTests(TestCase):
    def test_dashboard_numbers(self):
        admin = User.objects.create_superuser("admin", password="pass12345")
        self.client.force_login(admin)
        b = branch()
        ok = asset(b, name="OK"); verify(ok, days_ago=2)
        asset(b, name="Never")
        asset(b, name="Old", status=AssetStatus.RETIRED)
        response = self.client.get(reverse("reports:dashboard"))
        self.assertEqual((response.context["asset_total"], response.context["asset_active"],
                          response.context["review_total"], response.context["branch_active"]), (3, 2, 1, 1))
        self.assertEqual(response.context["branch_rows"][0].review_count, 1)
