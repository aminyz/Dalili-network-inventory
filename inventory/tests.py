from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (Asset, AssetType, Branch, NetworkInterface, Verification,
                     VerificationMethod, VerificationOutcome)
from .validators import normalize_mac, validate_subnet_mask

User = get_user_model()


def make_branch(**kwargs):
    data = {"name": "شعبه مرکزی", "code": "krm-01", "city": "کرمان"}
    data.update(kwargs)
    return Branch.objects.create(**data)


def make_asset(branch=None, **kwargs):
    data = {"branch": branch or make_branch(), "name": "PC-01", "asset_type": AssetType.DESKTOP}
    data.update(kwargs)
    return Asset.objects.create(**data)


class ValidatorTests(TestCase):
    def test_mac_formats_are_normalized(self):
        expected = "78:9A:18:0E:DD:34"
        for raw in ["78:9a:18:0e:dd:34", "78-9A-18-0E-DD-34", "789a.180e.dd34", " 789A180EDD34 "]:
            self.assertEqual(normalize_mac(raw), expected)

    def test_empty_mac_is_allowed(self):
        self.assertEqual(normalize_mac(""), "")
        self.assertEqual(normalize_mac(None), "")

    def test_bad_macs_are_rejected(self):
        for raw in ["12345", "78:9A:18:0E:DD:3G", "FF:FF:FF:FF:FF:FF", "00:00:00:00:00:00",
                    "78:9A:18:0E:DD:34:56"]:
            with self.assertRaises(ValidationError, msg=raw):
                normalize_mac(raw)

    def test_subnet_mask(self):
        validate_subnet_mask("255.255.255.0")
        validate_subnet_mask("255.255.254.0")
        validate_subnet_mask("")
        for bad in ["24", "/24", "0.0.0.255", "255.0.255.0", "256.0.0.0", "abc"]:
            with self.assertRaises(ValidationError, msg=bad):
                validate_subnet_mask(bad)


class AssetModelTests(TestCase):
    def test_serial_must_be_unique_only_when_set(self):
        branch = make_branch()
        make_asset(branch, name="A", serial_number="")
        make_asset(branch, name="B", serial_number="")  # دو سریال خالی مجاز است
        make_asset(branch, name="C", serial_number="SN1")
        duplicate = Asset(branch=branch, name="D", asset_type=AssetType.LAPTOP, serial_number="SN1")
        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_asset_tag_must_be_unique_only_when_set(self):
        branch = make_branch()
        make_asset(branch, name="A", asset_tag="T-1")
        duplicate = Asset(branch=branch, name="B", asset_type=AssetType.LAPTOP, asset_tag="T-1")
        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_new_asset_not_allowed_on_inactive_branch(self):
        branch = make_branch(is_active=False)
        asset = Asset(branch=branch, name="X", asset_type=AssetType.DESKTOP)
        with self.assertRaises(ValidationError):
            asset.full_clean()

    def test_existing_asset_stays_editable_after_branch_deactivated(self):
        asset = make_asset()
        asset.branch.is_active = False
        asset.branch.save()
        asset.refresh_from_db()
        asset.notes = "ویرایش"
        asset.full_clean()  # خطا نمی‌دهد

    def test_branch_with_assets_cannot_be_deleted(self):
        asset = make_asset()
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            asset.branch.delete()


class NetworkInterfaceTests(TestCase):
    def setUp(self):
        self.asset = make_asset()

    def nic(self, **kwargs):
        data = {"asset": self.asset, "name": "Ethernet"}
        data.update(kwargs)
        return NetworkInterface(**data)

    def test_first_interface_becomes_primary(self):
        first = self.nic()
        first.save()
        self.assertTrue(first.is_primary)
        second = self.nic(name="Wi-Fi")
        second.save()
        self.assertFalse(second.is_primary)

    def test_setting_new_primary_demotes_old_one(self):
        first = self.nic()
        first.save()
        second = self.nic(name="Wi-Fi", is_primary=True)
        second.full_clean()  # جابه‌جایی رابط اصلی در اعتبارسنجی خطا نمی‌دهد
        second.save()
        first.refresh_from_db()
        self.assertFalse(first.is_primary)
        self.assertTrue(second.is_primary)

    def test_database_blocks_two_primaries(self):
        self.nic(is_primary=True).save()
        other = self.nic(name="Wi-Fi")
        other.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            NetworkInterface.objects.filter(pk=other.pk).update(is_primary=True)

    def test_mac_is_normalized_on_validation_and_save(self):
        nic = self.nic(mac_address="789a.180e.dd34")
        nic.full_clean()
        nic.save()
        nic.refresh_from_db()
        self.assertEqual(nic.mac_address, "78:9A:18:0E:DD:34")

    def test_same_mac_twice_on_one_asset_is_rejected(self):
        self.nic(mac_address="78:9A:18:0E:DD:34").save()
        duplicate = self.nic(name="Wi-Fi", mac_address="78-9a-18-0e-dd-34")
        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_same_mac_on_different_assets_is_allowed(self):
        self.nic(mac_address="78:9A:18:0E:DD:34").save()
        other_asset = make_asset(self.asset.branch, name="Router-01", asset_type=AssetType.ROUTER)
        NetworkInterface(asset=other_asset, name="Gi0/0.10", mac_address="78:9A:18:0E:DD:34").full_clean()

    def test_duplicate_ip_is_allowed_by_design(self):
        self.nic(ip_address="192.168.1.50").save()
        other_asset = make_asset(self.asset.branch, name="PC-02")
        NetworkInterface(asset=other_asset, name="Ethernet", ip_address="192.168.1.50").full_clean()

    def test_gateway_must_be_inside_network(self):
        bad = self.nic(ip_address="192.168.1.50", subnet_mask="255.255.255.0", gateway="192.168.2.1")
        with self.assertRaises(ValidationError) as ctx:
            bad.full_clean()
        self.assertIn("gateway", ctx.exception.message_dict)
        good = self.nic(ip_address="192.168.1.50", subnet_mask="255.255.255.0", gateway="192.168.1.254")
        good.full_clean()

    def test_ipv6_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.nic(ip_address="fe80::1").full_clean()


