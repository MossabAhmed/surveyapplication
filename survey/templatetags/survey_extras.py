from django import template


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
