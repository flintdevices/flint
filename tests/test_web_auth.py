import os
import time

os.environ["FLINT_MOCK_HAL"] = "1"

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
import aiohttp  # noqa: E402
from flint.hal.factory import get_hal  # noqa: E402
from flint.web.auth import AuthManager, RateLimitError  # noqa: E402
from flint.web.server import FlintWebServer  # noqa: E402
from flint.input.remote_input import RemoteInput  # noqa: E402
from flint.core.registry import Registry  # noqa: E402


@pytest.fixture
def hal():
    return get_hal()


@pytest.fixture
def auth(hal):
    return AuthManager(hal)


def test_not_configured_initially(auth):
    assert auth.is_configured() is False


def test_set_credential_marks_configured(auth):
    auth.set_credential("admin", "secret")
    assert auth.is_configured() is True


def test_verify_credential_returns_token_on_success(auth):
    auth.set_credential("admin", "secret")
    token = auth.verify_credential("127.0.0.1", "admin", "secret")
    assert token is not None
    assert len(token) == 64  # 32-byte hex


def test_verify_credential_returns_none_on_wrong_password(auth):
    auth.set_credential("admin", "secret")
    result = auth.verify_credential("127.0.0.1", "admin", "wrong")
    assert result is None


def test_verify_credential_returns_none_on_wrong_username(auth):
    auth.set_credential("admin", "secret")
    result = auth.verify_credential("127.0.0.1", "notadmin", "secret")
    assert result is None


def test_verify_token_returns_true_for_valid_token(auth):
    auth.set_credential("admin", "secret")
    token = auth.verify_credential("127.0.0.1", "admin", "secret")
    assert auth.verify_token(token) is True


def test_verify_token_returns_false_for_garbage(auth):
    assert auth.verify_token("not-a-real-token") is False


def test_revoke_token_invalidates_it(auth):
    auth.set_credential("admin", "secret")
    token = auth.verify_credential("127.0.0.1", "admin", "secret")
    auth.revoke_token(token)
    assert auth.verify_token(token) is False


def test_rate_limit_raised_after_5_failures(auth):
    auth.set_credential("admin", "secret")
    for _ in range(4):
        auth.verify_credential("10.0.0.1", "admin", "wrong")
    with pytest.raises(RateLimitError) as exc_info:
        auth.verify_credential("10.0.0.1", "admin", "wrong")
    assert exc_info.value.retry_after > 0


def test_rate_limit_resets_on_success(auth):
    auth.set_credential("admin", "secret")
    for _ in range(4):
        auth.verify_credential("10.0.0.2", "admin", "wrong")
    # Success resets counter
    token = auth.verify_credential("10.0.0.2", "admin", "secret")
    assert token is not None
    # Now 4 more failures should not trigger lockout
    for _ in range(4):
        auth.verify_credential("10.0.0.2", "admin", "wrong")
    # 5th failure triggers lockout (counter reset on success)
    with pytest.raises(RateLimitError):
        auth.verify_credential("10.0.0.2", "admin", "wrong")


def test_verify_token_sweeps_other_expired_sessions(auth):
    """#152 secondary: _sessions must not leak forever for clients that
    authenticate once and never reconnect -- expired entries for *other*
    tokens must be pruned too, not only the token being verified."""
    auth.set_credential("admin", "secret")
    stale_token = "stale-token-never-rechecked"
    live_token = auth.verify_credential("127.0.0.1", "admin", "secret")
    # Simulate a session that expired a long time ago and whose owner
    # never reconnected to trigger the old per-token prune.
    auth._sessions[stale_token] = time.time() - 1
    assert stale_token in auth._sessions

    # Checking an unrelated, still-valid token must also sweep the stale one.
    assert auth.verify_token(live_token) is True
    assert stale_token not in auth._sessions


def test_verify_token_sweep_does_not_remove_live_sessions(auth):
    auth.set_credential("admin", "secret")
    token_a = auth.verify_credential("127.0.0.1", "admin", "secret")
    auth._sessions["expired"] = time.time() - 1
    auth.verify_token(token_a)
    assert token_a in auth._sessions


def test_reload_picks_up_credential_from_hal(hal):
    a1 = AuthManager(hal)
    a1.set_credential("admin", "reloaded")
    a2 = AuthManager(hal)
    a2.reload()
    assert a2.is_configured() is True
    token = a2.verify_credential("127.0.0.1", "admin", "reloaded")
    assert token is not None


# ── Integration tests (HTTP) ──────────────────────────────────────────────


@pytest.fixture
def registry():
    reg = Registry()
    reg.discover("tools")
    return reg


@pytest.fixture
def remote_input():
    return RemoteInput()


@pytest_asyncio.fixture
async def auth_server(registry, remote_input, hal):
    auth_mgr = AuthManager(hal)
    srv = FlintWebServer(
        registry=registry,
        remote_input=remote_input,
        port=0,
        hal=hal,
        auth=auth_mgr,
    )
    await srv.start()
    yield srv, auth_mgr
    await srv.stop()


