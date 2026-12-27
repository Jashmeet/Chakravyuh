"""Who may use the site.
- No CHAKRAVYUH_PASSWORD: only this computer can open it.
- With CHAKRAVYUH_PASSWORD: everyone must sign in (any user name).
- Bank feed (POST /api/transactions): other computers need CHAKRAVYUH_KEY."""
import base64
import hmac
import os
from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse

LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


def refuse(request):
    """Returns an error response, or None if the request is allowed."""
    host = request.headers.get("host", "")
    local = bool(request.client) and request.client.host in ("127.0.0.1", "::1")
    # a page on another website must not be able to press our buttons
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != host:
        return PlainTextResponse("Request from another website was blocked", 403)

    if request.url.path == "/api/transactions" and request.method == "POST":
        key = os.getenv("CHAKRAVYUH_KEY", "")
        if key:
            return None if same(request.headers.get("x-api-key", ""), key) else PlainTextResponse("Wrong API key", 401)
        return None if local else PlainTextResponse("Set CHAKRAVYUH_KEY to accept payments from other computers", 403)

    password = os.getenv("CHAKRAVYUH_PASSWORD", "")
    if password:
        try:
            kind, value = request.headers.get("authorization", "").split(" ", 1)
            given = base64.b64decode(value).decode().split(":", 1)[1]
            if kind.lower() == "basic" and same(given, password):
                return None
        except (ValueError, IndexError):
            pass
        return PlainTextResponse("Sign in required", 401, {"WWW-Authenticate": 'Basic realm="Chakravyuh"'})
    # checking the Host name stops other websites from reaching us through DNS tricks
    if local and (urlsplit("//" + host).hostname or "") in LOCAL_NAMES:
        return None
    return PlainTextResponse("Only this computer may open the site. Set CHAKRAVYUH_PASSWORD to allow others.", 403)