class VerificationTests(TestCase):
    def setUp(self):
        self.asset = make_asset()

    def test_discrepancy_requires_notes(self):
        v = Verification(asset=self.asset, method=VerificationMethod.NMAP,
                         outcome=VerificationOutcome.DISCREPANCY, notes="  ")
        with self.assertRaises(ValidationError) as ctx:
            v.full_clean()
        self.assertIn("notes", ctx.exception.message_dict)

    def test_future_time_is_rejected(self):
        v = Verification(asset=self.asset, method=VerificationMethod.NMAP,
                         verified_at=timezone.now() + timedelta(days=1))
        with self.assertRaises(ValidationError) as ctx:
            v.full_clean()
        self.assertIn("verified_at", ctx.exception.message_dict)

    def test_deleting_asset_deletes_its_verifications_and_interfaces(self):
        Verification.objects.create(asset=self.asset, method=VerificationMethod.PHYSICAL)
        NetworkInterface.objects.create(asset=self.asset, name="Ethernet")
        self.asset.delete()
        self.assertEqual(Verification.objects.count(), 0)
        self.assertEqual(NetworkInterface.objects.count(), 0)

    def test_history_keeps_trace_after_delete(self):
        self.asset.delete()
        self.assertEqual(list(Asset.history.values_list("history_type", flat=True)), ["-", "+"])


class BranchViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="pass12345")
        cls.plain = User.objects.create_user("plain", password="pass12345")

    def test_anonymous_is_redirected_to_login(self):
        for name in ["inventory:branch_list", "inventory:branch_create", "reports:dashboard"]:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)
            self.assertIn(reverse("login"), response.url)

    def test_user_without_permission_gets_403(self):
        self.client.force_login(self.plain)
        self.assertEqual(self.client.get(reverse("inventory:branch_list")).status_code, 403)
        self.assertEqual(self.client.post(reverse("inventory:branch_create"), {}).status_code, 403)

    def test_login_page_and_login_flow(self):
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)
        response = self.client.post(reverse("login"), {"username": "admin", "password": "pass12345"})
        self.assertRedirects(response, reverse("reports:home"), fetch_redirect_response=False)
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("login"))

    def test_dashboard_renders_counts(self):
        make_asset()
        self.client.force_login(self.admin)
        response = self.client.get(reverse("reports:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["asset_total"], 1)
        self.assertEqual(response.context["branch_active"], 1)

    def test_create_edit_toggle_delete_branch(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("inventory:branch_create"), {
            "name": "شعبه بم", "code": "BAM-01", "city": "بم", "address": "", "notes": "", "is_active": "on"})
        branch = Branch.objects.get(name="شعبه بم")
        self.assertRedirects(response, reverse("inventory:branch_detail", args=[branch.pk]))
        self.assertEqual(branch.code, "BAM-01")  # کد هر چیزی می‌تواند باشد و تغییری نمی‌کند

        self.client.post(reverse("inventory:branch_update", args=[branch.pk]), {
            "name": "شعبه بم", "code": "BAM-01", "city": "بم - مرکز", "is_active": "on"})
        branch.refresh_from_db()
        self.assertEqual(branch.city, "بم - مرکز")

        self.client.post(reverse("inventory:branch_toggle", args=[branch.pk]))
        branch.refresh_from_db()
        self.assertFalse(branch.is_active)

        self.client.post(reverse("inventory:branch_delete", args=[branch.pk]))
        self.assertFalse(Branch.objects.filter(pk=branch.pk).exists())

    def test_toggle_requires_post(self):
        branch = make_branch()
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("inventory:branch_toggle", args=[branch.pk])).status_code, 405)

    def test_duplicate_branch_name_or_code_shows_form_error(self):
        make_branch()
        self.client.force_login(self.admin)
        response = self.client.post(reverse("inventory:branch_create"), {
            "name": "شعبه مرکزی", "code": "krm-01", "city": "کرمان", "is_active": "on"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)

    def test_delete_branch_with_assets_is_blocked_with_message(self):
        asset = make_asset()
        self.client.force_login(self.admin)
        page = self.client.get(reverse("inventory:branch_delete", args=[asset.branch.pk]))
        self.assertEqual(page.context["asset_count"], 1)
        response = self.client.post(reverse("inventory:branch_delete", args=[asset.branch.pk]), follow=True)
        self.assertTrue(Branch.objects.filter(pk=asset.branch.pk).exists())
        self.assertContains(response, "دارایی ثبت‌شده دارد")

    def test_list_search_and_status_filter(self):
        make_branch()
        make_branch(name="شعبه بم", code="bam-01", city="بم", is_active=False)
        self.client.force_login(self.admin)
        url = reverse("inventory:branch_list")
        self.assertEqual(len(self.client.get(url).context["branches"]), 2)
        self.assertEqual(len(self.client.get(url, {"q": "بم"}).context["branches"]), 1)
        self.assertEqual(len(self.client.get(url, {"status": "active"}).context["branches"]), 1)
        self.assertEqual(len(self.client.get(url, {"status": "inactive"}).context["branches"]), 1)

    def test_branch_detail_lists_assets_with_primary_ip(self):
        asset = make_asset()
        NetworkInterface.objects.create(asset=asset, name="Ethernet", ip_address="192.168.1.63",
                                        mac_address="24:6A:0E:18:8E:17")
        self.client.force_login(self.admin)
        response = self.client.get(reverse("inventory:branch_detail", args=[asset.branch.pk]))
        self.assertContains(response, "192.168.1.63")
        self.assertContains(response, "24:6A:0E:18:8E:17")


class AdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="pass12345")

    def setUp(self):
        self.client.force_login(self.admin)

    def test_all_admin_pages_load(self):
        asset = make_asset()
        nic = NetworkInterface.objects.create(asset=asset, name="Ethernet")
        ver = Verification.objects.create(asset=asset, method=VerificationMethod.PHYSICAL)
        for name, obj in [("branch", asset.branch), ("asset", asset), ("networkinterface", nic), ("verification", ver)]:
            self.assertEqual(self.client.get(reverse(f"admin:inventory_{name}_changelist")).status_code, 200, name)
            self.assertEqual(self.client.get(reverse(f"admin:inventory_{name}_add")).status_code, 200, name)
            self.assertEqual(self.client.get(reverse(f"admin:inventory_{name}_change", args=[obj.pk])).status_code, 200, name)
            self.assertEqual(self.client.get(reverse(f"admin:inventory_{name}_history", args=[obj.pk])).status_code, 200, name)

    def test_admin_search_by_ip(self):
        asset = make_asset()
        NetworkInterface.objects.create(asset=asset, name="Ethernet", ip_address="192.168.1.77")
        response = self.client.get(reverse("admin:inventory_asset_changelist"), {"q": "192.168.1.77"})
        self.assertContains(response, "PC-01")

    def _asset_post(self, interfaces):
        branch = make_branch()
        data = {"branch": branch.pk, "name": "PC-Test", "asset_type": "desktop", "status": "active",
                "manufacturer": "", "model": "", "serial_number": "", "asset_tag": "", "hostname": "",
                "os": "", "location": "", "assigned_to": "", "notes": "",
                "interfaces-TOTAL_FORMS": len(interfaces), "interfaces-INITIAL_FORMS": 0,
                "interfaces-MIN_NUM_FORMS": 0, "interfaces-MAX_NUM_FORMS": 1000}
        for i, nic in enumerate(interfaces):
            base = {"name": "Ethernet", "ip_assignment": "unknown", "source": "manual"}
            base.update(nic)
            for key, value in base.items():
                data[f"interfaces-{i}-{key}"] = value
        return self.client.post(reverse("admin:inventory_asset_add"), data)

    def test_admin_creates_asset_with_interfaces(self):
        response = self._asset_post([
            {"name": "Ethernet", "mac_address": "24-6a-0e-18-8e-17", "ip_address": "192.168.1.63",
             "subnet_mask": "255.255.255.0", "gateway": "192.168.1.254"},
            {"name": "Wi-Fi"},
        ])
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["adminform"].form.errors)
        asset = Asset.objects.get(name="PC-Test")
        self.assertEqual(asset.interfaces.count(), 2)
        self.assertEqual(asset.primary_interface.mac_address, "24:6A:0E:18:8E:17")

    def test_admin_rejects_two_primary_interfaces(self):
        response = self._asset_post([
            {"name": "Ethernet", "is_primary": "on"},
            {"name": "Wi-Fi", "is_primary": "on"},
        ])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "فقط یک رابط شبکه می‌تواند")
        self.assertFalse(Asset.objects.filter(name="PC-Test").exists())

    def test_admin_verification_records_current_user(self):
        asset = make_asset()
        self.client.post(reverse("admin:inventory_verification_add"), {
            "asset": asset.pk, "verified_at_0": (timezone.localdate() - timedelta(days=1)).isoformat(),
            "verified_at_1": "10:00:00", "method": "nmap", "outcome": "confirmed",
            "notes": "", "evidence_reference": "07_ports_common.nmap"})
        verification = Verification.objects.get()
        self.assertEqual(verification.verified_by, self.admin)
