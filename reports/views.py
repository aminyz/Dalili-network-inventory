from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from inventory.models import Asset, AssetStatus, Branch


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "reports/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["branch_total"] = Branch.objects.count()
        context["branch_active"] = Branch.objects.filter(is_active=True).count()
        context["asset_total"] = Asset.objects.count()
        context["asset_active"] = Asset.objects.filter(status=AssetStatus.ACTIVE).count()
        if self.request.user.has_perm("inventory.view_asset"):
            context["recent_changes"] = Asset.history.select_related("history_user").order_by(
                "-history_date")[:10]
        return context
