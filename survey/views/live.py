"""Tells an open page whether responses have arrived since it was drawn."""
from django.http import JsonResponse
from django.views.decorators.cache import never_cache

from survey.services.live import live_version


@never_cache
def live(request):
    """
    Asked every few seconds by the pages that show responses, so it stays a single small
    query. Plain requests rather than an open connection: they work on every host,
    and an open connection would keep one of the few server threads busy per visitor.
    """
    if not request.user.is_authenticated:
        return JsonResponse({}, status=401)
    return JsonResponse({"version": live_version(request.user, request.GET.get("survey", ""))})
