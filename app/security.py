"""Who may use the site. There is no login.
- On this computer only, unless hosted on Render or CHAKRAVYUH_PUBLIC=1.
- Bank feed (POST /api/transactions): other computers need CHAKRAVYUH_KEY on a local install."""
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

    # a hosted link (Render) is open to everyone who has it; there is no login
    if os.getenv("CHAKRAVYUH_PUBLIC") == "1" or os.getenv("RENDER"):
        return None
    # checking the Host name stops other websites from reaching us through DNS tricks
    if local and (urlsplit("//" + host).hostname or "") in LOCAL_NAMES:
        return None
    return PlainTextResponse("Only this computer may open the site. Set CHAKRAVYUH_PUBLIC=1 to allow others.", 403)