@pytest.mark.asyncio
async def test_first_visit_redirects_to_setup(auth_server):
    srv, _ = auth_server
    async with aiohttp.ClientSession() as session:
        async with session.get(
            f"http://127.0.0.1:{srv.port}/", allow_redirects=False
        ) as r:
            assert r.status == 302
            assert "/login.html" in r.headers["Location"]


@pytest.mark.asyncio
async def test_login_html_is_public(auth_server):
    srv, _ = auth_server
    async with aiohttp.ClientSession() as session:
        async with session.get(f"http://127.0.0.1:{srv.port}/login.html") as r:
            assert r.status == 200


@pytest.mark.asyncio
async def test_setup_creates_credential(auth_server):
    srv, _ = auth_server
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"http://127.0.0.1:{srv.auth_api_port}/api/auth/setup",
            json={"username": "admin", "password": "test123"},
        ) as r:
            assert r.status == 201
            data = await r.json()
            assert "token" in data
            assert len(data["token"]) == 64


@pytest.mark.asyncio
async def test_setup_rejected_if_already_configured(auth_server):
    srv, mgr = auth_server
    mgr.set_credential("admin", "test123")
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"http://127.0.0.1:{srv.auth_api_port}/api/auth/setup",
            json={"username": "admin", "password": "other"},
        ) as r:
            assert r.status == 409


@pytest.mark.asyncio
async def test_login_success(auth_server):
    srv, mgr = auth_server
    mgr.set_credential("admin", "test123")
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"http://127.0.0.1:{srv.auth_api_port}/api/auth/login",
            json={"username": "admin", "password": "test123"},
        ) as r:
            assert r.status == 200
            data = await r.json()
            assert "token" in data


@pytest.mark.asyncio
async def test_login_wrong_password(auth_server):
    srv, mgr = auth_server
    mgr.set_credential("admin", "test123")
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"http://127.0.0.1:{srv.auth_api_port}/api/auth/login",
            json={"username": "admin", "password": "wrong"},
        ) as r:
            assert r.status == 401


@pytest.mark.asyncio
async def test_protected_endpoint_without_token(auth_server):
    srv, mgr = auth_server
    mgr.set_credential("admin", "test123")
    async with aiohttp.ClientSession() as session:
        async with session.get(f"http://127.0.0.1:{srv.port}/api/status") as r:
            assert r.status == 401


@pytest.mark.asyncio
async def test_protected_endpoint_with_valid_token(auth_server):
    srv, mgr = auth_server
    mgr.set_credential("admin", "test123")
    token = mgr.verify_credential("127.0.0.1", "admin", "test123")
    async with aiohttp.ClientSession() as session:
        async with session.get(
            f"http://127.0.0.1:{srv.port}/api/status",
            headers={"Authorization": f"Bearer {token}"},
        ) as r:
            assert r.status == 200


@pytest.mark.asyncio
async def test_logout_invalidates_token(auth_server):
    srv, mgr = auth_server
    mgr.set_credential("admin", "test123")
    token = mgr.verify_credential("127.0.0.1", "admin", "test123")
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"http://127.0.0.1:{srv.auth_api_port}/api/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
        ) as r:
            assert r.status == 204
        # Token is now invalid
        async with session.get(
            f"http://127.0.0.1:{srv.port}/api/status",
            headers={"Authorization": f"Bearer {token}"},
        ) as r:
            assert r.status == 401


@pytest.mark.asyncio
async def test_no_auth_mode_backward_compat(registry, remote_input):
    srv = FlintWebServer(registry=registry, remote_input=remote_input, port=0)
    await srv.start()
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"http://127.0.0.1:{srv.port}/api/status") as r:
                assert r.status == 200
    finally:
        await srv.stop()


@pytest.mark.asyncio
async def test_rate_limit_after_5_failures_http(auth_server):
    srv, mgr = auth_server
    mgr.set_credential("admin", "test123")
    async with aiohttp.ClientSession() as session:
        for _ in range(4):
            await session.post(
                f"http://127.0.0.1:{srv.auth_api_port}/api/auth/login",
                json={"username": "admin", "password": "wrong"},
            )
        async with session.post(
            f"http://127.0.0.1:{srv.auth_api_port}/api/auth/login",
            json={"username": "admin", "password": "wrong"},
        ) as r:
            assert r.status == 429
            data = await r.json()
            assert "retry_after" in data


@pytest.mark.asyncio
async def test_app_css_is_public(auth_server):
    srv, mgr = auth_server
    mgr.set_credential("admin", "test123")
    async with aiohttp.ClientSession() as session:
        async with session.get(f"http://127.0.0.1:{srv.port}/app.css") as r:
            assert r.status == 200


@pytest.mark.asyncio
async def test_app_js_is_public(auth_server):
    srv, mgr = auth_server
    mgr.set_credential("admin", "test123")
    async with aiohttp.ClientSession() as session:
        async with session.get(f"http://127.0.0.1:{srv.port}/app.js") as r:
            assert r.status == 200
