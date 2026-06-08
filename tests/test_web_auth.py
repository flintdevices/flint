import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from flint.hal.factory import get_hal
from flint.web.auth import AuthManager, RateLimitError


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


def test_reload_picks_up_credential_from_hal(hal):
    a1 = AuthManager(hal)
    a1.set_credential("admin", "reloaded")
    a2 = AuthManager(hal)
    a2.reload()
    assert a2.is_configured() is True
    token = a2.verify_credential("127.0.0.1", "admin", "reloaded")
    assert token is not None
