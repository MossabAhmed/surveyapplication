"""Version of the responses a page shows: it changes when one arrives or is deleted."""
from uuid import UUID

from django.db.models import Count, Max

from survey.models import Response


def live_version(user, survey_uuid=""):
    responses = Response.objects.filter(survey__created_by=user)
    if survey_uuid:
        try:
            responses = responses.filter(survey__uuid=UUID(str(survey_uuid)))
        except ValueError:
            return ""
    found = responses.aggregate(n=Count("id"), last=Max("id"))
    return f"{found['n']}-{found['last'] or 0}"
