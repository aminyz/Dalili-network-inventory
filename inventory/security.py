"""قفل ورود در برابر حدس رمز، و ثبت رویدادهای امنیتی."""
from django.conf import settings
from django.core.cache import cache

from .models import SecurityEvent


def client_ip(request):
    return request.META.get("REMOTE_ADDR") or None


def log_event(request, kind, subject=None, asset=None, detail="", actor=None):
    user = getattr(request, "user", None)
    if actor is None and user is not None and user.is_authenticated:
        actor = user
    return SecurityEvent.objects.create(
        kind=kind, actor=actor, subject=subject, asset=asset,
        detail=detail[:200], ip_address=client_ip(request))


def _limits():
    return (getattr(settings, "LOGIN_MAX_FAILURES", 5), getattr(settings, "LOGIN_LOCK_SECONDS", 900))


def lock_key(request, username):
    return f"login-fail:{(username or '').strip().lower()}:{client_ip(request)}"


def is_locked(key):
    maximum, _ = _limits()
    return cache.get(key, 0) >= maximum


def register_failure(key):
    _, seconds = _limits()
    cache.add(key, 0, seconds)
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, seconds)
        return 1


def clear_failures(key):
    cache.delete(key)
