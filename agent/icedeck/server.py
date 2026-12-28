"""HTTP and WebSocket front end (PROTOCOL.md sections 1, 2 and 4)."""

import asyncio
import json
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from . import __version__, env, pairpage, security
from .agent import Agent, Connection
from .errors import ApiError
from .network import lan_urls

log = logging.getLogger(__name__)
MAX_BODY = 64 * 1024
AUTH_TIMEOUT = 5.0
SILENCE_TIMEOUT = 30.0

# Explicit, because Windows lets other programs change the registry's MIME types.
_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".json": "application/json", ".map": "application/json",
    ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".png": "image/png",
    ".jpg": "image/jpeg", ".webp": "image/webp", ".ico": "image/x-icon", ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}
_NOT_BUILT = """<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>IceDeck</title>
<body style="background:#070B11;color:#E9F2F8;font:16px sans-serif;padding:48px">
<p>The IceDeck agent is running, but the web app has not been built yet.</p>
<p>Run <code>scripts/setup.ps1</code>, or <code>npm run build</code> in the <code>web</code> folder.</p>"""


def _error(status: int, code: str, message: str, **extra) -> JSONResponse:
    return JSONResponse({"error": code, "message": message, **extra}, status)


class Guard:
    """ASGI middleware: client address, Host and Origin checks before anything else runs."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        client = scope.get("client")
        is_socket = scope["type"] == "websocket"

        if not client or not security.is_local_ip(client[0]):
            if is_socket:
                await receive()
                return await send({"type": "websocket.close", "code": 4403})  # refuses the handshake
            return await _error(403, "forbidden_client", "Only the local network may connect.")(scope, receive, send)

        problem = None
        if not security.host_allowed(headers.get("host")):
            problem = ("forbidden_host", "This address is not one of the PC's own.")
        elif (is_socket or scope["method"] != "GET") and not security.origin_allowed(
            headers.get("origin"), headers.get("host")
        ):
            problem = ("forbidden_origin", "Requests from other sites are not allowed.")
        if problem and is_socket:
            # Browsers only see the close code after a completed handshake.
            await receive()
            await send({"type": "websocket.accept"})
            return await send({"type": "websocket.close", "code": 4403})
        if problem:
            return await _error(403, *problem)(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                message["headers"] = [
                    *message.get("headers", []),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                ]
            await send(message)

        await self.app(scope, receive, send if is_socket else send_with_headers)


async def read_object(request: Request) -> dict:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise ApiError(400, "bad_request", "The request is too large.")
    data = parse_object(body)
    if data is None:
        raise ApiError(400, "bad_request", "The body must be a JSON object.")
    return data


def parse_object(text: str | bytes) -> dict | None:
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def require_loopback(request: Request) -> None:
    if not security.is_loopback_ip(request.client.host) or not security.host_is_loopback_name(
        request.headers.get("host")
    ):
        raise ApiError(403, "loopback_only", "This only works on the PC itself, at http://127.0.0.1.")


def static_file(root: Path, path: str) -> Path | None:
    """A file inside `root`, or None. Never leaves the folder."""
    try:
        root = root.resolve()
        found = (root / path.lstrip("/")).resolve()
        return found if found.is_relative_to(root) and found.is_file() else None
    except (OSError, ValueError):
        return None


def create_app(agent: Agent, web_dir: Path | None = None) -> FastAPI:
    web_root = web_dir or env.web_dir()

    @asynccontextmanager
    async def lifespan(app):
        await agent.start()
        try:
            yield
        finally:
            await agent.stop()

    app = FastAPI(title="IceDeck", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.add_middleware(Guard)

    @app.exception_handler(ApiError)
    async def api_error(request, exc: ApiError):
        return _error(exc.status, exc.code, exc.message, **exc.extra)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc: HTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "bad_request")
        return _error(exc.status_code, code, str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        return _error(500, "failed", "Something went wrong on the PC.")

    def require_device(request: Request) -> dict:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        device = agent.store.device_for_token(token.strip()) if scheme.lower() == "bearer" and token else None
        if device is None:
            raise ApiError(401, "unauthorized", "This device is not paired.")
        agent.store.touch(device)
        return device

    # -- public -------------------------------------------------------------

    @app.get("/api/health")
    async def health():
        return {"name": "icedeck", "version": __version__}

    @app.post("/api/pair")
    async def pair(request: Request):
        body = await read_object(request)
        code, name = body.get("code"), body.get("deviceName")
        if not isinstance(code, str) or len(code) != 6 or not (code.isascii() and code.isdigit()):
            raise ApiError(400, "bad_request", "code must be 6 digits.")
        name = name.strip() if isinstance(name, str) else ""
        if not 1 <= len(name) <= 40 or not name.isprintable():
            raise ApiError(400, "bad_request", "deviceName must be 1 to 40 characters.")
        agent.pairing.redeem(code)
        token = security.new_token()
        device = agent.store.add_device(name, token)
        log.info("paired device %s", device["id"])
        return JSONResponse({"token": token, "deviceId": device["id"]}, headers={"Cache-Control": "no-store"})

    # -- the PC itself --------------------------------------------------------

    @app.get("/pair")
    async def pair_page(request: Request):
        require_loopback(request)
        code, left = agent.pairing.current()
        nonce = secrets.token_urlsafe(16)
        html = pairpage.render(code, left, lan_urls(agent.port), agent.store.public_devices(), nonce)
        return HTMLResponse(html, headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
                "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            ),
        })

    @app.post("/api/pair/code")
    async def pair_code(request: Request):
        require_loopback(request)
        code, left = agent.pairing.new_code()
        return JSONResponse({"code": code, "expiresIn": left, "urls": lan_urls(agent.port)},
                            headers={"Cache-Control": "no-store"})

    @app.get("/api/devices")
    async def devices(request: Request):
        require_loopback(request)
        return {"devices": agent.store.public_devices()}

    # -- paired devices -------------------------------------------------------

    @app.delete("/api/devices/self")
    async def unpair_self(request: Request):
        agent.remove_device(require_device(request)["id"])
        return Response(status_code=204)

    @app.delete("/api/devices/{device_id}")
    async def remove_device(device_id: str, request: Request):
        require_loopback(request)
        if not agent.remove_device(device_id):
            raise ApiError(404, "not_found", "No such device.")
        return Response(status_code=204)

    @app.get("/api/launchers")
    async def get_launchers(request: Request):
        require_device(request)
        return {"launchers": await agent.launchers_ready()}

    @app.put("/api/launchers")
    async def put_launchers(request: Request):
        require_device(request)
        body = await read_object(request)
        return {"launchers": await agent.replace_launchers(body.get("launchers"))}

    @app.get("/api/apps")
    async def get_apps(request: Request):
        require_device(request)
        return {"apps": await agent.apps.get()}

    @app.post("/api/action")
    async def action(request: Request):
        device = require_device(request)
        body = await read_object(request)
        if not isinstance(body.get("name"), str):
            raise ApiError(400, "bad_request", "name must be a string.")
        if not agent.rest_limiter(device["id"]).allow():
            return {"ok": False, "error": "rate_limited", "message": "Too many actions at once"}
        return await agent.actions.run(body["name"], body.get("args"))

    # -- live connection --------------------------------------------------------

    @app.websocket("/ws")
    async def live(ws: WebSocket):
        await ws.accept()
        try:
            first = await asyncio.wait_for(ws.receive_text(), AUTH_TIMEOUT)
        except TimeoutError:
            return await ws.close(4408)
        except KeyError:  # a binary frame
            return await ws.close(4401)
        except WebSocketDisconnect:
            return
        message = parse_object(first)
        token = message.get("token") if message and message.get("type") == "auth" else None
        device = agent.store.device_for_token(token) if isinstance(token, str) else None
        if device is None:
            return await ws.close(4401)
        agent.store.touch(device)

        connection = Connection(ws, device["id"])
        connection.send(await agent.hello(device["id"]))
        agent.connections.add(connection)
        if not agent.store.has_device(device["id"]):  # removed while hello was prepared
            connection.close(4401)
        reader = asyncio.create_task(_read(agent, connection))
        writer = asyncio.create_task(connection.writer())
        try:
            await asyncio.wait((reader, writer), return_when=asyncio.FIRST_COMPLETED)
        finally:
            agent.connections.discard(connection)
            connection.closing = True
            for task in (reader, writer):
                task.cancel()
            await asyncio.gather(reader, writer, return_exceptions=True)

    # -- web app ----------------------------------------------------------------

    @app.api_route("/{path:path}", methods=["GET", "HEAD"])
    async def web(path: str):
        if path in ("api", "ws") or path.startswith("api/"):
            raise ApiError(404, "not_found", "No such address.")
        index = static_file(web_root, "index.html")
        if index is None:
            if path in ("", "index.html"):
                return HTMLResponse(_NOT_BUILT, headers={"Cache-Control": "no-cache"})
            raise ApiError(404, "not_found", "No such address.")
        found = static_file(web_root, path) if path else index
        if found is None:
            if "." in path.rsplit("/", 1)[-1]:
                raise ApiError(404, "not_found", "No such file.")
            found = index  # an address handled inside the web app
        hashed = path.startswith("assets/")  # Vite puts a content hash in these names
        return FileResponse(
            found, media_type=_TYPES.get(found.suffix.lower(), "application/octet-stream"),
            headers={"Cache-Control": "public, max-age=31536000, immutable" if hashed and found != index else "no-cache"},
        )

    return app


async def _read(agent: Agent, connection: Connection) -> None:
    while True:
        try:
            event = await asyncio.wait_for(connection.socket.receive(), SILENCE_TIMEOUT)
        except TimeoutError:
            connection.close(1001)
            await asyncio.sleep(10)  # the writer sends the close and ends the connection
            return
        if event["type"] == "websocket.disconnect":
            return
        if connection.closing:
            continue
        message = parse_object(event.get("text") or "")
        kind = message.get("type") if message else None
        if kind == "ping":
            connection.send({"type": "pong"})
        elif kind == "action":
            ident = message.get("id")
            if not isinstance(ident, str) or len(ident) > 40:
                result = {"ok": False, "error": "bad_args", "message": "id must be a string of at most 40 characters"}
                ident = ident[:40] if isinstance(ident, str) else ""
            elif not connection.limiter.allow():
                result = {"ok": False, "error": "rate_limited", "message": "Too many actions at once"}
            else:
                result = await agent.actions.run(message.get("name"), message.get("args"))
            connection.send({"type": "result", "id": ident, **result})
