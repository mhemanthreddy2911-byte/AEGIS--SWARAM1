"""Vercel Python serverless entrypoint: mounts the FastAPI backend at /api/*.

Vercel rewrites /api/<rest> -> /api/index.py?__path=<rest>; we restore the real
ASGI path before handing off to FastAPI (routes are defined as /api/...).
"""
import os
import sys
from urllib.parse import parse_qs, parse_qsl, urlencode

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

from app.main import app as _fastapi_app  # noqa: E402


class _PathFix:
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope.get("type") in ("http", "websocket"):
            qs = parse_qs(scope.get("query_string", b"").decode("utf-8", "ignore"))
            restored = qs.get("__path", [None])[0]
            if restored:
                scope = dict(scope)
                scope["path"] = "/api/" + restored.lstrip("/")
                rest = parse_qsl(scope.get("query_string", b"").decode("utf-8", "ignore"), keep_blank_values=True)
                scope["query_string"] = urlencode([(k, v) for k, v in rest if k != "__path"]).encode()
        await self.inner(scope, receive, send)


app = _PathFix(_fastapi_app)
