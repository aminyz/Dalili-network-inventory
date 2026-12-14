from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .forms import AssetForm, BranchForm, InterfaceFormSet, VerificationForm
from .models import (Asset, AssetStatus, AssetType, Branch, NetworkInterface, Verification,
                     VerificationOutcome)
from .access import is_manager
from .filters import filter_assets


def querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


class BranchListView(PermissionRequiredMixin, ListView):
    permission_required = "inventory.view_branch"
    template_name = "inventory/branch_list.html"
    context_object_name = "branches"
    paginate_by = 50

    def get_queryset(self):
        queryset = Branch.objects.annotate(asset_count=Count("assets")).order_by("name")
        q = self.request.GET.get("q", "").strip()
        if q:
            queryset = queryset.filter(
                Q(name__icontains=q) | Q(code__icontains=q) | Q(city__icontains=q))
        status = self.request.GET.get("status", "")
        if status == "active":
            queryset = queryset.filter(is_active=True)
        elif status == "inactive":
            queryset = queryset.filter(is_active=False)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = self.request.GET.get("q", "")
        context["status"] = self.request.GET.get("status", "")
        context["qs"] = querystring_without_page(self.request)
        return context


class BranchDetailView(PermissionRequiredMixin, DetailView):
    permission_required = "inventory.view_branch"
    model = Branch
    template_name = "inventory/branch_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["assets"] = (Asset.objects.with_review_info().filter(branch=self.object)
                             .prefetch_related("interfaces"))
        context["hide_branch"] = True
        return context


class BranchCreateView(PermissionRequiredMixin, SuccessMessageMixin, CreateView):
    permission_required = "inventory.add_branch"
    model = Branch
    form_class = BranchForm
    template_name = "inventory/branch_form.html"
    success_message = "شعبه «%(name)s» ثبت شد."

    def get_success_url(self):
        return reverse_lazy("inventory:branch_detail", kwargs={"pk": self.object.pk})


class BranchUpdateView(PermissionRequiredMixin, SuccessMessageMixin, UpdateView):
    permission_required = "inventory.change_branch"
    model = Branch
    form_class = BranchForm
    template_name = "inventory/branch_form.html"
    success_message = "تغییرات شعبه «%(name)s» ذخیره شد."

    def get_success_url(self):
        return reverse_lazy("inventory:branch_detail", kwargs={"pk": self.object.pk})


