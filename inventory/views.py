from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .forms import BranchForm
from .models import Branch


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
        return context


class BranchDetailView(PermissionRequiredMixin, DetailView):
    permission_required = "inventory.view_branch"
    model = Branch
    template_name = "inventory/branch_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["assets"] = self.object.assets.prefetch_related("interfaces")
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
