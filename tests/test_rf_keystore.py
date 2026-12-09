import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from tools.rf import keystore


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def test_has_key_is_false_before_import(ctx):
    assert keystore.has_key(ctx, "sub_ghz", "StarLine") is False


def test_get_key_is_none_before_import(ctx):
    assert keystore.get_key(ctx, "sub_ghz", "StarLine") is None


def test_set_then_get_round_trips_the_key_bytes(ctx):
    key = bytes.fromhex("0123456789ABCDEF")
    keystore.set_key(ctx, "sub_ghz", "StarLine", key)
    assert keystore.get_key(ctx, "sub_ghz", "StarLine") == key
    assert keystore.has_key(ctx, "sub_ghz", "StarLine") is True


def test_keys_are_namespaced_per_protocol(ctx):
    keystore.set_key(ctx, "sub_ghz", "StarLine", b"\xAA")
    keystore.set_key(ctx, "sub_ghz", "VAG", b"\xBB")
    assert keystore.get_key(ctx, "sub_ghz", "StarLine") == b"\xAA"
    assert keystore.get_key(ctx, "sub_ghz", "VAG") == b"\xBB"


def test_keys_are_namespaced_per_tool(ctx):
    keystore.set_key(ctx, "sub_ghz", "StarLine", b"\xAA")
    keystore.set_key(ctx, "other_tool", "StarLine", b"\xBB")
    assert keystore.get_key(ctx, "sub_ghz", "StarLine") == b"\xAA"
    assert keystore.get_key(ctx, "other_tool", "StarLine") == b"\xBB"


def test_delete_key_removes_it(ctx):
    keystore.set_key(ctx, "sub_ghz", "StarLine", b"\xAA")
    keystore.delete_key(ctx, "sub_ghz", "StarLine")
    assert keystore.get_key(ctx, "sub_ghz", "StarLine") is None
    assert keystore.has_key(ctx, "sub_ghz", "StarLine") is False


def test_delete_key_is_safe_when_never_imported(ctx):
    keystore.delete_key(ctx, "sub_ghz", "NeverImported")  # must not raise
