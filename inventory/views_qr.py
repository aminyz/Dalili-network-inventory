from urllib.parse import urlparse

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from . import security
from .access import can_view_device, is_manager
from .models import Asset, Branch, SecurityEvent
from .views_accounts import ManagerRequiredMixin

Kind = SecurityEvent.Kind


def site_base_url():
    return getattr(settings, "SITE_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def qr_url(asset):
    return f"{site_base_url()}{reverse('inventory:qr_entry', args=[asset.ensure_qr_token()])}"


@login_required
def qr_entry(request, token):
    """مقصد QR روی دستگاه: بدون ورود فقط صفحه ورود دیده می‌شود (login_required پیش از هر جست‌وجو اجرا می‌شود).

    «توکن نامعتبر» و «دسترسی ندارید» عمداً یک پاسخ یکسان دارند تا کسی نتواند وجود دستگاه را حدس بزند.
    """
    asset = Asset.objects.filter(qr_token=token).first()
    if asset and can_view_device(request.user, asset):
        security.log_event(request, Kind.QR_GRANTED, asset=asset)
        if request.user.has_perm("inventory.view_asset"):
            return redirect("inventory:asset_detail", pk=asset.pk)
        return redirect("inventory:my_device", pk=asset.pk)
    security.log_event(request, Kind.QR_DENIED, asset=asset,
                       detail="" if asset else "توکن نامعتبر")
    return render(request, "inventory/access_denied.html", status=404)


class LabelsView(ManagerRequiredMixin, TemplateView):
    """صفحه چاپ برچسب QR؛ برای یک شعبه، یک دستگاه یا همه."""

    template_name = "inventory/labels.html"
    SIZES = {"s": "کوچک (۴ سانتی‌متر)", "m": "متوسط (۵٫۵ سانتی‌متر)", "l": "بزرگ (۷ سانتی‌متر)"}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        data = self.request.GET
        assets = Asset.objects.select_related("branch")
        if data.get("asset", "").isdigit():
            assets = assets.filter(pk=data["asset"])
        elif data.get("branch", "").isdigit():
            assets = assets.filter(branch_id=data["branch"])
        elif data.get("all") != "1":
            assets = assets.none()
        labels = [{"asset": asset, "url": qr_url(asset)} for asset in assets.order_by("branch__name", "name")]
        host = urlparse(site_base_url()).hostname or ""
        context.update({
            "labels": labels,
            "branches": Branch.objects.all(),
            "f_branch": data.get("branch", ""),
            "size": data.get("size") if data.get("size") in self.SIZES else "m",
            "sizes": self.SIZES,
            "base_url": site_base_url(),
            "base_is_local": host in ("localhost", "0.0.0.0", "::1") or host.startswith("127."),
            "selected": bool(labels) or data.get("branch") or data.get("asset") or data.get("all"),
        })
        return context


@login_required
@require_POST
def asset_qr_regenerate(request, pk):
    if not is_manager(request.user):
        raise Http404
    asset = get_object_or_404(Asset, pk=pk)
    asset.ensure_qr_token(regenerate=True)
    security.log_event(request, Kind.QR_REGENERATED, asset=asset, detail="QR قبلی دیگر کار نمی‌کند")
    messages.success(request, "QR جدید صادر شد؛ برچسب قبلی دیگر معتبر نیست. برچسب جدید را چاپ کنید.")
    return redirect("inventory:asset_detail", pk=asset.pk)
