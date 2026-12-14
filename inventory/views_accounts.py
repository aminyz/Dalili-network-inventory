from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils.cache import add_never_cache_headers
from django.views import View
from django.views.generic import DetailView, ListView, TemplateView

from . import security
from .access import can_view_device, is_manager
from .forms import StyledAuthenticationForm, StyledPasswordChangeForm
from .forms_accounts import (PasswordResetForm, UserCreateForm, UserUpdateForm,
                             generate_temp_password)
from .models import Asset, Branch, SecurityEvent, UserProfile

User = get_user_model()
Kind = SecurityEvent.Kind


class ManagerRequiredMixin(UserPassesTestMixin):
    """فقط ادمین‌های اصلی IT (Superuser). کاربر واردنشده به صفحه ورود می‌رود، کاربر عادی ۴۰۳ می‌گیرد."""

    def test_func(self):
        return is_manager(self.request.user)


# ───────────────────────────── ورود و رمز ─────────────────────────────

class SecureLoginView(LoginView):
    authentication_form = StyledAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        security.log_event(self.request, Kind.LOGIN_OK, subject=form.get_user(), actor=form.get_user())
        return response


class ForcedPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    form_class = StyledPasswordChangeForm
    template_name = "registration/password_change.html"
    success_url = reverse_lazy("reports:home")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = getattr(self.request.user, "profile", None)
        context["forced"] = bool(profile and profile.must_change_password)
        return context

    def form_valid(self, form):
        response = super().form_valid(form)  # رمز را ذخیره و نشست را حفظ می‌کند
        UserProfile.objects.update_or_create(user=self.request.user, defaults={"must_change_password": False})
        security.log_event(self.request, Kind.PASSWORD_CHANGED, subject=self.request.user)
        messages.success(self.request, "رمز عبور شما تغییر کرد.")
        return response


# ───────────────────────────── «دستگاه‌های من» ─────────────────────────────

class MyDevicesView(LoginRequiredMixin, ListView):
    template_name = "inventory/my_devices.html"
    context_object_name = "assets"

    def get_queryset(self):
        return (Asset.objects.filter(authorized_users=self.request.user)
                .select_related("branch").prefetch_related("interfaces").order_by("branch__name", "name"))


class MyDeviceView(LoginRequiredMixin, DetailView):
    """نمای کوتاه‌شده برای کاربر عادی: بدون MAC، Gateway، یادداشت‌ها، سابقه بررسی و تاریخچه."""

    template_name = "inventory/my_device.html"
    context_object_name = "asset"

    def get_queryset(self):
        return Asset.objects.select_related("branch").prefetch_related("interfaces")

    def get_object(self, queryset=None):
        asset = super().get_object(queryset)
        if not can_view_device(self.request.user, asset):
            raise Http404
        return asset


# ───────────────────────────── مدیریت کاربران (فقط ادمین) ─────────────────────────────

def managed_users():
    """کاربران عادی. ادمین‌های اصلی از اینجا مدیریت نمی‌شوند (فقط با دستور createsuperuser)."""
    return User.objects.filter(is_superuser=False)


class UserListView(ManagerRequiredMixin, ListView):
    template_name = "inventory/user_list.html"
    context_object_name = "users"

    def get_queryset(self):
        return (managed_users().annotate(device_count=Count("authorized_assets"))
                .select_related("profile").order_by("username"))


class UserFormMixin:
    def device_groups(self, selected):
        selected = {str(pk) for pk in selected}
        groups = []
        for branch in Branch.objects.prefetch_related("assets").order_by("name"):
            assets = list(branch.assets.all())
            if assets:
                groups.append({"branch": branch, "assets": [
                    {"asset": a, "checked": str(a.pk) in selected} for a in assets]})
        return groups


class UserCreateView(ManagerRequiredMixin, UserFormMixin, View):
    template_name = "inventory/user_form.html"

    def render_form(self, request, form):
        selected = form["devices"].value() or []
        return render(request, self.template_name, {
            "form": form, "creating": True, "device_groups": self.device_groups(selected)})

    def get(self, request):
        return self.render_form(request, UserCreateForm())

    def post(self, request):
        form = UserCreateForm(request.POST)
        if not form.is_valid():
            return self.render_form(request, form)
        user, password = form.save()
        security.log_event(request, Kind.USER_CREATED, subject=user,
                           detail=f"{user.authorized_assets.count()} دستگاه مجاز")
        return credentials_page(request, user, password, created=True)


