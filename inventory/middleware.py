from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse


class ForcePasswordChangeMiddleware:
    """کاربری که مدیر برایش رمز موقت گذاشته، تا رمزش را عوض نکند به هیچ صفحه‌ای نمی‌رسد."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            profile = getattr(user, "profile", None)
            if profile is not None and profile.must_change_password:
                allowed = {reverse("password_change"), reverse("logout")}
                static = getattr(settings, "STATIC_URL", "/static/") or "/static/"
                if request.path not in allowed and not request.path.startswith(static):
                    return redirect("password_change")
        return self.get_response(request)
