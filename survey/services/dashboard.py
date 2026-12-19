"""Lists and figures of the dashboard."""
from datetime import datetime, timedelta

from django.core.paginator import Paginator
from django.db.models import Avg, Count, Max, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from survey.models import Response, Survey


def get_dashboard_surveys(user, params, page_number=1):
    """
    Reusable logic to filter surveys and return pagination data.
    """
    query = params.get('search', '').strip()
    state_filter = params.get('state_filter', '').strip()
    responses_filter = params.get('responses_filter', '').strip()
    start_date = params.get('start_date', '').strip()
    end_date = params.get('end_date', '').strip()

    surveys = Survey.objects.filter(created_by=user).annotate(
        responses_count=Count('responses'), last_response=Max('responses__created_at')
    )

    # 1. Date Filter
    if start_date:
        try:
            start_date_obj = datetime.strptime(start_date, '%Y-%m-%d').date()
            surveys = surveys.filter(last_updated__date__gte=start_date_obj)
        except ValueError:
            pass
            
    if end_date:
        try:
            end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
            surveys = surveys.filter(last_updated__date__lte=end_date_obj)
        except ValueError:
            pass

    # 2. State Filter
    if state_filter and state_filter.lower() in ['draft', 'published', 'archived']:
         surveys = surveys.filter(state=state_filter.lower())

    # 3. Responses Filter
    if responses_filter == 'has_responses':
        surveys = surveys.filter(responses_count__gt=0)
    elif responses_filter == 'no_responses':
        surveys = surveys.filter(responses_count=0)

    # 4. Search
    if query:
        surveys = surveys.filter(
            Q(title__icontains=query) |
            Q(description__icontains=query)
        )

    surveys = surveys.order_by('-last_updated')

    paginator = Paginator(surveys, 10)
    page = paginator.get_page(page_number)
    elided_page_range = paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1)

    return {
        'page': page,
        'elided_page_range': elided_page_range,
        # Return params back so template inputs are populated
        'query': query,
        'state_filter': state_filter,
        'responses_filter': responses_filter,
        'start_date': start_date,
        'end_date': end_date,
        'has_filters': bool(query or state_filter or responses_filter or start_date or end_date),
        # Kept in the links of the pager
        'list_params': {
            'search': query, 'state_filter': state_filter, 'responses_filter': responses_filter,
            'start_date': start_date, 'end_date': end_date,
        },
    }


SPARKLINE_DAYS = 14


def attach_sparklines(surveys):
    """Set ``survey.sparkline``: responses per day over the last two weeks (one query)."""
    surveys = list(surveys)
    today = timezone.localdate()
    first = today - timedelta(days=SPARKLINE_DAYS - 1)
    per_day = {}
    rows = (
        Response.objects.filter(survey__in=surveys, created_at__date__gte=first).order_by()
        .annotate(day=TruncDate("created_at")).values_list("survey_id", "day").annotate(n=Count("id"))
    )
    for survey_id, day, count in rows:
        per_day.setdefault(survey_id, {})[day] = count
    for survey in surveys:
        days = per_day.get(survey.pk, {})
        survey.sparkline = [days.get(first + timedelta(days=i), 0) for i in range(SPARKLINE_DAYS)]
    return surveys


def get_dashboard_stats(user):
    """The figures at the top of the dashboard."""
    surveys = Survey.objects.filter(created_by=user)
    views = surveys.aggregate(n=Sum("view_count"))["n"] or 0
    totals = Response.objects.filter(survey__created_by=user).aggregate(
        n=Count("id"), seconds=Avg("duration_seconds"))
    minutes, seconds = divmod(round(totals["seconds"] or 0), 60)
    return {
        "surveys": surveys.count(),
        "published": surveys.filter(state="published").count(),
        "responses": totals["n"],
        "completion_rate": min(100, round(totals["n"] * 100 / views)) if views else None,
        "avg_time": f"{minutes}:{seconds:02d}" if totals["seconds"] is not None else None,
    }


def get_activity(user):
    """Responses per day over the last two weeks: ``[{"date", "n", "percent"}, ...]``."""
    today = timezone.localdate()
    days = [today - timedelta(days=i) for i in range(SPARKLINE_DAYS - 1, -1, -1)]
    counts = dict(
        Response.objects.filter(survey__created_by=user, created_at__date__gte=days[0]).order_by()
        .annotate(day=TruncDate("created_at")).values_list("day").annotate(n=Count("id"))
    )
    top = max(counts.values(), default=0) or 1
    return [{"date": day, "n": counts.get(day, 0), "percent": round(counts.get(day, 0) * 100 / top)} for day in days]


def get_responses_overview(user):
    """The figures at the top of the responses page."""
    responses = Response.objects.filter(survey__created_by=user)
    today = timezone.localdate()
    week = responses.filter(created_at__date__gt=today - timedelta(days=7)).count()
    before = responses.filter(
        created_at__date__gt=today - timedelta(days=14), created_at__date__lte=today - timedelta(days=7)).count()
    return {
        "total": responses.count(),
        "today": responses.filter(created_at__date=today).count(),
        "week": week,
        "week_change": round((week - before) * 100 / before) if before else None,
        "surveys": responses.values("survey").distinct().count(),
        "latest": responses.select_related("survey").first(),
    }
