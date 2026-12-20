import json
from functools import wraps

from django import forms
from django.core.paginator import EmptyPage, Paginator
from django.http import JsonResponse
from django.views.decorators.cache import never_cache


MAX_JSON_BYTES = 16 * 1024


def error_response(code, message, *, status, fields=None):
    error = {"code": code, "message": message}
    if fields is not None:
        error["fields"] = fields
    return JsonResponse({"error": error}, status=status)


def read_json(request, *, allow_empty=False):
    if request.content_type != "application/json":
        if allow_empty and not request.read(1):
            return {}, None
        return None, error_response(
            "unsupported_media_type", "Send application/json.", status=415
        )

    body = request.read(MAX_JSON_BYTES + 1)
    if allow_empty and not body:
        return {}, None
    if len(body) > MAX_JSON_BYTES:
        return None, error_response(
            "payload_too_large", "JSON request bodies may be at most 16 KiB.", status=413
        )

    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        return None, error_response(
            "invalid_json", "Send a valid JSON object.", status=400
        )
    return data, None



def api_methods(*methods):
    def decorate(view):
        @never_cache
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method not in methods:
                response = error_response(
                    "method_not_allowed", "HTTP method not allowed.", status=405
                )
                response.headers["Allow"] = ", ".join(methods)
                return response
            return view(request, *args, **kwargs)

        return wrapped

    return decorate


def validation_error(fields):
    return error_response(
        "validation_error", "Check the submitted fields.", status=400, fields=fields
    )


def validate_form(form):
    if form.is_valid():
        return form.cleaned_data, None
    return None, validation_error({
        field: [item["message"] for item in messages]
        for field, messages in form.errors.get_json_data().items()
    })


def form_data(request, form_class, *, allow_empty=False):
    data, error = read_json(request, allow_empty=allow_empty)
    if error is not None:
        return None, error
    form = form_class(data)
    errors = {
        field: ["Unexpected field."]
        for field in sorted(data.keys() - form.fields.keys())
    }
    errors.update({
        field: ["Expected a string."]
        for field in sorted(form.fields.keys() & data.keys())
        if isinstance(form.fields[field], forms.CharField) and not isinstance(data[field], str)
    })
    if errors:
        return None, validation_error(errors)
    return validate_form(form)


def paginate(request, queryset, serializer, *, whole_page=False):
    """Answer with one page. With whole_page the serializer gets all items at once, so that it
    can load related data for them together.
    """
    errors = {}
    values = {}
    for name, default, limit in (("page", 1, None), ("page_size", 20, 100)):
        try:
            value = int(request.GET.get(name, default))
            if value < 1 or (limit is not None and value > limit):
                raise ValueError
            values[name] = value
        except (TypeError, ValueError):
            errors[name] = [
                "Enter an integer from 1 to 100." if limit else "Enter a positive integer."
            ]
    if errors:
        return validation_error(errors)

    paginator = Paginator(queryset, values["page_size"])
    try:
        page = paginator.page(values["page"])
    except EmptyPage:
        return validation_error({"page": ["That page does not exist."]})
    items = list(page)
    return JsonResponse({
        "count": paginator.count,
        "page": page.number,
        "page_size": paginator.per_page,
        "results": serializer(items) if whole_page else [serializer(item) for item in items],
    })
