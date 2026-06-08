import os
os.environ["FLINT_MOCK_HAL"] = "1"

import json
import tempfile
from pathlib import Path
import pytest
import aiohttp
import aiohttp.web as web

from flint.web.file_api import make_file_app, _safe_path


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
