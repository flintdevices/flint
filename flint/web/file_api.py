from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import aiohttp.web as web

if TYPE_CHECKING:
    from flint.web.auth import AuthManager


def _safe_path(raw: str) -> Optional[Path]:
    if "\x00" in raw:
        return None
    if not raw.startswith("/"):
        return None
    return Path(raw).resolve()


def _entry_json(p: Path) -> dict:
    try:
        st = p.stat()
        size = st.st_size
        mtime = int(st.st_mtime)
    except OSError:
        size = 0
        mtime = 0
    return {
        "name": p.name,
        "is_dir": p.is_dir(),
        "size": size,
        "mtime": mtime,
    }


async def handle_list(request: web.Request) -> web.Response:
    raw = request.rel_url.query.get("path", "")
    if not raw:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "path required"}).encode())
    p = _safe_path(raw)
    if p is None:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid path"}).encode())
    if not p.exists():
        return web.Response(status=404, content_type="application/json",
                            body=json.dumps({"error": "not found"}).encode())
    if not p.is_dir():
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "not a directory"}).encode())
    try:
        children = sorted(p.iterdir(), key=lambda c: c.name.lower())
    except PermissionError as exc:
        return web.Response(status=403, content_type="application/json",
                            body=json.dumps({"error": str(exc)}).encode())
    dirs = [_entry_json(c) for c in children if c.is_dir()]
    files = [_entry_json(c) for c in children if c.is_file()]
    entries = dirs + files
    if p != Path("/"):
        dotdot = {"name": "..", "is_dir": True, "size": 0, "mtime": 0}
        entries = [dotdot] + entries
    return web.Response(status=200, content_type="application/json",
                        body=json.dumps(entries).encode())


async def handle_download(request: web.Request) -> web.Response:
    raw = request.rel_url.query.get("path", "")
    if not raw:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "path required"}).encode())
    p = _safe_path(raw)
    if p is None:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid path"}).encode())
    if not p.exists():
        return web.Response(status=404, content_type="application/json",
                            body=json.dumps({"error": "not found"}).encode())
    if not p.is_file():
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "not a file"}).encode())
    try:
        data = p.read_bytes()
    except PermissionError as exc:
        return web.Response(status=403, content_type="application/json",
                            body=json.dumps({"error": str(exc)}).encode())
    return web.Response(
        status=200,
        headers={"Content-Disposition": f'attachment; filename="{p.name}"'},
        content_type="application/octet-stream",
        body=data,
    )


async def handle_delete(request: web.Request) -> web.Response:
    raw = request.rel_url.query.get("path", "")
    if not raw:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "path required"}).encode())
    p = _safe_path(raw)
    if p is None:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid path"}).encode())
    if not p.exists():
        return web.Response(status=404, content_type="application/json",
                            body=json.dumps({"error": "not found"}).encode())
    try:
        if p.is_dir():
            p.rmdir()
        else:
            p.unlink()
    except OSError as exc:
        msg = str(exc)
        if "not empty" in msg.lower() or getattr(exc, "errno", 0) == 39:
            return web.Response(status=400, content_type="application/json",
                                body=json.dumps({"error": "Directory not empty"}).encode())
        return web.Response(status=500, content_type="application/json",
                            body=json.dumps({"error": msg}).encode())
    return web.Response(status=200, content_type="application/json",
                        body=json.dumps({"ok": True}).encode())


async def handle_rename(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid JSON"}).encode())
    from_raw = body.get("from", "")
    to_name = body.get("to", "")
    if not from_raw or not to_name:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "from and to required"}).encode())
    if "/" in to_name or "\x00" in to_name:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid name"}).encode())
    src = _safe_path(from_raw)
    if src is None:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid path"}).encode())
    if not src.exists():
        return web.Response(status=404, content_type="application/json",
                            body=json.dumps({"error": "not found"}).encode())
    dest = src.parent / to_name
    try:
        src.rename(dest)
    except OSError as exc:
        return web.Response(status=500, content_type="application/json",
                            body=json.dumps({"error": str(exc)}).encode())
    return web.Response(status=200, content_type="application/json",
                        body=json.dumps({"ok": True}).encode())


