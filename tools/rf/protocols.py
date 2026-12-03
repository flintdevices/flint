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
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from tools.rf.subghz_protocols.came import decode_came, encode_came
from tools.rf.subghz_protocols.cham_code import decode_cham_code, encode_cham_code
from tools.rf.subghz_protocols.clemsa import decode_clemsa, encode_clemsa
from tools.rf.subghz_protocols.dooya import decode_dooya, encode_dooya
from tools.rf.subghz_protocols.gate_tx import decode_gate_tx, encode_gate_tx
from tools.rf.subghz_protocols.holtek import decode_holtek, encode_holtek
from tools.rf.subghz_protocols.hormann import decode_hormann, encode_hormann
from tools.rf.subghz_protocols.intertechno_v3 import decode_intertechno_v3, encode_intertechno_v3
from tools.rf.subghz_protocols.legrand import decode_legrand, encode_legrand
from tools.rf.subghz_protocols.linear import decode_linear, encode_linear
from tools.rf.subghz_protocols.nice_flo import decode_nice_flo, encode_nice_flo
from tools.rf.subghz_protocols.princeton import (
    _encode_princeton_entry,
    decode_princeton,
    encode_princeton,
)
from tools.rf.subghz_protocols.smc5326 import decode_smc5326, encode_smc5326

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
    "canonical_name", "decode", "encode", "try_decode",
]


@dataclass(frozen=True)
class _Protocol:
    name: str
    decode: Callable[[str], dict | None]
    encode: Callable[[int, int, int], str | None]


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
    """Try every registered protocol in turn; first match wins."""
    for proto in _REGISTRY:
        result = proto.decode(data)
        if result is not None:
            return result
    return None


def encode(protocol: str, key: int, bits: int, te: int | None) -> str | None:
    """Build one frame's durations for `protocol`, or None if it isn't a
    known, transmittable protocol/bit-count combination."""
    name = canonical_name(protocol)
    for proto in _REGISTRY:
        if proto.name == name:
            return proto.encode(key, bits, te or 0)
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
