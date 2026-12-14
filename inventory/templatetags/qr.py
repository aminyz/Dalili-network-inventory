import segno
from django import template
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag
def qr_svg(url):
    """QR به‌صورت SVG درون‌خطی (بدون فایل و بدون اینترنت)."""
    svg = segno.make(url, error="m").svg_inline(scale=1, border=1, dark="#111111", light="#ffffff", omitsize=True)
    return mark_safe(svg)
