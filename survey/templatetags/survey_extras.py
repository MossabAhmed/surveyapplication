from urllib.parse import urlencode

from django import template
from django.urls import reverse
from django.utils.html import format_html


register = template.Library()

@register.filter
def get_surveys(value):
    """
        Returns the correct list of surveys whether the input is a Paginator page
        or a plain list/queryset.
    """
    # If it's a paginator page object 
    # like page.object_list
    if hasattr(value, "object_list"):
        """
        If the value has an attribute 'object_list', it's likely a Paginator page.
        We return that list of objects.
        """
        return value.object_list
    # If it's already a list or queryset
    return value

@register.filter()
def get_range(min_val, max_val):
    """
    Returns a range of numbers from min to max.
    Usage: {% for i in 1|get_range:5 %}
    """
    try:
        min_val = int(min_val)
        max_val = int(max_val)
        return range(min_val, max_val + 1)
    except (ValueError, TypeError):
        return []

@register.filter
def question_spec(question_type):
    """The QuestionTypeSpec (name, icon, key) behind a form's ``question_type`` value."""
    from survey.question_registry import resolve_question_type
    return resolve_question_type(question_type)


@register.filter
def split_words(value):
    return value.split()


@register.inclusion_tag('partials/sparkline.html')
def sparkline(values):
    """A tiny line chart of a list of numbers (nothing when they are all zero)."""
    top = max(values, default=0)
    if not top:
        return {}
    step = 80 / (len(values) - 1)
    points = [f"{i * step:.1f},{22 - value * 20 / top:.1f}" for i, value in enumerate(values)]
    return {'points': ' '.join(points), 'total': sum(values), 'days': len(values)}



TONES = ("teal", "coral", "violet", "sun", "sky", "rose")


@register.filter
def tone(number):
    """A colour class that stays with the object: ``{{ survey.pk|tone }}``."""
    return f"tone-{TONES[int(number or 0) % len(TONES)]}"


@register.simple_tag(takes_context=True)
def live_attributes(context, survey=None):
    """On the part of a page to redraw when responses arrive (see script.js)."""
    uuid = survey.uuid if survey else ""
    url = reverse("live") + (f"?survey={uuid}" if uuid else "")
    return format_html('data-live="{}" data-version="{}"', url, context["request"].live_version)


@register.inclusion_tag('partials/pager.html', takes_context=True)
def pager(context, target, unit, url_name=""):
    """
    The page numbers below a list, the same everywhere. The view gives ``page``,
    ``elided_page_range`` and ``list_params`` (the filters to keep in the links).
    With ``url_name`` the number is part of the address, otherwise it is ``?page=``.
    """
    page, params = context['page'], {k: v for k, v in context['list_params'].items() if v}

    def link(number):
        if url_name:
            query = urlencode(params)
            return reverse(url_name, args=[number]) + (f"?{query}" if query else "")
        return "?" + urlencode({**params, "page": number})

    return {
        'page': page, 'target': target, 'unit': unit,
        'swap': 'innerHTML' if target == '#survey-list' else 'outerHTML',
        'previous': link(page.previous_page_number()) if page.has_previous() else "",
        'next': link(page.next_page_number()) if page.has_next() else "",
        'links': [
            {'number': n, 'url': None if n == page.paginator.ELLIPSIS else link(n)}
            for n in context['elided_page_range']],
    }