class BranchDeleteView(PermissionRequiredMixin, DeleteView):
    permission_required = "inventory.delete_branch"
    model = Branch
    template_name = "inventory/branch_confirm_delete.html"
    success_url = reverse_lazy("inventory:branch_list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["asset_count"] = self.object.assets.count()
        return context

    def form_valid(self, form):
        name = self.object.name
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(
                self.request,
                "این شعبه دارایی ثبت‌شده دارد و حذف نمی‌شود. "
                "ابتدا دارایی‌هایش را حذف کنید یا به شعبه دیگری منتقل کنید.")
            return redirect("inventory:branch_detail", pk=self.object.pk)
        messages.success(self.request, f"شعبه «{name}» حذف شد.")
        return response


@login_required
@permission_required("inventory.change_branch", raise_exception=True)
@require_POST
def branch_toggle_active(request, pk):
    branch = get_object_or_404(Branch, pk=pk)
    branch.is_active = not branch.is_active
    branch.save()
    state = "فعال" if branch.is_active else "غیرفعال"
    messages.success(request, f"شعبه «{branch.name}» {state} شد.")
    return redirect("inventory:branch_detail", pk=branch.pk)


# ───────────────────────────── دارایی‌ها ─────────────────────────────

class AssetListView(PermissionRequiredMixin, ListView):
    permission_required = "inventory.view_asset"
    template_name = "inventory/asset_list.html"
    context_object_name = "assets"
    paginate_by = 25

    def get_queryset(self):
        queryset = (Asset.objects.with_review_info()
                    .select_related("branch").prefetch_related("interfaces"))
        return filter_assets(queryset, self.request.GET).order_by("branch__name", "name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        data = self.request.GET
        context.update({
            "q": data.get("q", ""),
            "f_branch": data.get("branch", ""),
            "f_type": data.get("type", ""),
            "f_status": data.get("status", ""),
            "f_review": data.get("review") == "1",
            "branches": Branch.objects.all(),
            "type_choices": AssetType.choices,
            "status_choices": AssetStatus.choices,
            "qs": querystring_without_page(self.request),
            "has_filters": any(data.get(k) for k in ("q", "branch", "type", "status", "review")),
        })
        return context


def interface_conflicts(asset):
    """برای هر رابط شبکه، دستگاه‌های دیگری را که همان IP یا MAC را دارند پیدا می‌کند."""
    interfaces = list(asset.interfaces.all())
    for interface in interfaces:
        interface.ip_conflicts = []
        interface.mac_matches = []
        if interface.ip_address:
            interface.ip_conflicts = list(
                NetworkInterface.objects.filter(ip_address=interface.ip_address)
                .exclude(asset=asset).select_related("asset"))
        if interface.mac_address:
            interface.mac_matches = list(
                NetworkInterface.objects.filter(mac_address=interface.mac_address)
                .exclude(asset=asset).select_related("asset"))
    return interfaces


class AssetDetailView(PermissionRequiredMixin, DetailView):
    permission_required = "inventory.view_asset"
    template_name = "inventory/asset_detail.html"
    context_object_name = "asset"

    def get_queryset(self):
        return Asset.objects.with_review_info().select_related("branch")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        asset = self.object
        context["interfaces"] = interface_conflicts(asset)
        context["verifications"] = asset.verifications.select_related("verified_by")[:20]
        context["history"] = asset.history.select_related("history_user")[:15]
        if is_manager(self.request.user):
            from .views_qr import qr_url
            context["qr_url"] = qr_url(asset)
            context["authorized_users"] = asset.authorized_users.order_by("username")
        return context


class AssetSaveMixin:
    """ثبت و ویرایش دارایی همراه با رابط‌های شبکه در یک صفحه."""

    template_name = "inventory/asset_form.html"
    form_class = AssetForm
    model = Asset
    is_update = False

    def get_formset(self):
        data = self.request.POST if self.request.method == "POST" else None
        return InterfaceFormSet(data, instance=self.object, prefix="interfaces")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["formset"] = kwargs.get("formset") or self.get_formset()
        context["is_update"] = self.is_update
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object() if self.is_update else None
        form = self.get_form()
        formset = self.get_formset()
        if form.is_valid() and formset.is_valid():
            try:
                with transaction.atomic():
                    self.object = form.save()
                    formset.instance = self.object
                    formset.save()
            except IntegrityError:
                form.add_error(None, "ذخیره نشد؛ اطلاعات تکراری یا ناسازگار است. فرم را بررسی کنید.")
            else:
                messages.success(request, f"دارایی «{self.object.name}» ذخیره شد.")
                return redirect("inventory:asset_detail", pk=self.object.pk)
        return self.render_to_response(self.get_context_data(form=form, formset=formset))


class AssetCreateView(AssetSaveMixin, PermissionRequiredMixin, CreateView):
    permission_required = "inventory.add_asset"

    def get_initial(self):
        initial = super().get_initial()
        branch = self.request.GET.get("branch", "")
        if branch.isdigit():
            initial["branch"] = branch
        return initial


class AssetUpdateView(AssetSaveMixin, PermissionRequiredMixin, UpdateView):
    permission_required = "inventory.change_asset"
    is_update = True


MARK_KINDS = {
    "cleaned": ("last_cleaned_at", "تمیزکاری"),
    "os": ("os_installed_at", "تعویض سیستم‌عامل"),
}


@login_required
@permission_required("inventory.change_asset", raise_exception=True)
@require_POST
def asset_mark_today(request, pk, kind):
    """ثبت سریع «امروز» برای آخرین تمیزکاری یا آخرین تعویض سیستم‌عامل."""
    if kind not in MARK_KINDS:
        raise Http404
    field, label = MARK_KINDS[kind]
    asset = get_object_or_404(Asset, pk=pk)
    setattr(asset, field, timezone.localdate())
    asset.save()
    messages.success(request, f"{label} «{asset.name}» با تاریخ امروز ثبت شد.")
    return redirect("inventory:asset_detail", pk=asset.pk)


class AssetDeleteView(PermissionRequiredMixin, DeleteView):
    permission_required = "inventory.delete_asset"
    model = Asset
    template_name = "inventory/asset_confirm_delete.html"
    context_object_name = "asset"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["interface_count"] = self.object.interfaces.count()
        context["verification_count"] = self.object.verifications.count()
        return context

    def get_success_url(self):
        return reverse("inventory:branch_detail", kwargs={"pk": self.object.branch_id})

    def form_valid(self, form):
        name = self.object.name
        response = super().form_valid(form)
        messages.success(self.request, f"دارایی «{name}» حذف شد.")
        return response


# ───────────────────────────── بررسی‌ها ─────────────────────────────

class VerificationListView(PermissionRequiredMixin, ListView):
    permission_required = "inventory.view_verification"
    template_name = "inventory/verification_list.html"
    context_object_name = "verifications"
    paginate_by = 25

    def get_queryset(self):
        data = self.request.GET
        queryset = Verification.objects.select_related("asset", "asset__branch", "verified_by")
        if data.get("q", "").strip():
            queryset = queryset.filter(asset__name__icontains=data["q"].strip())
        if data.get("branch", "").isdigit():
            queryset = queryset.filter(asset__branch_id=data["branch"])
        if data.get("outcome") in VerificationOutcome.values:
            queryset = queryset.filter(outcome=data["outcome"])
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        data = self.request.GET
        context.update({
            "q": data.get("q", ""),
            "f_branch": data.get("branch", ""),
            "f_outcome": data.get("outcome", ""),
            "branches": Branch.objects.all(),
            "outcome_choices": VerificationOutcome.choices,
            "qs": querystring_without_page(self.request),
            "has_filters": any(data.get(k) for k in ("q", "branch", "outcome")),
        })
        return context


class VerificationCreateView(PermissionRequiredMixin, CreateView):
    permission_required = "inventory.add_verification"
    form_class = VerificationForm
    template_name = "inventory/verification_form.html"

    def get_asset(self):
        if not hasattr(self, "_asset"):
            self._asset = get_object_or_404(Asset.objects.select_related("branch"), pk=self.kwargs["asset_pk"])
        return self._asset

    def get_initial(self):
        initial = super().get_initial()
        last = (Verification.objects.filter(verified_by=self.request.user)
                .order_by("-created_at").values_list("method", flat=True).first())
        if last:
            initial["method"] = last
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["asset"] = self.get_asset()
        return context

    def form_valid(self, form):
        form.instance.asset = self.get_asset()
        form.instance.verified_by = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, "بررسی ثبت شد.")
        return response

    def get_success_url(self):
        return reverse("inventory:asset_detail", kwargs={"pk": self.get_asset().pk})


class VerificationUpdateView(PermissionRequiredMixin, UpdateView):
    permission_required = "inventory.change_verification"
    model = Verification
    form_class = VerificationForm
    template_name = "inventory/verification_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["asset"] = self.object.asset
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "تغییرات بررسی ذخیره شد.")
        return response

    def get_success_url(self):
        return reverse("inventory:asset_detail", kwargs={"pk": self.object.asset_id})


class VerificationDeleteView(PermissionRequiredMixin, DeleteView):
    permission_required = "inventory.delete_verification"
    model = Verification
    template_name = "inventory/verification_confirm_delete.html"

    def get_success_url(self):
        return reverse("inventory:asset_detail", kwargs={"pk": self.object.asset_id})

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "بررسی حذف شد.")
        return response
