"""The web UI's server: a FastAPI app on 127.0.0.1 (the `ca_gold_pan ui` command).

Security (vibes/000003_scanner-plan.md, "M5 in detail", 2): the API writes marks and starts
processes, and any web page the user visits could send requests to localhost. So:

- the server listens on 127.0.0.1 only;
- every server start makes a random session token; the URL the command opens carries it
  (`?token=...`), the server then sets it as a cookie (`SameSite=Strict`, `HttpOnly`) and
  redirects to the URL without it; every request for data (the API, its docs, the self
  test) needs the cookie (other sites' requests don't carry a `SameSite=Strict` cookie);
- the page shell (`GET /` and `/static/...`: code, no data) is served without the cookie,
  since a link from another site or a file (e.g. a `report tags` page) is a cross-site
  navigation that doesn't carry it either; the page's own API requests are same-site and
  do. The shell may not be framed (`frame-ancestors 'none'`), and a frame's requests would
  be cross-site anyway;
- the `Host` header must name this server (against DNS rebinding); no CORS headers.
"""

from __future__ import annotations

import hmac
import secrets
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from ca_gold_pan.store import data_dir
from ca_gold_pan.ui import api

STATIC_DIR = Path(__file__).resolve().parent / "static"
COOKIE = "ca_gold_pan_token"


def create_app(token: str, allowed_hosts: list[str], root: Path | None = None,
               selftest: bool = False) -> FastAPI:
    app = FastAPI(title="ca_gold_pan", docs_url="/docs", redoc_url=None)
    app.state.data = api.Data(Path(root) if root is not None else data_dir())
    app.state.selftest = selftest
    app.state.selftest_reports = []

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.headers.get("host", "") not in allowed_hosts:
            return PlainTextResponse("Unknown host", status_code=403)
        given = request.query_params.get("token")
        if given is not None:
            if not hmac.compare_digest(given, token):
                return PlainTextResponse("Wrong token", status_code=403)
            query = urllib.parse.urlencode(
                [(k, v) for k, v in request.query_params.multi_items() if k != "token"])
            response = RedirectResponse(request.url.path + (f"?{query}" if query else ""),
                                        status_code=303)
            response.set_cookie(COOKIE, token, httponly=True, samesite="strict")
            return response
        path = request.url.path
        shell = request.method in ("GET", "HEAD") and (path == "/" or path.startswith("/static/"))
        if not shell and not hmac.compare_digest(request.cookies.get(COOKIE, ""), token):
            return PlainTextResponse(
                "Not authorized: open the URL that `ca_gold_pan ui` printed (each server "
                "start has a new token).", status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        return response

    @app.exception_handler(ValueError)
    @app.exception_handler(KeyError)
    @app.exception_handler(FileNotFoundError)
    async def bad_request(request: Request, e: Exception):
        message = e.args[0] if isinstance(e, KeyError) and e.args else str(e)
        return JSONResponse({"error": str(message)}, status_code=400)

    app.include_router(api.router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/selftest.html", include_in_schema=False)
    def selftest_page():
        return FileResponse(STATIC_DIR / "selftest.html")

    return app


def hosts(port: int) -> list[str]:
    return [f"127.0.0.1:{port}", f"localhost:{port}"]


def serve(port: int, open_browser: bool = True, root: Path | None = None) -> int:
    import uvicorn
    token = secrets.token_urlsafe(24)
    app = create_app(token, hosts(port), root)
    url = f"http://127.0.0.1:{port}/?token={token}"
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)

    def announce():
        while not server.started and not server.should_exit:
            threading.Event().wait(0.05)
        if server.started:
            print(f"ca_gold_pan ui: {url}\n(Ctrl+C stops the server)", file=sys.stderr)
            if open_browser:
                webbrowser.open(url)

    threading.Thread(target=announce, daemon=True).start()
    server.run()
    if not server.started:
        raise ValueError(f"Could not start the server on 127.0.0.1:{port} (port in use? "
                         "give --port)")
    return 0
