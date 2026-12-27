"""Who may use the site.
- No CHAKRAVYUH_PASSWORD: only this computer can open it.
- With CHAKRAVYUH_PASSWORD: everyone must sign in (any user name).
- Bank feed (POST /api/transactions): other computers need CHAKRAVYUH_KEY."""
import base64
import hmac
import os
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse

LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


HITS = defaultdict(deque)


def too_many(key, limit):
    """True if this key was already used `limit` times in the last minute."""
    now = time.time()
    if len(HITS) > 5000:
        HITS.clear()
    q = HITS[key]
    while q and now - q[0] > 60:
        q.popleft()
    q.append(now)
    return len(q) > limit


def refuse(request):
    """Returns an error response, or None if the request is allowed."""
    host = request.headers.get("host", "")
    hosted = bool(os.getenv("VERCEL"))
    public = hosted or os.getenv("CHAKRAVYUH_PUBLIC") == "1"
    ip = (request.headers.get("x-real-ip") if hosted else None) or (request.client.host if request.client else "?")
    path = request.url.path
    if request.method == "POST" and path not in ("/api/sim", "/api/transactions"):
        upload = path == "/api/upload"
        if too_many((ip, upload), 5 if upload else 30):
            return PlainTextResponse("Too many requests. Wait a minute.", 429)
    local = not public and bool(request.client) and request.client.host in ("127.0.0.1", "::1")
    # a page on another website must not be able to press our buttons
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != host:
        return PlainTextResponse("Request from another website was blocked", 403)

    if request.url.path == "/api/transactions" and request.method == "POST":
        key = os.getenv("CHAKRAVYUH_KEY", "")
        if key:
            if same(request.headers.get("x-api-key", ""), key):
                return None
            if too_many((ip, "key"), 10):
                return PlainTextResponse("Too many attempts", 429)
            return PlainTextResponse("Wrong API key", 401)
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
        if request.headers.get("authorization") and too_many((ip, "login"), 10):
            return PlainTextResponse("Too many attempts. Wait a minute.", 429)
        return PlainTextResponse("Sign in required", 401, {"WWW-Authenticate": 'Basic realm="Chakravyuh"'})
    if public:  # open demo with synthetic data
        return None
    # checking the Host name stops other websites from reaching us through DNS tricks
    if local and (urlsplit("//" + host).hostname or "") in LOCAL_NAMES:
        return None
    return PlainTextResponse("Only this computer may open the site. Set CHAKRAVYUH_PASSWORD to allow others.", 403)