class UserUpdateView(ManagerRequiredMixin, UserFormMixin, View):
    template_name = "inventory/user_form.html"

    def get_user(self, pk):
        return get_object_or_404(managed_users(), pk=pk)

    def render_form(self, request, form, user):
        selected = form["devices"].value() or []
        return render(request, self.template_name, {
            "form": form, "target": user, "creating": False, "device_groups": self.device_groups(selected)})

    def get(self, request, pk):
        user = self.get_user(pk)
        return self.render_form(request, UserUpdateForm(user=user), user)

    def post(self, request, pk):
        user = self.get_user(pk)
        was_active = user.is_active
        form = UserUpdateForm(request.POST, user=user)
        if not form.is_valid():
            return self.render_form(request, form, user)
        form.save()
        security.log_event(request, Kind.USER_UPDATED, subject=user,
                           detail=f"{user.authorized_assets.count()} دستگاه مجاز")
        if was_active != user.is_active:
            security.log_event(request, Kind.USER_ENABLED if user.is_active else Kind.USER_DISABLED, subject=user)
        messages.success(request, f"اطلاعات «{user.username}» ذخیره شد.")
        return redirect("inventory:user_list")


class UserPasswordView(ManagerRequiredMixin, View):
    template_name = "inventory/user_password.html"

    def get_user(self, pk):
        return get_object_or_404(managed_users(), pk=pk)

    def get(self, request, pk):
        user = self.get_user(pk)
        return render(request, self.template_name, {"target": user, "form": PasswordResetForm(user=user)})

    def post(self, request, pk):
        user = self.get_user(pk)
        form = PasswordResetForm(request.POST, user=user)
        if not form.is_valid():
            return render(request, self.template_name, {"target": user, "form": form})
        password = form.cleaned_data["password"] or generate_temp_password()
        user.set_password(password)
        user.save()
        UserProfile.objects.update_or_create(user=user, defaults={"must_change_password": True})
        security.log_event(request, Kind.PASSWORD_RESET, subject=user)
        return credentials_page(request, user, password, created=False)


def credentials_page(request, user, password, created):
    """رمز فقط همین‌جا و یک‌بار نشان داده می‌شود (نه در پیام‌ها یا نشست) و کش نمی‌شود."""
    response = render(request, "inventory/user_credentials.html",
                      {"target": user, "password": password, "created": created})
    add_never_cache_headers(response)
    return response


class UserToggleView(ManagerRequiredMixin, View):
    def post(self, request, pk):
        user = get_object_or_404(managed_users(), pk=pk)
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
        security.log_event(request, Kind.USER_ENABLED if user.is_active else Kind.USER_DISABLED, subject=user)
        messages.success(request, f"حساب «{user.username}» {'فعال' if user.is_active else 'غیرفعال'} شد.")
        return redirect("inventory:user_list")

    def get(self, request, pk):
        raise Http404


class UserDeleteView(ManagerRequiredMixin, View):
    template_name = "inventory/user_confirm_delete.html"

    def get(self, request, pk):
        user = get_object_or_404(managed_users(), pk=pk)
        return render(request, self.template_name, {"target": user})

    def post(self, request, pk):
        user = get_object_or_404(managed_users(), pk=pk)
        username = user.username
        user.delete()
        security.log_event(request, Kind.USER_DELETED, detail=f"حساب «{username}» حذف شد")
        messages.success(request, f"حساب «{username}» حذف شد.")
        return redirect("inventory:user_list")


# ───────────────────────────── گزارش امنیتی ─────────────────────────────

class SecurityLogView(ManagerRequiredMixin, ListView):
    template_name = "inventory/security_log.html"
    context_object_name = "events"
    paginate_by = 50

    def get_queryset(self):
        queryset = SecurityEvent.objects.select_related("actor", "subject", "asset")
        kind = self.request.GET.get("kind", "")
        if kind in SecurityEvent.Kind.values:
            queryset = queryset.filter(kind=kind)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        context.update({"qs": params.urlencode(), "f_kind": self.request.GET.get("kind", ""),
                        "kinds": SecurityEvent.Kind.choices})
        return context
