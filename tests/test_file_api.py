import os
from pathlib import Path
from unittest.mock import MagicMock

os.environ["FLINT_MOCK_HAL"] = "1"

import pytest  # noqa: E402
import aiohttp  # noqa: E402

from flint.web.file_api import make_file_app, _safe_path  # noqa: E402


# ── _safe_path ──

def test_safe_path_absolute():
    p = _safe_path("/tmp")
    assert p == Path("/tmp")

def test_safe_path_resolves_dotdot():
    p = _safe_path("/tmp/../etc")
    assert p == Path("/etc")

def test_safe_path_null_byte_rejected():
    assert _safe_path("/tmp/foo\x00bar") is None

def test_safe_path_relative_rejected():
    assert _safe_path("relative/path") is None


# ── Listing ──

@pytest.fixture
def tmp_dir(tmp_path):
    (tmp_path / "subdir").mkdir()
    (tmp_path / "file.txt").write_text("hello")
    return tmp_path


@pytest.fixture
async def client(tmp_dir, aiohttp_client):
    app = make_file_app()
    return await aiohttp_client(app)


@pytest.mark.asyncio
async def test_list_returns_entries(client, tmp_dir):
    resp = await client.get(f"/api/files?path={tmp_dir}")
    assert resp.status == 200
    data = await resp.json()
    names = [e["name"] for e in data]
    assert "subdir" in names
    assert "file.txt" in names


@pytest.mark.asyncio
async def test_list_dirs_before_files(client, tmp_dir):
    resp = await client.get(f"/api/files?path={tmp_dir}")
    data = await resp.json()
    entries = [e for e in data if e["name"] != ".."]
    dir_indices = [i for i, e in enumerate(entries) if e["is_dir"]]
    file_indices = [i for i, e in enumerate(entries) if not e["is_dir"]]
    assert max(dir_indices) < min(file_indices)


@pytest.mark.asyncio
async def test_list_includes_dotdot_unless_root(client):
    resp = await client.get("/api/files?path=/")
    data = await resp.json()
    names = [e["name"] for e in data]
    assert ".." not in names


@pytest.mark.asyncio
async def test_list_includes_dotdot_in_subdir(client, tmp_dir):
    resp = await client.get(f"/api/files?path={tmp_dir}/subdir")
    data = await resp.json()
    names = [e["name"] for e in data]
    assert ".." in names


@pytest.mark.asyncio
async def test_list_missing_path_returns_400(client):
    resp = await client.get("/api/files")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_list_nonexistent_dir_returns_404(client):
    resp = await client.get("/api/files?path=/nonexistent_dir_that_does_not_exist")
    assert resp.status == 404


# ── Download ──

@pytest.mark.asyncio
async def test_download_file(client, tmp_dir):
    resp = await client.get(f"/api/files/download?path={tmp_dir}/file.txt")
    assert resp.status == 200
    assert await resp.text() == "hello"
    cd = resp.headers.get("Content-Disposition", "")
    assert "file.txt" in cd


@pytest.mark.asyncio
async def test_download_directory_returns_400(client, tmp_dir):
    resp = await client.get(f"/api/files/download?path={tmp_dir}/subdir")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_download_missing_file_returns_404(client):
    resp = await client.get("/api/files/download?path=/no_such_file_xyz.txt")
    assert resp.status == 404


# ── Delete ──

@pytest.mark.asyncio
async def test_delete_file(client, tmp_dir):
    (tmp_dir / "todelete.txt").write_text("bye")
    resp = await client.delete(f"/api/files?path={tmp_dir}/todelete.txt")
    assert resp.status == 200
    assert not (tmp_dir / "todelete.txt").exists()


@pytest.mark.asyncio
async def test_delete_empty_dir(client, tmp_dir):
    (tmp_dir / "emptydir").mkdir()
    resp = await client.delete(f"/api/files?path={tmp_dir}/emptydir")
    assert resp.status == 200
    assert not (tmp_dir / "emptydir").exists()


@pytest.mark.asyncio
async def test_delete_nonempty_dir_returns_400(client, tmp_dir):
    (tmp_dir / "subdir" / "file").write_text("x")
    resp = await client.delete(f"/api/files?path={tmp_dir}/subdir")
    assert resp.status == 400
    data = await resp.json()
    assert "not empty" in data["error"].lower()


@pytest.mark.asyncio
async def test_delete_missing_returns_404(client):
    resp = await client.delete("/api/files?path=/no_such_thing_xyz")
    assert resp.status == 404


# ── Rename ──

@pytest.mark.asyncio
async def test_rename_file(client, tmp_dir):
    (tmp_dir / "old.txt").write_text("data")
    resp = await client.post("/api/files/rename", json={
        "from": str(tmp_dir / "old.txt"),
        "to": "new.txt",
    })
    assert resp.status == 200
    assert (tmp_dir / "new.txt").exists()
    assert not (tmp_dir / "old.txt").exists()


