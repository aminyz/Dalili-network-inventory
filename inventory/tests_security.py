import re

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import AssetForm, NetworkInterfaceForm
from .models import (Asset, AssetType, Branch, NetworkInterface, SecurityEvent, UserProfile,
                     Verification)
from .search import search_assets

User = get_user_model()
Kind = SecurityEvent.Kind
PASSWORD = "Str0ng-Pass-9142"


def make_world():
    branch = Branch.objects.create(name="مرکزی", city="کرمان")
    mine = Asset.objects.create(branch=branch, name="PC-Mine", asset_type=AssetType.DESKTOP,
                                hostname="mine-pc", notes="یادداشت داخلی", serial_number="SN-MINE")
    NetworkInterface.objects.create(asset=mine, name="Ethernet", ip_address="192.168.1.50",
                                    mac_address="24:6A:0E:18:8E:17", gateway="192.168.1.254",
                                    subnet_mask="255.255.255.0")
    other = Asset.objects.create(branch=branch, name="PC-Other", asset_type=AssetType.DESKTOP)
    return branch, mine, other


class AccessControlTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password=PASSWORD)
        cls.branch, cls.mine, cls.other = make_world()
        cls.employee = User.objects.create_user("ali", password=PASSWORD, first_name="علی", last_name="احمدی")
        cls.mine.authorized_users.add(cls.employee)
        cls.stranger = User.objects.create_user("stranger", password=PASSWORD)  # حساب دارد اما دستگاهی ندارد

    def setUp(self):
        cache.clear()

    def test_anonymous_gets_nothing_but_login(self):
        urls = [reverse("reports:home"), reverse("reports:dashboard"), reverse("inventory:asset_list"),
                reverse("inventory:asset_detail", args=[self.mine.pk]), reverse("inventory:my_devices"),
                reverse("inventory:my_device", args=[self.mine.pk]), reverse("inventory:user_list"),
                reverse("inventory:labels"), reverse("inventory:security_log"),
                reverse("reports:export_assets"), reverse("inventory:qr_entry", args=[self.mine.qr_token])]
        for url in urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn(reverse("login"), response["Location"], url)
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)

    def test_employee_sees_only_my_pages(self):
        self.client.force_login(self.employee)
        self.assertRedirects(self.client.get(reverse("reports:home")), reverse("inventory:my_devices"),
                             fetch_redirect_response=False)
        forbidden = [reverse("reports:dashboard"), reverse("reports:reports"), reverse("inventory:asset_list"),
                     reverse("inventory:asset_detail", args=[self.mine.pk]),
                     reverse("inventory:asset_update", args=[self.mine.pk]),
                     reverse("inventory:asset_create"), reverse("inventory:branch_list"),
                     reverse("inventory:verification_list"), reverse("inventory:user_list"),
                     reverse("inventory:user_create"), reverse("inventory:labels"),
                     reverse("inventory:security_log"), reverse("reports:export_assets"),
                     reverse("reports:export_interfaces"), "/admin/"]
        for url in forbidden:
            status = self.client.get(url).status_code
            self.assertIn(status, (403, 302), url)
            if status == 302:  # فقط ادمین Django: به صفحه ورود ادمین می‌رود، نه داخل آن
                self.assertIn("/admin/login/", self.client.get(url)["Location"])
        self.assertEqual(self.client.post(reverse("inventory:qr_regenerate", args=[self.mine.pk])).status_code, 404)

    def test_employee_sees_own_device_with_reduced_fields_only(self):
        self.client.force_login(self.employee)
        page = self.client.get(reverse("inventory:my_devices"))
        self.assertContains(page, "PC-Mine")
        self.assertNotContains(page, "PC-Other")
        detail = self.client.get(reverse("inventory:my_device", args=[self.mine.pk]))
        self.assertContains(detail, "192.168.1.50")
        for hidden in ["24:6A:0E:18:8E:17", "192.168.1.254", "یادداشت داخلی", "SN-MINE"]:
            self.assertNotContains(detail, hidden)

    def test_employee_cannot_open_other_device(self):
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(reverse("inventory:my_device", args=[self.other.pk])).status_code, 404)

    def test_account_without_assignment_sees_nothing_even_for_own_hostname(self):
        self.client.force_login(self.stranger)
        page = self.client.get(reverse("inventory:my_devices"))
        self.assertContains(page, "هنوز دستگاهی به حساب شما اختصاص داده نشده")
        self.assertEqual(self.client.get(reverse("inventory:my_device", args=[self.mine.pk])).status_code, 404)

    def test_inactive_user_cannot_login(self):
        self.employee.is_active = False
        self.employee.save()
        response = self.client.post(reverse("login"), {"username": "ali", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_search_cannot_be_used_by_employee(self):
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(reverse("inventory:asset_list"), {"q": "PC"}).status_code, 403)


class QRTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password=PASSWORD)
        cls.branch, cls.mine, cls.other = make_world()
        cls.employee = User.objects.create_user("ali", password=PASSWORD)
        cls.mine.authorized_users.add(cls.employee)
        cls.stranger = User.objects.create_user("stranger", password=PASSWORD)

    def entry(self, asset_or_token):
        token = getattr(asset_or_token, "qr_token", asset_or_token)
        return reverse("inventory:qr_entry", args=[token])

    def test_every_asset_gets_a_unique_unguessable_token(self):
        tokens = {self.mine.qr_token, self.other.qr_token}
        self.assertEqual(len(tokens), 2)
        for token in tokens:
            self.assertGreaterEqual(len(token), 16)
            self.assertRegex(token, r"^[A-Za-z0-9_-]+$")
        self.assertNotEqual(str(self.mine.pk), self.mine.qr_token)

    def test_old_assets_without_token_get_one_on_demand(self):
        Asset.objects.filter(pk=self.mine.pk).update(qr_token=None)
        asset = Asset.objects.get(pk=self.mine.pk)
        token = asset.ensure_qr_token()
        self.assertTrue(token)
        self.assertEqual(Asset.objects.get(pk=self.mine.pk).qr_token, token)

    def test_scan_without_login_goes_to_login_and_returns_after(self):
        url = self.entry(self.mine)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], f"{reverse('login')}?next={url}")
        # ورود موفق ← بازگشت به صفحه QR ← دستگاه خودش
        response = self.client.post(response["Location"], {"username": "ali", "password": PASSWORD})
        # کاربر باید رمز را عوض کند؟ (فقط وقتی مدیر ساخته باشد)؛ اینجا نه
        self.assertRedirects(response, url, fetch_redirect_response=False)

    def test_authorized_employee_lands_on_reduced_page(self):
        self.client.force_login(self.employee)
        self.assertRedirects(self.client.get(self.entry(self.mine)),
                             reverse("inventory:my_device", args=[self.mine.pk]), fetch_redirect_response=False)

    def test_manager_lands_on_full_page(self):
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.get(self.entry(self.mine)),
                             reverse("inventory:asset_detail", args=[self.mine.pk]), fetch_redirect_response=False)

    def test_denied_and_invalid_look_identical(self):
        self.client.force_login(self.stranger)
        denied = self.client.get(self.entry(self.mine))
        invalid = self.client.get(self.entry("x" * 16))
        self.assertEqual((denied.status_code, invalid.status_code), (404, 404))
        strip_csrf = lambda html: re.sub(rb'name="csrfmiddlewaretoken" value="[^"]+"', b"", html)
        self.assertEqual(strip_csrf(denied.content), strip_csrf(invalid.content))
        self.assertNotContains(denied, "PC-Mine", status_code=404)

    def test_scans_are_logged(self):
        self.client.force_login(self.employee)
        self.client.get(self.entry(self.mine))
        self.client.get(self.entry(self.other))
        self.client.get(self.entry("nonexistent-token"))
        kinds = list(SecurityEvent.objects.filter(actor=self.employee).values_list("kind", "asset__name"))
        self.assertIn((Kind.QR_GRANTED, "PC-Mine"), kinds)
        self.assertIn((Kind.QR_DENIED, "PC-Other"), kinds)
        self.assertIn((Kind.QR_DENIED, None), kinds)

    def test_regenerate_invalidates_old_sticker(self):
        old = self.mine.qr_token
        self.client.force_login(self.admin)
        response = self.client.post(reverse("inventory:qr_regenerate", args=[self.mine.pk]))
        self.assertEqual(response.status_code, 302)
        self.mine.refresh_from_db()
        self.assertNotEqual(self.mine.qr_token, old)
        self.assertEqual(self.client.get(self.entry(old)).status_code, 404)
        self.assertEqual(self.client.get(self.entry(self.mine)).status_code, 302)
        self.assertTrue(SecurityEvent.objects.filter(kind=Kind.QR_REGENERATED, asset=self.mine).exists())
        self.assertEqual(self.client.get(reverse("inventory:qr_regenerate", args=[self.mine.pk])).status_code, 405)

    @override_settings(SITE_BASE_URL="http://inventory.company.local")
    def test_labels_page_embeds_url_with_base_and_token(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("inventory:labels"), {"branch": self.branch.pk, "size": "s"})
        self.assertEqual(len(response.context["labels"]), 2)
        self.assertEqual(response.context["labels"][0]["url"],
                         f"http://inventory.company.local/q/{self.mine.qr_token}/"
                         if response.context["labels"][0]["asset"] == self.mine else
                         f"http://inventory.company.local/q/{self.other.qr_token}/")
        self.assertContains(response, "<svg")
        self.assertFalse(response.context["base_is_local"])

    def test_labels_warn_when_base_url_is_local(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("inventory:labels"), {"all": "1"})
        self.assertTrue(response.context["base_is_local"])
        self.assertContains(response, "قبل از چاپ")

    def test_labels_for_single_asset_and_empty_state(self):
        self.client.force_login(self.admin)
        self.assertEqual(len(self.client.get(reverse("inventory:labels"), {"asset": self.mine.pk}).context["labels"]), 1)
        self.assertEqual(self.client.get(reverse("inventory:labels")).context["labels"], [])

    def test_asset_detail_shows_qr_only_to_manager(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("inventory:asset_detail", args=[self.mine.pk]))
        self.assertContains(page, "QR و دسترسی")
        self.assertContains(page, self.mine.qr_token)


class UserManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password=PASSWORD)
        cls.branch, cls.mine, cls.other = make_world()
        cls.employee = User.objects.create_user("ali", password=PASSWORD)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.admin)

    def create_payload(self, **extra):
        data = {"username": "sara", "first_name": "سارا", "last_name": "رضایی", "password": "",
                "is_active": "on", "devices": [self.mine.pk]}
        data.update(extra)
        return data

    def test_only_managers_can_manage_users(self):
        self.client.force_login(self.employee)
        for name, args in [("user_list", []), ("user_create", []), ("user_update", [self.employee.pk]),
                           ("user_password", [self.employee.pk]), ("user_delete", [self.employee.pk])]:
            self.assertEqual(self.client.get(reverse(f"inventory:{name}", args=args)).status_code, 403, name)
        for name in ("user_toggle", "user_delete", "user_update", "user_password"):
            self.assertEqual(self.client.post(reverse(f"inventory:{name}", args=[self.employee.pk])).status_code, 403, name)
        self.assertEqual(self.client.post(reverse("inventory:user_create"), self.create_payload()).status_code, 403)
        self.assertFalse(User.objects.filter(username="sara").exists())

    def test_create_user_with_generated_password_shown_once(self):
        response = self.client.post(reverse("inventory:user_create"), self.create_payload())
        self.assertEqual(response.status_code, 200)  # صفحه رمز موقت، نه ریدایرکت
        self.assertIn("no-store", response["Cache-Control"])
        password = response.context["password"]
        self.assertGreaterEqual(len(password), 12)
        user = User.objects.get(username="sara")
        self.assertTrue(user.check_password(password))
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(list(user.authorized_assets.all()), [self.mine])
        self.assertTrue(user.profile.must_change_password)
        # رمز در هیچ رویداد یا پیامی ذخیره نمی‌شود
        self.assertFalse(SecurityEvent.objects.filter(detail__contains=password).exists())
        listing = self.client.get(reverse("inventory:user_list"))
        self.assertNotContains(listing, password)

    def test_create_user_with_chosen_password_is_validated(self):
        weak = self.client.post(reverse("inventory:user_create"), self.create_payload(password="12345678"))
        self.assertEqual(weak.status_code, 200)
        self.assertIn("password", weak.context["form"].errors)
        self.assertFalse(User.objects.filter(username="sara").exists())
        ok = self.client.post(reverse("inventory:user_create"), self.create_payload(password=PASSWORD))
        self.assertEqual(ok.context["password"], PASSWORD)

    def test_username_rules(self):
        for bad in ["ab", "Ali Reza", "علی", "a" * 31, "ali"]:  # آخری تکراری
            response = self.client.post(reverse("inventory:user_create"), self.create_payload(username=bad))
            self.assertEqual(response.status_code, 200, bad)
            self.assertIn("username", response.context["form"].errors, bad)

    def test_new_user_must_change_password_then_reaches_my_devices(self):
        response = self.client.post(reverse("inventory:user_create"), self.create_payload())
        temp = response.context["password"]
        self.client.logout()
        login = self.client.post(reverse("login"), {"username": "sara", "password": temp})
        self.assertRedirects(login, reverse("reports:home"), fetch_redirect_response=False)
        # هر صفحه‌ای به تغییر رمز هدایت می‌شود
        for url in [reverse("inventory:my_devices"), reverse("reports:home"),
                    reverse("inventory:qr_entry", args=[self.mine.qr_token])]:
            self.assertRedirects(self.client.get(url), reverse("password_change"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("password_change")).status_code, 200)
        # رمز ضعیف رد می‌شود
        weak = self.client.post(reverse("password_change"), {"old_password": temp, "new_password1": "12345678", "new_password2": "12345678"})
        self.assertEqual(weak.status_code, 200)
        done = self.client.post(reverse("password_change"), {"old_password": temp, "new_password1": "Another-Strong-77x", "new_password2": "Another-Strong-77x"})
        self.assertRedirects(done, reverse("reports:home"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("inventory:my_devices")).status_code, 200)
        self.assertFalse(UserProfile.objects.get(user__username="sara").must_change_password)
        self.assertTrue(SecurityEvent.objects.filter(kind=Kind.PASSWORD_CHANGED).exists())

    def test_logout_is_allowed_while_password_change_is_forced(self):
        self.client.post(reverse("inventory:user_create"), self.create_payload())
        user = User.objects.get(username="sara")
        self.client.force_login(user)
        self.assertEqual(self.client.post(reverse("logout")).status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_reset_password_forces_change_again(self):
        UserProfile.objects.create(user=self.employee, must_change_password=False)
        response = self.client.post(reverse("inventory:user_password", args=[self.employee.pk]), {"password": ""})
        new = response.context["password"]
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password(new))
        self.assertTrue(self.employee.profile.must_change_password)
        self.assertTrue(SecurityEvent.objects.filter(kind=Kind.PASSWORD_RESET, subject=self.employee).exists())

    def test_update_assigns_and_removes_devices_and_toggle_and_delete(self):
        url = reverse("inventory:user_update", args=[self.employee.pk])
        self.client.post(url, {"first_name": "علی", "last_name": "احمدی", "is_active": "on",
                               "devices": [self.mine.pk, self.other.pk]})
        self.assertEqual(self.employee.authorized_assets.count(), 2)
        self.client.post(url, {"first_name": "علی", "last_name": "احمدی", "is_active": "on", "devices": [self.other.pk]})
        self.assertEqual(list(self.employee.authorized_assets.all()), [self.other])
        self.client.post(reverse("inventory:user_toggle", args=[self.employee.pk]))
        self.employee.refresh_from_db()
        self.assertFalse(self.employee.is_active)
        self.assertTrue(SecurityEvent.objects.filter(kind=Kind.USER_DISABLED, subject=self.employee).exists())
        self.client.post(reverse("inventory:user_delete", args=[self.employee.pk]))
        self.assertFalse(User.objects.filter(pk=self.employee.pk).exists())
        self.assertTrue(Asset.objects.filter(pk=self.other.pk).exists())  # دستگاه‌ها دست نمی‌خورند

    def test_admins_are_not_manageable_from_the_ui(self):
        for name in ("user_update", "user_password", "user_delete"):
            self.assertEqual(self.client.get(reverse(f"inventory:{name}", args=[self.admin.pk])).status_code, 404, name)
        self.assertEqual(self.client.post(reverse("inventory:user_toggle", args=[self.admin.pk])).status_code, 404)
        listed = self.client.get(reverse("inventory:user_list")).context["users"]
        self.assertNotIn(self.admin, list(listed))

    def test_ui_cannot_create_privileged_users(self):
        self.client.post(reverse("inventory:user_create"), self.create_payload(is_staff="on", is_superuser="on"))
        user = User.objects.get(username="sara")
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_pages_render(self):
        for name, args in [("user_list", []), ("user_create", []), ("user_update", [self.employee.pk]),
                           ("user_password", [self.employee.pk]), ("user_delete", [self.employee.pk]),
                           ("security_log", [])]:
            self.assertEqual(self.client.get(reverse(f"inventory:{name}", args=args)).status_code, 200, name)