async def handle_mkdir(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid JSON"}).encode())
    path_raw = body.get("path", "")
    name = body.get("name", "")
    if not path_raw or not name:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "path and name required"}).encode())
    if "/" in name or "\x00" in name:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid name"}).encode())
    parent = _safe_path(path_raw)
    if parent is None:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid path"}).encode())
    new_dir = parent / name
    try:
        new_dir.mkdir()
    except FileExistsError:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "already exists"}).encode())
    except OSError as exc:
        return web.Response(status=500, content_type="application/json",
                            body=json.dumps({"error": str(exc)}).encode())
    return web.Response(status=200, content_type="application/json",
                        body=json.dumps({"ok": True}).encode())


async def handle_upload(request: web.Request) -> web.Response:
    raw = request.rel_url.query.get("path", "")
    if not raw:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "path required"}).encode())
    dest_dir = _safe_path(raw)
    if dest_dir is None:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "invalid path"}).encode())
    if not dest_dir.exists() or not dest_dir.is_dir():
        return web.Response(status=404, content_type="application/json",
                            body=json.dumps({"error": "directory not found"}).encode())
    try:
        reader = await request.multipart()
    except Exception:
        return web.Response(status=400, content_type="application/json",
                            body=json.dumps({"error": "multipart required"}).encode())
    uploaded = []
    async for part in reader:
        filename = part.filename  # type: ignore[union-attr]
        if not filename:
            continue
        if "/" in filename or "\x00" in filename:
            return web.Response(status=400, content_type="application/json",
                                body=json.dumps({"error": "invalid filename"}).encode())
        dest_file = dest_dir / filename
        tmp_fd, tmp_path = tempfile.mkstemp(dir=dest_dir)
        try:
            with os.fdopen(tmp_fd, "wb") as f:
                while True:
                    chunk = await part.read_chunk(65536)  # type: ignore[union-attr]
                    if not chunk:
                        break
                    f.write(chunk)
            os.replace(tmp_path, dest_file)
            uploaded.append(filename)
        except Exception as exc:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            return web.Response(status=500, content_type="application/json",
                                body=json.dumps({"error": str(exc)}).encode())
    return web.Response(status=200, content_type="application/json",
                        body=json.dumps({"ok": True, "uploaded": uploaded}).encode())


def _extract_token(request: web.Request) -> Optional[str]:
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    cookie = request.headers.get("Cookie", "")
    for part in cookie.split(";"):
        part = part.strip()
        if part.startswith("session="):
            return part[8:]
    qs_token = request.rel_url.query.get("token", "")
    if qs_token:
        return qs_token
    return None


def _make_auth_mw(auth_manager: "AuthManager"):
    @web.middleware
    async def _auth_mw(request: web.Request, handler):
        if request.path.startswith("/api/auth/"):
            return await handler(request)
        token = _extract_token(request)
        if not token or not auth_manager.verify_token(token):
            return web.Response(
                status=401,
                content_type="application/json",
                body=json.dumps({"error": "unauthorized"}).encode(),
            )
        return await handler(request)
    return _auth_mw


@web.middleware
async def _cors_mw(request: web.Request, handler):
    """Allow the login page / app (served on the public WS port) to call this
    aiohttp app, which lives on a different port — i.e. a different origin.

    Without this, browsers block the cross-origin auth POST and file-API fetch,
    and a JSON POST preflight (OPTIONS) gets a 405 instead of 204.
    """
    if request.method == "OPTIONS":
        resp: web.StreamResponse = web.Response(status=204)
    else:
        try:
            resp = await handler(request)
        except web.HTTPException as exc:
            resp = exc
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    return resp


def make_file_app(auth_manager: "Optional[AuthManager]" = None) -> web.Application:
    middlewares: list = [_cors_mw]
    if auth_manager is not None:
        middlewares.append(_make_auth_mw(auth_manager))
    app = web.Application(client_max_size=100 * 1024 * 1024, middlewares=middlewares)  # 100 MB
    app.router.add_get("/api/files", handle_list)
    app.router.add_get("/api/files/download", handle_download)
    app.router.add_delete("/api/files", handle_delete)
    app.router.add_post("/api/files/rename", handle_rename)
    app.router.add_post("/api/files/mkdir", handle_mkdir)
    app.router.add_post("/api/files/upload", handle_upload)
    return app