@pytest.mark.asyncio
async def test_rename_rejects_slash_in_name(client, tmp_dir):
    (tmp_dir / "old.txt").write_text("data")
    resp = await client.post("/api/files/rename", json={
        "from": str(tmp_dir / "old.txt"),
        "to": "sub/dir.txt",
    })
    assert resp.status == 400


@pytest.mark.asyncio
async def test_rename_rejects_empty_name(client, tmp_dir):
    (tmp_dir / "old.txt").write_text("data")
    resp = await client.post("/api/files/rename", json={
        "from": str(tmp_dir / "old.txt"),
        "to": "",
    })
    assert resp.status == 400


@pytest.mark.asyncio
async def test_rename_missing_source_returns_404(client, tmp_dir):
    resp = await client.post("/api/files/rename", json={
        "from": str(tmp_dir / "ghost.txt"),
        "to": "other.txt",
    })
    assert resp.status == 404


# ── Mkdir ──

@pytest.mark.asyncio
async def test_mkdir(client, tmp_dir):
    resp = await client.post("/api/files/mkdir", json={
        "path": str(tmp_dir),
        "name": "newdir",
    })
    assert resp.status == 200
    assert (tmp_dir / "newdir").is_dir()


@pytest.mark.asyncio
async def test_mkdir_rejects_slash_in_name(client, tmp_dir):
    resp = await client.post("/api/files/mkdir", json={
        "path": str(tmp_dir),
        "name": "a/b",
    })
    assert resp.status == 400


@pytest.mark.asyncio
async def test_mkdir_duplicate_returns_400(client, tmp_dir):
    resp = await client.post("/api/files/mkdir", json={
        "path": str(tmp_dir),
        "name": "subdir",
    })
    assert resp.status == 400


# ── Upload ──

@pytest.mark.asyncio
async def test_upload_file(client, tmp_dir):
    data = aiohttp.FormData()
    data.add_field("file", b"file content here", filename="upload.txt",
                   content_type="text/plain")
    resp = await client.post(f"/api/files/upload?path={tmp_dir}", data=data)
    assert resp.status == 200
    assert (tmp_dir / "upload.txt").read_text() == "file content here"


@pytest.mark.asyncio
async def test_upload_multiple_files(client, tmp_dir):
    data = aiohttp.FormData()
    data.add_field("file", b"aaa", filename="a.txt", content_type="text/plain")
    data.add_field("file", b"bbb", filename="b.txt", content_type="text/plain")
    resp = await client.post(f"/api/files/upload?path={tmp_dir}", data=data)
    assert resp.status == 200
    assert (tmp_dir / "a.txt").read_bytes() == b"aaa"
    assert (tmp_dir / "b.txt").read_bytes() == b"bbb"


@pytest.mark.asyncio
async def test_upload_to_nonexistent_dir_returns_404(client):
    data = aiohttp.FormData()
    data.add_field("file", b"x", filename="x.txt", content_type="text/plain")
    resp = await client.post("/api/files/upload?path=/no_such_dir_xyz", data=data)
    assert resp.status == 404


# ── Auth middleware ──

def _make_auth_manager(valid_token: str = "good-token"):
    auth = MagicMock()
    auth.verify_token.side_effect = lambda t: t == valid_token
    return auth


@pytest.fixture
async def authed_client(tmp_dir, aiohttp_client):
    app = make_file_app(auth_manager=_make_auth_manager())
    return await aiohttp_client(app)


@pytest.mark.asyncio
async def test_file_api_rejects_unauthenticated_request(authed_client, tmp_dir):
    resp = await authed_client.get(f"/api/files?path={tmp_dir}")
    assert resp.status == 401


@pytest.mark.asyncio
async def test_file_api_rejects_wrong_token(authed_client, tmp_dir):
    resp = await authed_client.get(
        f"/api/files?path={tmp_dir}",
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert resp.status == 401


@pytest.mark.asyncio
async def test_file_api_accepts_valid_bearer_token(authed_client, tmp_dir):
    resp = await authed_client.get(
        f"/api/files?path={tmp_dir}",
        headers={"Authorization": "Bearer good-token"},
    )
    assert resp.status == 200


@pytest.mark.asyncio
async def test_file_api_accepts_valid_session_cookie(authed_client, tmp_dir):
    resp = await authed_client.get(
        f"/api/files?path={tmp_dir}",
        headers={"Cookie": "session=good-token"},
    )
    assert resp.status == 200


@pytest.mark.asyncio
async def test_auth_routes_bypass_middleware(authed_client):
    resp = await authed_client.post(
        "/api/auth/login",
        json={"username": "x", "password": "y"},
    )
    # No auth routes registered — 404 is expected, but NOT 401
    assert resp.status != 401


@pytest.mark.asyncio
async def test_options_preflight_bypasses_auth(authed_client, tmp_dir):
    resp = await authed_client.options(f"/api/files?path={tmp_dir}")
    assert resp.status == 204