@override_settings(LOGIN_MAX_FAILURES=3, LOGIN_LOCK_SECONDS=600)
class LoginLockoutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("ali", password=PASSWORD)

    def setUp(self):
        cache.clear()

    def attempt(self, password):
        return self.client.post(reverse("login"), {"username": "ali", "password": password})

    def test_locks_after_repeated_failures_even_for_correct_password(self):
        for _ in range(3):
            response = self.attempt("wrong")
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].non_field_errors())
            self.assertNotIn("قفل", " ".join(response.context["form"].non_field_errors()))
        locked = self.attempt(PASSWORD)
        self.assertContains(locked, "قفل شده است")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(SecurityEvent.objects.filter(kind=Kind.LOGIN_LOCKED, subject=self.user).exists())

    def test_success_resets_counter(self):
        self.attempt("wrong"); self.attempt("wrong")
        self.assertEqual(self.attempt(PASSWORD).status_code, 302)
        self.client.logout()
        self.attempt("wrong"); self.attempt("wrong")
        self.assertEqual(self.attempt(PASSWORD).status_code, 302)

    def test_failed_attempts_logged_without_storing_unknown_usernames(self):
        self.client.post(reverse("login"), {"username": "MyS3cretPassw0rd-typed-in-username", "password": "x"})
        self.attempt("wrong")
        events = SecurityEvent.objects.filter(kind=Kind.LOGIN_FAILED)
        self.assertEqual(events.count(), 2)
        self.assertFalse(any("MyS3cret" in (e.detail or "") for e in events))
        self.assertTrue(events.filter(subject=self.user).exists())

    def test_successful_login_is_logged(self):
        self.attempt(PASSWORD)
        self.assertTrue(SecurityEvent.objects.filter(kind=Kind.LOGIN_OK, subject=self.user).exists())

    def test_lock_is_per_user_and_ip(self):
        other = User.objects.create_user("sara", password=PASSWORD)
        for _ in range(3):
            self.attempt("wrong")
        self.assertEqual(self.client.post(reverse("login"), {"username": "sara", "password": PASSWORD}).status_code, 302)


class PersianInputTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="مرکزی", city="کرمان")

    def asset_data(self, **extra):
        data = {"branch": self.branch.pk, "name": "PC", "asset_type": "desktop", "status": "active",
                "manufacturer": "", "model": "", "serial_number": "", "asset_tag": "", "hostname": "",
                "os": "", "location": "", "assigned_to": "", "notes": "",
                "last_cleaned_at": "", "os_installed_at": ""}
        data.update(extra)
        return data

    def test_arabic_letters_are_normalized_on_save(self):
        form = AssetForm(self.asset_data(name="پرينتر كاربر", location="اتاق سرور", assigned_to="علي"))
        self.assertTrue(form.is_valid(), form.errors)
        asset = form.save()
        self.assertEqual((asset.name, asset.assigned_to), ("پرینتر کاربر", "علی"))

    def test_search_finds_arabic_typed_query_and_persian_digits(self):
        asset = AssetForm(self.asset_data(name="پرینتر طبقه ۲", serial_number="۱۲۳۴")).save()
        names = lambda text: list(search_assets(Asset.objects.all(), text).values_list("name", flat=True))
        self.assertEqual(names("پرينتر"), ["پرینتر طبقه ۲"])      # ي عربی
        self.assertEqual(names("طبقه 2"), ["پرینتر طبقه ۲"])     # رقم انگلیسی برای نام با رقم فارسی
        self.assertEqual(names("1234"), ["پرینتر طبقه ۲"])       # سریال با ارقام انگلیسی ذخیره شده
        self.assertEqual(asset.serial_number, "1234")

    def test_persian_digits_in_network_fields(self):
        asset = Asset.objects.create(branch=self.branch, name="PC", asset_type="desktop")
        data = {"name": "Ethernet", "ip_address": "۱۹۲.۱۶۸.۱.۵۰", "mac_address": "۲۴:۶A:0E:18:8E:17",
                "subnet_mask": "۲۵۵.۲۵۵.۲۵۵.۰", "gateway": "۱۹۲.۱۶۸.۱.۲۵۴", "ip_assignment": "static", "source": "manual"}
        form = NetworkInterfaceForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        nic = form.save(commit=False); nic.asset = asset; nic.save()
        self.assertEqual((nic.ip_address, nic.subnet_mask), ("192.168.1.50", "255.255.255.0"))

    def test_branch_list_pagination_keeps_filters(self):
        admin = User.objects.create_superuser("admin", password=PASSWORD)
        self.client.force_login(admin)
        for i in range(55):
            Branch.objects.create(name=f"شعبه {i:02d}", city="بم")
        response = self.client.get(reverse("inventory:branch_list"), {"q": "شعبه"})
        self.assertContains(response, "?q=%D8%B4%D8%B9%D8%A8%D9%87&page=2")
