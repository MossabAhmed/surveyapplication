import json

from django.contrib.messages import get_messages


class HtmxMessagesMiddleware:
    """
    Deliver Django messages with htmx answers.

    Otherwise they would wait for the next full page and show up out of context.
    The browser side is the ``notify`` listener of script.js.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.headers.get("HX-Request") != "true" or not 200 <= response.status_code < 300:
            return response
        messages = [{"text": str(m), "type": m.level_tag} for m in get_messages(request)]
        if messages:
            events = json.loads(response.get("HX-Trigger") or "{}")
            response["HX-Trigger"] = json.dumps({**events, "notify": {"messages": messages}})
        return response
