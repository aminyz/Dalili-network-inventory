from collections import OrderedDict

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Count
from django.shortcuts import redirect
from django.views import View
from django.views.generic import TemplateView

from inventory.filters import filter_assets
from inventory.models import Asset, AssetStatus, AssetType, Branch

from . import exports


class HomeView(LoginRequiredMixin, View):
    """نقطه ورود پس از لاگین: ادمین به داشبورد، کاربر عادی به «دستگاه‌های من»."""

    def get(self, request):
        if request.user.has_perm("inventory.view_asset"):
            return redirect("reports:dashboard")
        return redirect("inventory:my_devices")


class DashboardView(PermissionRequiredMixin, TemplateView):
    permission_required = "inventory.view_asset"
    template_name = "reports/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        review = (Asset.objects.with_review_info().filter(needs_review=True)
                  .values("branch_id").annotate(total=Count("id")))
        review_by_branch = {row["branch_id"]: row["total"] for row in review}

        branches = list(Branch.objects.filter(is_active=True).annotate(asset_count=Count("assets")))
        for branch in branches:
            branch.review_count = review_by_branch.get(branch.pk, 0)

        context.update({
            "branch_rows": branches,
            "asset_total": Asset.objects.count(),
            "asset_active": Asset.objects.filter(status=AssetStatus.ACTIVE).count(),
            "review_total": sum(review_by_branch.values()),
            "branch_active": len(branches),
            "recent_changes": Asset.history.select_related("history_user").order_by("-history_date")[:6],
        })
        return context


class ReportsView(PermissionRequiredMixin, TemplateView):
    permission_required = "inventory.view_asset"
    template_name = "reports/reports.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        type_labels = dict(AssetType.choices)

        counts = (Asset.objects.values("branch__name", "asset_type")
                  .annotate(total=Count("id")).order_by("branch__name"))
        used_types = sorted({row["asset_type"] for row in counts},
                            key=lambda t: list(type_labels).index(t))
        matrix = OrderedDict()
        for row in counts:
            line = matrix.setdefault(row["branch__name"], {"cells": {}, "total": 0})
            line["cells"][row["asset_type"]] = row["total"]
            line["total"] += row["total"]
        matrix_rows = [
            {"branch": name, "total": line["total"],
             "cells": [line["cells"].get(t, 0) for t in used_types]}
            for name, line in matrix.items()
        ]
        type_totals = [sum(r["cells"][i] for r in matrix_rows) for i in range(len(used_types))]

        statuses = dict(AssetStatus.choices)
        status_rows = [
            {"label": statuses[row["status"]], "total": row["total"]}
            for row in Asset.objects.values("status").annotate(total=Count("id")).order_by("-total")
        ]
        review_qs = (Asset.objects.with_review_info().filter(needs_review=True)
                     .select_related("branch").order_by("branch__name", "name"))
        context.update({
            "type_headers": [type_labels[t] for t in used_types],
            "matrix_rows": matrix_rows,
            "type_totals": type_totals,
            "grand_total": sum(type_totals),
            "status_rows": status_rows,
            "review_total": review_qs.count(),
            "review_rows": review_qs[:10],
        })
        return context


class AssetsCsvView(PermissionRequiredMixin, View):
    permission_required = "inventory.view_asset"

    def get(self, request):
        queryset = (Asset.objects.with_review_info().select_related("branch", "floor", "room")
                    .prefetch_related("interfaces"))
        queryset = filter_assets(queryset, request.GET).order_by("branch__name", "name")
        return exports.csv_response("assets", exports.ASSET_HEADER, exports.asset_rows(queryset))


class InterfacesCsvView(PermissionRequiredMixin, View):
    permission_required = "inventory.view_asset"

    def get(self, request):
        return exports.csv_response("network-interfaces", exports.INTERFACE_HEADER, exports.interface_rows())
