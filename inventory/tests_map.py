import io
import json
import os
import tempfile
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import AssetForm
from .models import (Asset, AssetStatus, AssetType, Branch, Floor, NetworkInterface, Room,
                     Verification, VerificationMethod, VerificationOutcome)

User = get_user_model()
PASSWORD = "Str0ng-Pass-9142"


def world():
    branch = Branch.objects.create(name="مرکزی", city="کرمان")
    ground = Floor.objects.create(branch=branch, name="همکف", level=0)
    upper = Floor.objects.create(branch=branch, name="طبقه اول", level=1)
    server_room = Room.objects.create(floor=ground, name="اتاق سرور")
    return branch, ground, upper, server_room


def asset(branch, name="PC", **kw):
    data = {"branch": branch, "name": name, "asset_type": AssetType.DESKTOP}
    data.update(kw)
    return Asset.objects.create(**data)


def verify(a, outcome=VerificationOutcome.CONFIRMED, days_ago=1):
    return Verification.objects.create(asset=a, method=VerificationMethod.NMAP, outcome=outcome,
                                       notes="x", verified_at=timezone.now() - timedelta(days=days_ago))


class FloorRoomModelTests(TestCase):
    def setUp(self):
        self.branch, self.ground, self.upper, self.room = world()

    def test_names_are_unique_per_branch_and_floor(self):
        other = Branch.objects.create(name="بم", city="بم")
        Floor.objects.create(branch=other, name="همکف")  # شعبه دیگر: مجاز
        with self.assertRaises(Exception):
            Floor.objects.create(branch=self.branch, name="همکف")

    def test_room_sets_floor_and_wrong_combinations_are_rejected(self):
        a = Asset(branch=self.branch, name="X", asset_type=AssetType.DESKTOP, room=self.room)
        a.full_clean()
        self.assertEqual(a.floor, self.ground)
        mismatch = Asset(branch=self.branch, name="Y", asset_type=AssetType.DESKTOP, room=self.room, floor=self.upper)
        with self.assertRaises(ValidationError) as ctx:
            mismatch.full_clean()
        self.assertIn("room", ctx.exception.message_dict)

    def test_floor_of_another_branch_is_rejected(self):
        other = Branch.objects.create(name="بم", city="بم")
        foreign = Floor.objects.create(branch=other, name="همکف")
        a = Asset(branch=self.branch, name="X", asset_type=AssetType.DESKTOP, floor=foreign)
        with self.assertRaises(ValidationError) as ctx:
            a.full_clean()
        self.assertIn("floor", ctx.exception.message_dict)

    def test_deleting_floor_or_room_keeps_assets(self):
        a = asset(self.branch, floor=self.ground, room=self.room)
        self.room.delete()
        a.refresh_from_db()
        self.assertIsNone(a.room)
        self.assertEqual(a.floor, self.ground)
        self.ground.delete()
        a.refresh_from_db()
        self.assertIsNone(a.floor)
        self.assertTrue(Asset.objects.filter(pk=a.pk).exists())

    def test_asset_form_floor_room_options_carry_filter_data(self):
        html = str(AssetForm()["room"])
        self.assertIn(f'data-branch="{self.branch.pk}"', html)
        self.assertIn(f'data-floor="{self.ground.pk}"', html)

    def test_asset_form_accepts_room_only_and_rejects_foreign_floor(self):
        data = {"branch": self.branch.pk, "name": "PC", "asset_type": "desktop", "status": "active",
                "room": self.room.pk, "floor": "", "manufacturer": "", "model": "", "serial_number": "",
                "asset_tag": "", "hostname": "", "os": "", "location": "", "assigned_to": "", "notes": "",
                "last_cleaned_at": "", "os_installed_at": ""}
        form = AssetForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().floor, self.ground)
        data["floor"] = self.upper.pk
        self.assertFalse(AssetForm(data).is_valid())


class StructureViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password=PASSWORD)
        cls.employee = User.objects.create_user("ali", password=PASSWORD)

    def setUp(self):
        self.branch, self.ground, self.upper, self.room = world()

    def test_permissions(self):
        urls = [reverse("inventory:branch_structure", args=[self.branch.pk]),
                reverse("inventory:floor_create", args=[self.branch.pk]),
                reverse("inventory:floor_update", args=[self.ground.pk]),
                reverse("inventory:floor_delete", args=[self.ground.pk]),
                reverse("inventory:room_create", args=[self.ground.pk]),
                reverse("inventory:room_update", args=[self.room.pk]),
                reverse("inventory:room_delete", args=[self.room.pk])]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302, url)
        self.client.force_login(self.employee)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)
            self.assertEqual(self.client.post(url, {"name": "x"}).status_code, 403, url)
        self.client.force_login(self.admin)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_create_edit_delete_floor_and_room(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("inventory:floor_create", args=[self.branch.pk]), {"name": "زیرزمین", "level": -1})
        self.assertRedirects(r, reverse("inventory:branch_structure", args=[self.branch.pk]))
        basement = Floor.objects.get(name="زیرزمین")
        self.assertEqual(basement.level, -1)
        dup = self.client.post(reverse("inventory:floor_create", args=[self.branch.pk]), {"name": "همکف", "level": 0})
        self.assertEqual(dup.status_code, 200)
        self.assertIn("name", dup.context["form"].errors)
        self.client.post(reverse("inventory:floor_update", args=[basement.pk]), {"name": "انبار", "level": -2})
        basement.refresh_from_db()
        self.assertEqual((basement.name, basement.level), ("انبار", -2))
        self.client.post(reverse("inventory:room_create", args=[basement.pk]), {"name": "قفسه ۱"})
        room = Room.objects.get(name="قفسه ۱")
        self.assertEqual(room.floor, basement)
        self.assertEqual(self.client.post(reverse("inventory:room_create", args=[basement.pk]), {"name": "قفسه ۱"}).status_code, 200)
        a = asset(self.branch, floor=basement, room=room)
        self.client.post(reverse("inventory:room_delete", args=[room.pk]))
        self.client.post(reverse("inventory:floor_delete", args=[basement.pk]))
        self.assertFalse(Floor.objects.filter(pk=basement.pk).exists())
        self.assertTrue(Asset.objects.filter(pk=a.pk).exists())

    def test_delete_page_explains_what_stays(self):
        a = asset(self.branch, floor=self.ground, room=self.room)
        self.client.force_login(self.admin)
        page = self.client.get(reverse("inventory:floor_delete", args=[self.ground.pk]))
        self.assertContains(page, "نمی‌شوند")
        self.assertEqual(page.context["devices"], 1)
        self.assertEqual(page.context["rooms"], 1)

    def test_structure_page_lists_floors_and_rooms(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("inventory:branch_structure", args=[self.branch.pk]))
        for text in ("همکف", "طبقه اول", "اتاق سرور"):
            self.assertContains(page, text)


class MapApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password=PASSWORD)
        cls.employee = User.objects.create_user("ali", password=PASSWORD)

    def setUp(self):
        self.branch, self.ground, self.upper, self.room = world()
        self.ok = asset(self.branch, "OK", floor=self.ground, room=self.room, serial_number="SECRET-SN", notes="یادداشت محرمانه")
        NetworkInterface.objects.create(asset=self.ok, name="e0", ip_address="192.168.1.9",
                                        mac_address="24:6A:0E:18:8E:17", gateway="192.168.1.254", subnet_mask="255.255.255.0")
        verify(self.ok)
        self.review = asset(self.branch, "REV", floor=self.ground)            # بدون بررسی ← نیازمند بررسی؛ در طبقه، بدون اتاق
        self.problem = asset(self.branch, "PROB", floor=self.upper); verify(self.problem, VerificationOutcome.DISCREPANCY)
        self.inactive = asset(self.branch, "OFF", status=AssetStatus.RETIRED)  # بدون طبقه
        self.client.force_login(self.admin)

    def test_permissions(self):
        urls = [reverse("inventory:map"), reverse("inventory:map_overview"),
                reverse("inventory:map_branch", args=[self.branch.pk]), reverse("inventory:map_search") + "?q=PC"]
        self.client.logout()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302, url)
        self.client.force_login(self.employee)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_overview(self):
        Branch.objects.create(name="خالی", city="بم")
        data = self.client.get(reverse("inventory:map_overview")).json()
        by_name = {b["name"]: b for b in data["branches"]}
        main = by_name["مرکزی"]
        self.assertEqual((main["devices"], main["review"], main["problem"]), (4, 1, 1))
        self.assertEqual(main["defined_floors"], 2)
        self.assertEqual(main["floors"], 3)  # دو طبقه واقعی + طبقه فرضی «بدون طبقه»
        self.assertEqual((by_name["خالی"]["devices"], by_name["خالی"]["floors"]), (0, 1))
        self.assertEqual(data["totals"]["devices"], 4)

    def test_branch_structure_and_states(self):
        data = self.client.get(reverse("inventory:map_branch", args=[self.branch.pk])).json()
        floors = {f["name"]: f for f in data["floors"]}
        self.assertEqual([f["name"] for f in data["floors"]], ["بدون طبقه", "همکف", "طبقه اول"])  # از پایین به بالا
        self.assertTrue(floors["بدون طبقه"]["virtual"])
        self.assertEqual([d["name"] for d in floors["بدون طبقه"]["loose"]], ["OFF"])
        ground = floors["همکف"]
        self.assertEqual([d["name"] for d in ground["rooms"][0]["devices"]], ["OK"])
        self.assertEqual([d["name"] for d in ground["loose"]], ["REV"])
        states = {d["name"]: d["state"] for f in data["floors"] for d in f["loose"] + [x for r in f["rooms"] for x in r["devices"]]}
        self.assertEqual(states, {"OK": "ok", "REV": "review", "PROB": "problem", "OFF": "inactive"})
        self.assertEqual(data["counts"], {"devices": 4, "review": 1, "problem": 1})

    def test_api_never_leaks_sensitive_fields(self):
        raw = self.client.get(reverse("inventory:map_branch", args=[self.branch.pk])).content.decode()
        for secret in ("24:6A:0E:18:8E:17", "192.168.1.254", "SECRET-SN", "یادداشت محرمانه", "255.255.255.0"):
            self.assertNotIn(secret, raw)
        self.assertIn("192.168.1.9", raw)  # IP برای پنل اطلاعات لازم است
        self.assertEqual(set(json.loads(raw)["floors"][1]["rooms"][0]["devices"][0]),
                         {"id", "name", "type", "type_label", "state", "status_label", "ip", "hostname", "last_verified", "url"})

    def test_branch_without_devices_returns_empty_structure(self):
        empty = Branch.objects.create(name="خالی", city="بم")
        data = self.client.get(reverse("inventory:map_branch", args=[empty.pk])).json()
        self.assertEqual(data["floors"], [])
        self.assertEqual(self.client.get(reverse("inventory:map_branch", args=[99999])).status_code, 404)

    def test_search(self):
        results = self.client.get(reverse("inventory:map_search"), {"q": "PROB"}).json()["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual((results[0]["floor"], results[0]["floor_id"]), ("طبقه اول", self.upper.pk))
        by_ip = self.client.get(reverse("inventory:map_search"), {"q": "192.168.1.9"}).json()["results"]
        self.assertEqual([r["name"] for r in by_ip], ["OK"])
        self.assertEqual(self.client.get(reverse("inventory:map_search"), {"q": "o"}).json()["results"], [])
        room_hit = self.client.get(reverse("inventory:map_search"), {"q": "OK"}).json()["results"][0]
        self.assertEqual((room_hit["room"], room_hit["floor_id"]), ("اتاق سرور", self.ground.pk))

    def test_map_page_and_static_files(self):
        page = self.client.get(reverse("inventory:map"))
        self.assertContains(page, 'type="importmap"')
        self.assertContains(page, "vendor/three/three.module.js")
        self.assertContains(page, "js/map/main.js")
        base = Path(settings.BASE_DIR) / "static"
        for name in ("vendor/three/three.module.js", "vendor/three/three.core.js",
                     "vendor/three/addons/controls/OrbitControls.js", "vendor/three/addons/renderers/CSS2DRenderer.js",
                     "js/map/main.js", "js/map/engine.js", "js/map/models.js", "js/map/layout.js", "js/map/palette.js"):
            self.assertTrue((base / name).is_file(), name)


class ThemeAndExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password=PASSWORD)

    def test_theme_script_and_toggle_on_every_layout(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("reports:dashboard"))
        self.assertContains(page, "localStorage.getItem(\"theme\")")
        self.assertContains(page, "data-theme-toggle")
        self.client.logout()
        login = self.client.get(reverse("login"))
        self.assertContains(login, "data-theme-toggle")
        self.assertContains(login, 'data-theme="light"')

    def test_csv_has_floor_and_room(self):
        branch, ground, _, room = world()
        asset(branch, "PC", floor=ground, room=room)
        self.client.force_login(self.admin)
        text = self.client.get(reverse("reports:export_assets")).content.decode("utf-8").lstrip("\ufeff")
        header, row = text.splitlines()[:2]
        self.assertIn("طبقه", header)
        self.assertIn("همکف", row)
        self.assertIn("اتاق سرور", row)

    def test_import_creates_floors_and_rooms(self):
        branch = Branch.objects.create(name="مرکزی", city="کرمان")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.csv")
            Path(path).write_text("name,floor,room\nPC-1,همکف,اتاق سرور\nPC-2,همکف,\nPC-3,,\n", encoding="utf-8-sig")
            call_command("import_assets", path, "--branch", "مرکزی", "--commit", stdout=io.StringIO(), stderr=io.StringIO())
        pc1, pc2, pc3 = (Asset.objects.get(name=n) for n in ("PC-1", "PC-2", "PC-3"))
        self.assertEqual((pc1.floor.name, pc1.room.name), ("همکف", "اتاق سرور"))
        self.assertEqual((pc2.floor.name, pc2.room), ("همکف", None))
        self.assertEqual((pc3.floor, pc3.room), (None, None))
        self.assertEqual(Floor.objects.count(), 1)
