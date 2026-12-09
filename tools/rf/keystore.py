"""Per-protocol user-supplied key storage (issue #245, Phase 0 of the
ProtoPirate port). flint ships no OEM key material: a rolling-code
protocol's `encode_with_key` (tools/rf/protocols.py) must only ever read a
key the *user* has imported, through the existing
ctx.hal.storage_get/set/delete -- no new HAL method, same pattern as the
existing wordlist-import tools (e.g. tools/net/anomaly_detector.py's model
file). A protocol tool that needs a key must document in its `help_text`
where the user is expected to get/import it; this module only stores
bytes under a per-protocol key -- it never bundles one.

See docs/superpowers/plans/2026-12-04-protopirate-port.md.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_KEY_PREFIX = "rolling_key:"


def get_key(ctx: "FlintContext", tool_id: str, protocol: str) -> "bytes | None":
    """The user-imported key for `protocol`, or None if none was imported."""
    raw = ctx.hal.storage_get(ctx, tool_id, _KEY_PREFIX + protocol)
    return bytes.fromhex(raw) if raw is not None else None


def set_key(ctx: "FlintContext", tool_id: str, protocol: str, key: bytes) -> None:
    """Import (or overwrite) the user-supplied key for `protocol`."""
    ctx.hal.storage_set(ctx, tool_id, _KEY_PREFIX + protocol, key.hex())


def delete_key(ctx: "FlintContext", tool_id: str, protocol: str) -> None:
    ctx.hal.storage_delete(ctx, tool_id, _KEY_PREFIX + protocol)


def has_key(ctx: "FlintContext", tool_id: str, protocol: str) -> bool:
    return ctx.hal.storage_get(ctx, tool_id, _KEY_PREFIX + protocol) is not None
