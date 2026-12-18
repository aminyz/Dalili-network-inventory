"""نقشه سه‌بعدی: صفحه و داده‌های JSON (فقط‌خواندنی، فقط برای ادمین‌ها)."""
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.generic import TemplateView

from .filters import filter_assets
from .jalali import format_jdate
from .models import Asset, AssetStatus, Branch, VerificationOutcome

PROBLEM_OUTCOMES = (VerificationOutcome.DISCREPANCY, VerificationOutcome.NOT_FOUND)
VIRTUAL_FLOOR_NAME = "بدون طبقه"


def device_state(asset):
    """وضعیت نمایشی روی نقشه: ok، review، problem یا inactive."""
    if asset.status != AssetStatus.ACTIVE:
        return "inactive"
    if asset.last_outcome in PROBLEM_OUTCOMES:
        return "problem"
    if asset.needs_review:
        return "review"
    return "ok"


def device_json(asset):
    nic = asset.primary_interface
    return {
        "id": asset.pk,
        "name": asset.name,
        "type": asset.asset_type,
        "type_label": asset.get_asset_type_display(),
        "state": device_state(asset),
        "status_label": asset.get_status_display(),
        "ip": nic.ip_address if nic and nic.ip_address else "",
        "hostname": asset.hostname,
        "last_verified": format_jdate(asset.last_verified_at) if asset.last_verified_at else "",
        "url": f"/assets/{asset.pk}/",
    }


def _counts(devices):
    return {"devices": len(devices),
            "review": sum(1 for d in devices if d["state"] == "review"),
            "problem": sum(1 for d in devices if d["state"] == "problem")}


class MapView(PermissionRequiredMixin, TemplateView):
    permission_required = "inventory.view_asset"
    template_name = "inventory/map.html"


@login_required
@permission_required("inventory.view_asset", raise_exception=True)
def map_overview(request):
    assets = list(Asset.objects.with_review_info().values("branch_id", "status", "needs_review", "last_outcome", "floor_id"))
    stats = {}
    for row in assets:
        item = stats.setdefault(row["branch_id"], {"devices": 0, "review": 0, "problem": 0, "unplaced": 0})
        item["devices"] += 1
        if row["status"] == AssetStatus.ACTIVE:
            if row["last_outcome"] in PROBLEM_OUTCOMES:
                item["problem"] += 1
            elif row["needs_review"]:
                item["review"] += 1
        if row["floor_id"] is None:
            item["unplaced"] += 1
    branches = []
    for branch in Branch.objects.annotate(floor_count=Count("floors")).order_by("name"):
        stat = stats.get(branch.pk, {"devices": 0, "review": 0, "problem": 0, "unplaced": 0})
        branches.append({
            "id": branch.pk, "name": branch.name, "city": branch.city, "active": branch.is_active,
            # ارتفاع ساختمان: طبقه‌های واقعی + یک طبقه فرضی برای دستگاه‌های بدون طبقه
            "floors": branch.floor_count + (1 if stat["unplaced"] else 0) or 1,
            "defined_floors": branch.floor_count, **stat,
        })
    totals = {k: sum(b[k] for b in branches) for k in ("devices", "review", "problem")}
    return JsonResponse({"branches": branches, "totals": totals}, json_dumps_params={"ensure_ascii": False})


@login_required
@permission_required("inventory.view_asset", raise_exception=True)
def map_branch(request, pk):
    branch = get_object_or_404(Branch, pk=pk)
    assets = (Asset.objects.with_review_info().filter(branch=branch)
              .select_related("floor", "room").prefetch_related("interfaces"))
    floors = {f.pk: {"id": f.pk, "name": f.name, "level": f.level, "virtual": False,
                     "rooms": {r.pk: {"id": r.pk, "name": r.name, "devices": []} for r in f.rooms.all()},
                     "loose": []} for f in branch.floors.prefetch_related("rooms")}
    virtual = {"id": None, "name": VIRTUAL_FLOOR_NAME, "level": -999, "virtual": True, "rooms": {}, "loose": []}
    for asset in assets:
        data = device_json(asset)
        floor = floors.get(asset.floor_id) if asset.floor_id else None
        if asset.room_id and asset.room and asset.room.floor_id in floors:
            floor = floors[asset.room.floor_id]
            floor["rooms"][asset.room_id]["devices"].append(data)
        elif floor:
            floor["loose"].append(data)
        else:
            virtual["loose"].append(data)
    ordered = list(floors.values())
    if virtual["loose"]:
        ordered.append(virtual)
    result = []
    for floor in sorted(ordered, key=lambda f: f["level"]):
        rooms = list(floor["rooms"].values())
        everything = floor["loose"] + [d for r in rooms for d in r["devices"]]
        result.append({**floor, "rooms": rooms, "counts": _counts(everything)})
    all_devices = [d for f in result for d in f["loose"] + [x for r in f["rooms"] for x in r["devices"]]]
    return JsonResponse({
        "branch": {"id": branch.pk, "name": branch.name, "city": branch.city},
        "floors": result, "counts": _counts(all_devices),
    }, json_dumps_params={"ensure_ascii": False})


@login_required
@permission_required("inventory.view_asset", raise_exception=True)
def map_search(request):
    """جست‌وجوی سریع برای پرواز دوربین به یک دستگاه."""
    text = request.GET.get("q", "").strip()
    if len(text) < 2:
        return JsonResponse({"results": []})
    queryset = Asset.objects.with_review_info().select_related("branch", "floor", "room")
    queryset = filter_assets(queryset, {"q": text}).order_by("branch__name", "name")[:8]
    results = [{
        "id": a.pk, "name": a.name, "type_label": a.get_asset_type_display(), "branch_id": a.branch_id,
        "branch": a.branch.name, "floor_id": a.room.floor_id if a.room_id else a.floor_id,
        "floor": (a.room.floor.name if a.room_id else a.floor.name if a.floor_id else VIRTUAL_FLOOR_NAME),
        "room": a.room.name if a.room_id else "",
    } for a in queryset]
    return JsonResponse({"results": results}, json_dumps_params={"ensure_ascii": False})
