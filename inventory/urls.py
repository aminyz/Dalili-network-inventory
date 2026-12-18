from django.urls import path

from . import views, views_accounts, views_map, views_qr, views_structure

app_name = "inventory"

urlpatterns = [
    # شعب
    path("branches/", views.BranchListView.as_view(), name="branch_list"),
    path("branches/new/", views.BranchCreateView.as_view(), name="branch_create"),
    path("branches/<int:pk>/", views.BranchDetailView.as_view(), name="branch_detail"),
    path("branches/<int:pk>/edit/", views.BranchUpdateView.as_view(), name="branch_update"),
    path("branches/<int:pk>/delete/", views.BranchDeleteView.as_view(), name="branch_delete"),
    path("branches/<int:pk>/toggle/", views.branch_toggle_active, name="branch_toggle"),
    # دارایی‌ها
    path("assets/", views.AssetListView.as_view(), name="asset_list"),
    path("assets/new/", views.AssetCreateView.as_view(), name="asset_create"),
    path("assets/<int:pk>/", views.AssetDetailView.as_view(), name="asset_detail"),
    path("assets/<int:pk>/edit/", views.AssetUpdateView.as_view(), name="asset_update"),
    path("assets/<int:pk>/delete/", views.AssetDeleteView.as_view(), name="asset_delete"),
    path("assets/<int:pk>/mark/<str:kind>/", views.asset_mark_today, name="asset_mark"),
    # بررسی‌ها
    path("assets/<int:asset_pk>/verify/", views.VerificationCreateView.as_view(), name="verification_create"),
    path("verifications/", views.VerificationListView.as_view(), name="verification_list"),
    path("verifications/<int:pk>/edit/", views.VerificationUpdateView.as_view(), name="verification_update"),
    path("verifications/<int:pk>/delete/", views.VerificationDeleteView.as_view(), name="verification_delete"),
    # دستگاه‌های من (کاربران عادی)
    path("my/", views_accounts.MyDevicesView.as_view(), name="my_devices"),
    path("my/<int:pk>/", views_accounts.MyDeviceView.as_view(), name="my_device"),
    # QR و برچسب‌ها
    path("q/<str:token>/", views_qr.qr_entry, name="qr_entry"),
    path("labels/", views_qr.LabelsView.as_view(), name="labels"),
    path("assets/<int:pk>/qr/regenerate/", views_qr.asset_qr_regenerate, name="qr_regenerate"),
    # مدیریت کاربران (فقط ادمین‌های اصلی)
    path("users/", views_accounts.UserListView.as_view(), name="user_list"),
    path("users/new/", views_accounts.UserCreateView.as_view(), name="user_create"),
    path("users/<int:pk>/edit/", views_accounts.UserUpdateView.as_view(), name="user_update"),
    path("users/<int:pk>/password/", views_accounts.UserPasswordView.as_view(), name="user_password"),
    path("users/<int:pk>/toggle/", views_accounts.UserToggleView.as_view(), name="user_toggle"),
    path("users/<int:pk>/delete/", views_accounts.UserDeleteView.as_view(), name="user_delete"),
    path("security-log/", views_accounts.SecurityLogView.as_view(), name="security_log"),
    # ساختار ساختمان: طبقه و اتاق (فقط ادمین)
    path("branches/<int:pk>/structure/", views_structure.BranchStructureView.as_view(), name="branch_structure"),
    path("branches/<int:branch_pk>/floors/new/", views_structure.FloorCreateView.as_view(), name="floor_create"),
    path("floors/<int:pk>/edit/", views_structure.FloorUpdateView.as_view(), name="floor_update"),
    path("floors/<int:pk>/delete/", views_structure.FloorDeleteView.as_view(), name="floor_delete"),
    path("floors/<int:floor_pk>/rooms/new/", views_structure.RoomCreateView.as_view(), name="room_create"),
    path("rooms/<int:pk>/edit/", views_structure.RoomUpdateView.as_view(), name="room_update"),
    path("rooms/<int:pk>/delete/", views_structure.RoomDeleteView.as_view(), name="room_delete"),
    # نقشه سه‌بعدی (فقط ادمین)
    path("map/", views_map.MapView.as_view(), name="map"),
    path("api/map/overview/", views_map.map_overview, name="map_overview"),
    path("api/map/branch/<int:pk>/", views_map.map_branch, name="map_branch"),
    path("api/map/search/", views_map.map_search, name="map_search"),
]
