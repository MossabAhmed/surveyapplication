from pathlib import Path

from django.conf import settings
from django.utils.safestring import mark_safe

_ASSETS = Path(__file__).resolve().parent / "static" / "survey"


def _version():
    return int(max((f.stat().st_mtime for f in _ASSETS.glob("*.*s")), default=0))


_VERSION = _version()


def _site_style():
    color = settings.SITE_COLOR
    if not color:
        return ""
    from survey.models import readable_on
    return mark_safe(  # checked in the settings: "#rrggbb" only
        f':root{{--color-primary:{color};--color-primary-content:{readable_on(color)};'
        f'--color-neutral:color-mix(in oklab,{color} 38%,#0c1a20);--bright:color-mix(in oklab,{color} 45%,white)}}'
        f'[data-theme="koko-dark"]{{--color-primary:color-mix(in oklab,{color} 70%,white);--color-primary-content:#0c1a20}}'
    )


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "SITE_STYLE": _site_style(),
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        # Changes with the files, so nobody has to clear the browser cache.
        "ASSET_VERSION": _version() if settings.DEBUG else _VERSION,
    }
