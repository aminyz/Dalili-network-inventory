def is_manager(user):
    """ادمین اصلی IT. فقط ادمین‌ها (Superuser) کاربر و دسترسی تعریف می‌کنند."""
    return bool(user and user.is_authenticated and user.is_active and user.is_superuser)


def can_view_device(user, asset):
    """هیچ‌کس بدون حساب تعریف‌شده توسط مدیریت، به هیچ اطلاعاتی دسترسی ندارد، حتی دستگاه خودش."""
    if not (user and user.is_authenticated and user.is_active):
        return False
    if user.is_superuser or user.has_perm("inventory.view_asset"):
        return True
    return asset.authorized_users.filter(pk=user.pk).exists()
