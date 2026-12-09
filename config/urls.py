from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from inventory.forms import StyledAuthenticationForm

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", auth_views.LoginView.as_view(
        authentication_form=StyledAuthenticationForm), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("inventory.urls")),
    path("", include("reports.urls")),
]
