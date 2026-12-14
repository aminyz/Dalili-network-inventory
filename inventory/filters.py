from .models import AssetStatus, AssetType
from .search import search_assets


def filter_assets(queryset, params):
    """فیلترهای فهرست دارایی‌ها (برای صفحه فهرست و خروجی CSV یکسان است)."""
    queryset = search_assets(queryset, params.get("q", ""))
    if params.get("branch", "").isdigit():
        queryset = queryset.filter(branch_id=params["branch"])
    if params.get("type") in AssetType.values:
        queryset = queryset.filter(asset_type=params["type"])
    if params.get("status") in AssetStatus.values:
        queryset = queryset.filter(status=params["status"])
    if params.get("review") == "1":
        queryset = queryset.filter(needs_review=True)
    return queryset
