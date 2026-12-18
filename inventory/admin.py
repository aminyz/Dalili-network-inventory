from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .forms import BaseInterfaceFormSet
from .models import (Asset, Branch, Floor, NetworkInterface, Room, SecurityEvent, UserProfile,
                     Verification)


@admin.register(Branch)
class BranchAdmin(SimpleHistoryAdmin):
    list_display = ("name", "code", "city", "is_active")
    list_filter = ("is_active", "city")
    search_fields = ("name", "code", "city")


class NetworkInterfaceInline(admin.TabularInline):
    model = NetworkInterface
    formset = BaseInterfaceFormSet
    extra = 0
    fields = ("name", "mac_address", "ip_address", "subnet_mask", "gateway",
              "ip_assignment", "is_primary", "source", "last_seen_at")


@admin.register(Asset)
class AssetAdmin(SimpleHistoryAdmin):
    list_display = ("name", "asset_type", "branch", "status", "hostname", "serial_number")
    list_filter = ("branch", "asset_type", "status")
    search_fields = ("name", "hostname", "serial_number", "asset_tag",
                     "interfaces__ip_address", "interfaces__mac_address")
    list_select_related = ("branch",)
    inlines = [NetworkInterfaceInline]
    filter_horizontal = ("authorized_users",)


@admin.register(NetworkInterface)
class NetworkInterfaceAdmin(SimpleHistoryAdmin):
    list_display = ("asset", "name", "ip_address", "mac_address", "is_primary", "source")
    list_filter = ("source", "ip_assignment", "is_primary")
    search_fields = ("asset__name", "ip_address", "mac_address")
    list_select_related = ("asset",)


@admin.register(Verification)
class VerificationAdmin(SimpleHistoryAdmin):
    list_display = ("asset", "verified_at", "method", "outcome", "verified_by")
    list_filter = ("outcome", "method")
    search_fields = ("asset__name", "notes", "evidence_reference")
    list_select_related = ("asset", "verified_by")
    readonly_fields = ("verified_by",)

    def save_model(self, request, obj, form, change):
        if not change and not obj.verified_by:
            obj.verified_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(SecurityEvent)
class SecurityEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "actor", "subject", "asset", "ip_address")
    list_filter = ("kind",)
    readonly_fields = [f.name for f in SecurityEvent._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "must_change_password")


@admin.register(Floor)
class FloorAdmin(SimpleHistoryAdmin):
    list_display = ("name", "branch", "level")
    list_filter = ("branch",)


@admin.register(Room)
class RoomAdmin(SimpleHistoryAdmin):
    list_display = ("name", "floor")
    list_filter = ("floor__branch",)
