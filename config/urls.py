from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from inventory.views_accounts import ForcedPasswordChangeView, SecureLoginView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", SecureLoginView.as_view(), name="login"),
    path("accounts/password/", ForcedPasswordChangeView.as_view(), name="password_change"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("inventory.urls")),
    path("", include("reports.urls")),
]
