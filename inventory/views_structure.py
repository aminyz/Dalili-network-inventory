from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView

from .forms import FloorForm, RoomForm
from .models import Branch, Floor, Room


class BranchStructureView(PermissionRequiredMixin, DetailView):
    """ساختار ساختمان یک شعبه: طبقه‌ها و اتاق‌ها."""

    permission_required = "inventory.view_floor"
    model = Branch
    template_name = "inventory/branch_structure.html"
    context_object_name = "branch"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        floors = (self.object.floors.prefetch_related("rooms", "rooms__assets", "assets")
                  .order_by("-level", "name"))
        context["floors"] = floors
        context["unplaced"] = self.object.assets.filter(floor__isnull=True).count()
        return context


class _StructureFormView(PermissionRequiredMixin, View):
    template_name = "inventory/structure_form.html"

    def render_form(self, request, form, title, back):
        return render(request, self.template_name, {"form": form, "title": title, "back": back})


class FloorCreateView(_StructureFormView):
    permission_required = "inventory.add_floor"

    def dispatch(self, request, *args, **kwargs):
        self.branch = get_object_or_404(Branch, pk=kwargs["branch_pk"])
        return super().dispatch(request, *args, **kwargs)

    def back(self):
        return reverse("inventory:branch_structure", args=[self.branch.pk])

    def get(self, request, branch_pk):
        return self.render_form(request, FloorForm(branch=self.branch), f"طبقه جدید · {self.branch.name}", self.back())

    def post(self, request, branch_pk):
        form = FloorForm(request.POST, branch=self.branch)
        if not form.is_valid():
            return self.render_form(request, form, f"طبقه جدید · {self.branch.name}", self.back())
        floor = form.save(commit=False)
        floor.branch = self.branch
        floor.save()
        messages.success(request, f"طبقه «{floor.name}» ثبت شد.")
        return redirect(self.back())


class FloorUpdateView(_StructureFormView):
    permission_required = "inventory.change_floor"

    def dispatch(self, request, *args, **kwargs):
        self.floor = get_object_or_404(Floor.objects.select_related("branch"), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def back(self):
        return reverse("inventory:branch_structure", args=[self.floor.branch_id])

    def get(self, request, pk):
        form = FloorForm(instance=self.floor, branch=self.floor.branch)
        return self.render_form(request, form, f"ویرایش طبقه «{self.floor.name}»", self.back())

    def post(self, request, pk):
        form = FloorForm(request.POST, instance=self.floor, branch=self.floor.branch)
        if not form.is_valid():
            return self.render_form(request, form, f"ویرایش طبقه «{self.floor.name}»", self.back())
        form.save()
        messages.success(request, "تغییرات طبقه ذخیره شد.")
        return redirect(self.back())


class FloorDeleteView(PermissionRequiredMixin, View):
    permission_required = "inventory.delete_floor"
    template_name = "inventory/structure_confirm_delete.html"

    def get(self, request, pk):
        floor = get_object_or_404(Floor.objects.select_related("branch"), pk=pk)
        return render(request, self.template_name, {
            "title": f"حذف طبقه «{floor.name}»", "object": floor, "kind": "طبقه",
            "rooms": floor.rooms.count(), "devices": floor.assets.count(),
            "back": reverse("inventory:branch_structure", args=[floor.branch_id])})

    def post(self, request, pk):
        floor = get_object_or_404(Floor, pk=pk)
        branch_id, name = floor.branch_id, floor.name
        floor.delete()
        messages.success(request, f"طبقه «{name}» حذف شد. دستگاه‌ها دست نخوردند و فقط بدون طبقه شدند.")
        return redirect("inventory:branch_structure", pk=branch_id)


class RoomCreateView(_StructureFormView):
    permission_required = "inventory.add_room"

    def dispatch(self, request, *args, **kwargs):
        self.floor = get_object_or_404(Floor.objects.select_related("branch"), pk=kwargs["floor_pk"])
        return super().dispatch(request, *args, **kwargs)

    def back(self):
        return reverse("inventory:branch_structure", args=[self.floor.branch_id])

    def get(self, request, floor_pk):
        return self.render_form(request, RoomForm(floor=self.floor), f"اتاق جدید · {self.floor.name}", self.back())

    def post(self, request, floor_pk):
        form = RoomForm(request.POST, floor=self.floor)
        if not form.is_valid():
            return self.render_form(request, form, f"اتاق جدید · {self.floor.name}", self.back())
        room = form.save(commit=False)
        room.floor = self.floor
        room.save()
        messages.success(request, f"اتاق «{room.name}» ثبت شد.")
        return redirect(self.back())


class RoomUpdateView(_StructureFormView):
    permission_required = "inventory.change_room"

    def dispatch(self, request, *args, **kwargs):
        self.room = get_object_or_404(Room.objects.select_related("floor", "floor__branch"), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def back(self):
        return reverse("inventory:branch_structure", args=[self.room.floor.branch_id])

    def get(self, request, pk):
        return self.render_form(request, RoomForm(instance=self.room, floor=self.room.floor),
                                f"ویرایش اتاق «{self.room.name}»", self.back())

    def post(self, request, pk):
        form = RoomForm(request.POST, instance=self.room, floor=self.room.floor)
        if not form.is_valid():
            return self.render_form(request, form, f"ویرایش اتاق «{self.room.name}»", self.back())
        form.save()
        messages.success(request, "تغییرات اتاق ذخیره شد.")
        return redirect(self.back())


class RoomDeleteView(PermissionRequiredMixin, View):
    permission_required = "inventory.delete_room"
    template_name = "inventory/structure_confirm_delete.html"

    def get(self, request, pk):
        room = get_object_or_404(Room.objects.select_related("floor"), pk=pk)
        return render(request, self.template_name, {
            "title": f"حذف اتاق «{room.name}»", "object": room, "kind": "اتاق",
            "rooms": 0, "devices": room.assets.count(),
            "back": reverse("inventory:branch_structure", args=[room.floor.branch_id])})

    def post(self, request, pk):
        room = get_object_or_404(Room.objects.select_related("floor"), pk=pk)
        branch_id, name = room.floor.branch_id, room.name
        room.delete()
        messages.success(request, f"اتاق «{name}» حذف شد. دستگاه‌ها دست نخوردند و فقط بدون اتاق شدند.")
        return redirect("inventory:branch_structure", pk=branch_id)
