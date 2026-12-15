import json

from django.http import JsonResponse


MAX_JSON_BYTES = 16 * 1024


def error_response(code, message, *, status, fields=None):
    error = {"code": code, "message": message}
    if fields is not None:
        error["fields"] = fields
    return JsonResponse({"error": error}, status=status)


def read_json(request):
    if request.content_type != "application/json":
        return None, error_response(
            "unsupported_media_type", "Send application/json.", status=415
        )

    body = request.read(MAX_JSON_BYTES + 1)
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
