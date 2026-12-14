from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("dashboard/", views.DashboardView.as_view(), name="dashboard"),
    path("reports/", views.ReportsView.as_view(), name="reports"),
    path("reports/export/assets.csv", views.AssetsCsvView.as_view(), name="export_assets"),
    path("reports/export/interfaces.csv", views.InterfacesCsvView.as_view(), name="export_interfaces"),
]
