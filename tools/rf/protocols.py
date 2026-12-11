"""SubGHz fixed-code protocol encode/decode — pure signal-timing logic, no
hardware involved (see tools/CLAUDE.md layer isolation: this is tool-layer
domain logic shared across the RF tools, not a HAL primitive).

Protocol registry (issue #216, extended by #235): a decode/encode pair per
static OOK protocol, ported from Momentum firmware's lib/subghz/protocols/*.c
— Princeton (EV1527), CAME, Nice FLO, Linear, Holtek, GateTX, Cham_Code
(Chamberlain garage-door code), Legrand, Dooya, Clemsa, SMC5326, Hormann HSM
and Intertechno_V3 (32-bit on/off variant only — see intertechno_v3.py for
why the 36-bit dimming variant is out of scope). Dynamic/rolling-code
protocols (KeeLoq, Security+ 2.0, Star Line, Somfy, ...) are out of scope:
decode-and-display-only policy is an open decision (see issue #216 comment),
not needed for this static-code batch. Ansonic and Marantec were considered
for #235 and dropped: Ansonic's Flipper entry is FM/FSK-only (HAL is
OOK-only, see CLAUDE.md), and Marantec's Manchester framing has a
header/merge ambiguity that round-trip tests alone can't rule out without a
real capture to check against (see the issue for both).

Each protocol's own decode/encode pair now lives in its own module under
tools/rf/subghz_protocols/ (one file per _REGISTRY row below); this module
just wires them into the registry and the two entry points.

Timing model: every protocol is OOK, described as a sequence of
signed-microsecond durations (flint's signal["data"] format — positive =
carrier on, negative = off). Each protocol decoder scans for its sync/header
pattern anywhere in the string (so leading noise or a partial repeat before
the real frame still decodes) and each encoder builds one frame's durations
from a key.

Two registry entry points tie this together (what the issue asks for):

* decode(data) -> dict | None       try every registered protocol in turn.
* encode(protocol, key, bits, te) -> str | None   build one frame, or None
  if the protocol/bit-count combination can't be transmitted.

Decoders report the protocol's *nominal* te_short (a fixed constant, as
Flipper's own decoders do for every protocol here except Princeton — none
of them measure Te from the capture) so a decoded signal can be re-encoded
immediately. Encoders honour whatever `te` is given (e.g. from a loaded
.sub file), since a real file is free to record a different Te.

Rolling-code registry (issue #244, part of the ProtoPirate port — see
docs/superpowers/plans/2026-12-04-protopirate-port.md): a second, separate
registry for dynamic/rolling-code protocols (KeeLoq, HITAG2, AES-128 and
XTEA-keyed automotive remotes), added without touching the static-code
registry above. A rolling protocol's decode() reports the same base keys
plus "serial", "counter" and "encrypted" (bool: whether the counter/button
fields need a key to decrypt). Static codes never need a key, so they keep
using `encode()`; rolling codes that need one use `encode_with_key()`
instead. Chrysler V0 (issue #246) is the first entry; the registry
mechanics themselves are validated separately with a throwaway fake
protocol in tests/test_rf_protocols.py.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from tools.rf.subghz_protocols.came import decode_came, encode_came
from tools.rf.subghz_protocols.cham_code import decode_cham_code, encode_cham_code
from tools.rf.subghz_protocols.chrysler_v0 import (
    decode_chrysler_v0,
    encode_with_key_chrysler_v0,
)
from tools.rf.subghz_protocols.clemsa import decode_clemsa, encode_clemsa
from tools.rf.subghz_protocols.dooya import decode_dooya, encode_dooya
from tools.rf.subghz_protocols.fiat_v0 import decode_fiat_v0, encode_with_key_fiat_v0
from tools.rf.subghz_protocols.fiat_v1 import decode_fiat_v1, encode_with_key_fiat_v1
from tools.rf.subghz_protocols.fiat_v2 import decode_fiat_v2
from tools.rf.subghz_protocols.ford_v0 import decode_ford_v0, encode_with_key_ford_v0
from tools.rf.subghz_protocols.ford_v3 import decode_ford_v3
from tools.rf.subghz_protocols.gate_tx import decode_gate_tx, encode_gate_tx
from tools.rf.subghz_protocols.holtek import decode_holtek, encode_holtek
from tools.rf.subghz_protocols.honda_static import (
    decode_honda_static,
    encode_with_key_honda_static,
)
from tools.rf.subghz_protocols.honda_v1 import decode_honda_v1, encode_with_key_honda_v1
from tools.rf.subghz_protocols.honda_v2 import decode_honda_v2, encode_with_key_honda_v2
from tools.rf.subghz_protocols.hormann import decode_hormann, encode_hormann
from tools.rf.subghz_protocols.intertechno_v3 import decode_intertechno_v3, encode_intertechno_v3
from tools.rf.subghz_protocols.kia_v0 import (
    decode_kia_v0, encode_with_key_honda_v0, encode_with_key_kia_v0,
    encode_with_key_mitsubishi_v0, encode_with_key_suzuki_v0,
)
from tools.rf.subghz_protocols.kia_v1 import decode_kia_v1, encode_with_key_kia_v1
from tools.rf.subghz_protocols.kia_v2 import decode_kia_v2, encode_with_key_kia_v2
from tools.rf.subghz_protocols.kia_v3_v4 import (
    decode_kia_v3_v4, encode_with_key_kia_v3, encode_with_key_kia_v4,
)
from tools.rf.subghz_protocols.kia_v5 import decode_kia_v5, encode_with_key_kia_v5
from tools.rf.subghz_protocols.kia_v6 import decode_kia_v6, encode_with_key_kia_v6
from tools.rf.subghz_protocols.kia_v7 import decode_kia_v7, encode_with_key_kia_v7
from tools.rf.subghz_protocols.ford_v1 import decode_ford_v1, encode_with_key_ford_v1
from tools.rf.subghz_protocols.ford_v2 import decode_ford_v2, encode_with_key_ford_v2
from tools.rf.subghz_protocols.legrand import decode_legrand, encode_legrand
from tools.rf.subghz_protocols.linear import decode_linear, encode_linear
from tools.rf.subghz_protocols.mazda_v0 import decode_mazda_v0, encode_with_key_mazda_v0
from tools.rf.subghz_protocols.nice_flo import decode_nice_flo, encode_nice_flo
from tools.rf.subghz_protocols.princeton import (
    _encode_princeton_entry,
    decode_princeton,
    encode_princeton,
)
from tools.rf.subghz_protocols.psa import decode_psa, encode_with_key_psa
from tools.rf.subghz_protocols.renault_v0 import decode_renault_v0, encode_with_key_renault_v0
from tools.rf.subghz_protocols.renault_v1 import decode_renault_v1, encode_with_key_renault_v1
from tools.rf.subghz_protocols.scher_khan import decode_scher_khan
from tools.rf.subghz_protocols.smc5326 import decode_smc5326, encode_smc5326
from tools.rf.subghz_protocols.star_line import decode_star_line, encode_with_key_star_line
from tools.rf.subghz_protocols.subaru import decode_subaru, encode_with_key_subaru
from tools.rf.subghz_protocols.vag import decode_vag, encode_with_key_vag

__all__ = [
    "decode_princeton", "encode_princeton",
    "decode_came", "encode_came",
    "decode_nice_flo", "encode_nice_flo",
    "decode_holtek", "encode_holtek",
    "decode_gate_tx", "encode_gate_tx",
    "decode_linear", "encode_linear",
    "decode_cham_code", "encode_cham_code",
    "decode_legrand", "encode_legrand",
    "decode_dooya", "encode_dooya",
    "decode_clemsa", "encode_clemsa",
    "decode_smc5326", "encode_smc5326",
    "decode_hormann", "encode_hormann",
    "decode_intertechno_v3", "encode_intertechno_v3",
    "decode_chrysler_v0", "encode_with_key_chrysler_v0",
    "decode_fiat_v0", "encode_with_key_fiat_v0",
    "decode_fiat_v1", "encode_with_key_fiat_v1",
    "decode_fiat_v2",
    "decode_ford_v0", "encode_with_key_ford_v0",
    "decode_ford_v3",
    "decode_honda_static", "encode_with_key_honda_static",
    "decode_honda_v1", "encode_with_key_honda_v1",
    "decode_honda_v2", "encode_with_key_honda_v2",
    "decode_kia_v0", "encode_with_key_kia_v0", "encode_with_key_suzuki_v0",
    "encode_with_key_honda_v0", "encode_with_key_mitsubishi_v0",
    "decode_kia_v1", "encode_with_key_kia_v1",
    "decode_kia_v2", "encode_with_key_kia_v2",
    "decode_kia_v3_v4", "encode_with_key_kia_v3", "encode_with_key_kia_v4",
    "decode_kia_v5", "encode_with_key_kia_v5",
    "decode_kia_v6", "encode_with_key_kia_v6",
    "decode_kia_v7", "encode_with_key_kia_v7",
    "decode_ford_v1", "encode_with_key_ford_v1",
    "decode_ford_v2", "encode_with_key_ford_v2",
    "decode_mazda_v0", "encode_with_key_mazda_v0",
    "decode_psa", "encode_with_key_psa",
    "decode_renault_v0", "encode_with_key_renault_v0",
    "decode_renault_v1", "encode_with_key_renault_v1",
    "decode_scher_khan",
    "decode_subaru", "encode_with_key_subaru",
    "decode_star_line", "encode_with_key_star_line",
    "decode_vag", "encode_with_key_vag",
    "canonical_name", "decode", "encode", "encode_with_key", "try_decode",
]


@dataclass(frozen=True)
class _Protocol:
    name: str
    decode: Callable[[str], dict | None]
    encode: Callable[[int, int, int], str | None]


@dataclass(frozen=True)
class _RollingProtocol:
    """A dynamic/rolling-code protocol. `decode`'s result dict carries the
    usual protocol/key/bit_len/te keys plus "serial", "counter" and
    "encrypted". `encode_with_key` is None for decode-only protocols (no
    known key-recovery/encoder path yet); otherwise it builds one frame's
    durations from a secret key, a counter and a bit count."""
    name: str
    decode: Callable[[str], dict | None]
    encode_with_key: "Callable[[bytes, int, int, int], str | None] | None"


_ROLLING_REGISTRY: tuple[_RollingProtocol, ...] = (
    _RollingProtocol("Chrysler V0", decode_chrysler_v0, encode_with_key_chrysler_v0),
    _RollingProtocol("Fiat V0", decode_fiat_v0, encode_with_key_fiat_v0),
    _RollingProtocol("Fiat V1", decode_fiat_v1, encode_with_key_fiat_v1),
    _RollingProtocol("Fiat V2", decode_fiat_v2, None),
    _RollingProtocol("Ford V0", decode_ford_v0, encode_with_key_ford_v0),
    _RollingProtocol("Ford V3", decode_ford_v3, None),
    _RollingProtocol("Honda Static", decode_honda_static, encode_with_key_honda_static),
    _RollingProtocol("Honda V1", decode_honda_v1, encode_with_key_honda_v1),
    _RollingProtocol("Honda V2", decode_honda_v2, encode_with_key_honda_v2),
    _RollingProtocol("Kia V0", decode_kia_v0, encode_with_key_kia_v0),
    _RollingProtocol("Suzuki V0", decode_kia_v0, encode_with_key_suzuki_v0),
    _RollingProtocol("Honda V0", decode_kia_v0, encode_with_key_honda_v0),
    _RollingProtocol("Mitsubishi V0", decode_kia_v0, encode_with_key_mitsubishi_v0),
    _RollingProtocol("Kia V1", decode_kia_v1, encode_with_key_kia_v1),
    _RollingProtocol("Kia V2", decode_kia_v2, encode_with_key_kia_v2),
    _RollingProtocol("Kia V3", decode_kia_v3_v4, encode_with_key_kia_v3),
    _RollingProtocol("Kia V4", decode_kia_v3_v4, encode_with_key_kia_v4),
    _RollingProtocol("Kia V5", decode_kia_v5, encode_with_key_kia_v5),
    _RollingProtocol("Kia V6", decode_kia_v6, encode_with_key_kia_v6),
    _RollingProtocol("Kia V7", decode_kia_v7, encode_with_key_kia_v7),
    _RollingProtocol("Ford V1", decode_ford_v1, encode_with_key_ford_v1),
    _RollingProtocol("Ford V2", decode_ford_v2, encode_with_key_ford_v2),
    _RollingProtocol("Mazda V0", decode_mazda_v0, encode_with_key_mazda_v0),
    _RollingProtocol("PSA", decode_psa, encode_with_key_psa),
    _RollingProtocol("Renault V0", decode_renault_v0, encode_with_key_renault_v0),
    _RollingProtocol("Renault V1", decode_renault_v1, encode_with_key_renault_v1),
    _RollingProtocol("Scher-Khan", decode_scher_khan, None),
    _RollingProtocol("Subaru", decode_subaru, encode_with_key_subaru),
    _RollingProtocol("StarLine", decode_star_line, encode_with_key_star_line),
    _RollingProtocol("VAG", decode_vag, encode_with_key_vag),
)


_REGISTRY: tuple[_Protocol, ...] = (
    _Protocol("Princeton", decode_princeton, _encode_princeton_entry),
    _Protocol("Holtek", decode_holtek, encode_holtek),
    _Protocol("GateTX", decode_gate_tx, encode_gate_tx),
    _Protocol("CAME", decode_came, encode_came),
    _Protocol("Nice FLO", decode_nice_flo, encode_nice_flo),
    _Protocol("Linear", decode_linear, encode_linear),
    _Protocol("Cham_Code", decode_cham_code, encode_cham_code),
    _Protocol("Legrand", decode_legrand, encode_legrand),
    _Protocol("Dooya", decode_dooya, encode_dooya),
    _Protocol("Clemsa", decode_clemsa, encode_clemsa),
    _Protocol("SMC5326", decode_smc5326, encode_smc5326),
    _Protocol("Hormann HSM", decode_hormann, encode_hormann),
    _Protocol("Intertechno_V3", decode_intertechno_v3, encode_intertechno_v3),
)


def canonical_name(protocol: str) -> str:
    """Strip a live-decode display suffix (e.g. "Princeton (EV1527)") down
    to the canonical name used in .sub files and by encode()."""
    return protocol.split(" (")[0]


def decode(data: str) -> dict | None:
    """Try every registered protocol -- static codes first, then rolling
    codes -- in turn; first match wins. Callers never need to know which
    registry matched: a rolling protocol's result dict already carries its
    extra "serial"/"counter"/"encrypted" keys alongside the usual ones."""
    for proto in _REGISTRY:
        result = proto.decode(data)
        if result is not None:
            return result
    for rolling in _ROLLING_REGISTRY:
        result = rolling.decode(data)
        if result is not None:
            return result
    return None


def encode(protocol: str, key: int, bits: int, te: int | None) -> str | None:
    """Build one frame's durations for `protocol`, or None if it isn't a
    known, transmittable protocol/bit-count combination. Static codes only
    -- a rolling protocol that needs a key is built with encode_with_key()."""
    name = canonical_name(protocol)
    for proto in _REGISTRY:
        if proto.name == name:
            return proto.encode(key, bits, te or 0)
    return None


def encode_with_key(protocol: str, key: bytes, counter: int, bits: int, te: int | None) -> str | None:
    """Build one frame's durations for a rolling-code `protocol` under a
    secret `key`, or None if it isn't known, has no encoder yet, or the
    bit-count/key combination can't be transmitted."""
    name = canonical_name(protocol)
    for rolling in _ROLLING_REGISTRY:
        if rolling.name == name and rolling.encode_with_key is not None:
            return rolling.encode_with_key(key, counter, bits, te or 0)
    return None


def try_decode(signal: dict) -> dict:
    """Best-effort protocol decode over a captured signal dict. If its
    timing data (signal["data"]) matches a known protocol, returns a new
    dict with protocol/key/bit_len/te replaced by the decode; otherwise
    returns the input unchanged (still RAW).

    hal.rf_receive() only ever returns raw timings — decoding is not a
    hardware primitive, so it never happens inside the HAL (see
    RealRfHAL.receive). Tools call this to get real protocol decoding.
    """
    decoded = decode(signal.get("data", ""))
    if decoded is None:
        return signal
    result = dict(signal)
    result.update(decoded)
    return result
