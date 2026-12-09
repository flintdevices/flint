"""Fiat V1 (HITAG2) -- rolling code, 9 public known keys (issue #255,
ProtoPirate port).

Ported from ProtoPirate's protocols/fiat_v1.c. Shape-wise this is the
*opposite* extreme from StarLine/VAG (a real, withheld-from-flint secret
manufacturer/AUT64 key) and from PSA's Mode 0x36 (a genuine compute wall --
the working key is derived from data inside the very ciphertext it would
decrypt): Fiat V1's serial, button and counter are **cleartext on the
wire** (no decryption needed to read them at all), and the only thing that
is cryptographically authenticated -- the 32-bit HITAG2 "hop"/authenticator
-- is keyed with one of just 9 keys that fiat_v1.c itself ships as a plain
`fiat_v1_known_keys[9][6]` array in firmware source, not a withheld
keystore file (confirmed: nothing under ProtoPirate's assets/ references
"fiat"). So unlike StarLine/VAG, `decode_fiat_v1()` always reports
serial/button/counter regardless of whether the authenticator resolves --
those fields were never encrypted in the first place. Whether the
authenticator is genuine is checked only as an *informational* extra pass
after the frame is already accepted (the frame's own XOR checksum, header
bytes and button-nibble/uid sanity are the only checks that gate
acceptance -- same shape as Ford V0/Honda V1/Subaru's CRC, not Chrysler
V0/Mazda V0/PSA's gating CRC).

Frame (13 bytes = 104 bits, MSB-first on air):
  raw[0]     = 0x00                                    fixed header
  raw[1]     = 0x01                                    fixed "family" byte
  raw[2..5]  = uid, big-endian 32-bit                  CLEARTEXT serial
  raw[6]     = (button&0xF)<<4 | (control>>6)&0xF       button CLEARTEXT
  raw[7]     = (control&0x3F)<<2 | (auth>>30)&0x3
  raw[8..10] = auth bits [29:6]
  raw[11]    = (auth<<2)&0xFC | (tail_bits&0x3)         tail_bits: cosmetic
  raw[12]    = XOR checksum of raw[0..11], seeded 0x01

`control` is a 10-bit counter. `auth` is the 32-bit HITAG2 authenticator,
`hitag2_generate_authenticator(uid, button, control, key, epoch)` -- state
init and IV packing are fiat_v1_bcm_generate_authenticator, transliterated
exactly (and re-verified against this port against fiat_v1.c directly, not
just against the already-proven Raspyjack port it's lifted from -- see
below). `button` is one of {0x1, 0x2, 0x4, 0x8}; fiat_v1.c itself names
them (fiat_v1_button_name): 0x8=Unlock, 0x4=Lock, 0x2=Trunk, 0x1=Close.

Decoder: a continuous sliding-window Manchester decoder, tried after every
single edge, across *two* independent timing variants simultaneously (not
a simple linear state machine like most protocols in this series):

* Variant A: te_short=250, te_long=500, te_delta=100.
* Variant B (default/primary, and the only one the encoder below builds):
  te_short=100, te_long=200, te_delta=50.

Both use strict `<` tolerance and the *same* te_delta for both the short
and long check (no widening for the long check). Per edge, independently
for each variant: a short-duration match pushes one cell of `level`; a
long-duration match pushes *two* cells of `level` (undoing the encoder's
merge of two adjacent same-level half-bit emissions into one long pulse);
a non-match that is a low pulse >=800us pushes one trailing `False` cell
*then* clears that variant's cell buffer regardless; any other non-match
just clears that variant's cell buffer. Each variant's cell buffer holds at
most 208 cells (104 bits * 2 half-bits each); once it has exactly 208, a
decode attempt is tried after every subsequent push, sliding the window
(oldest cell dropped) one cell at a time. A decode attempt reads each of
the 104 (cells[2i], cells[2i+1]) pairs: if they're equal the Manchester
transition is invalid and the *entire* attempt fails (a hard gate, not a
soft skip over just that bit) -- otherwise bit = cells[2i] (optionally
inverted). `invert=False` is tried first; only on failure is the *same*
208-cell window retried with `invert=True`. A decoded 13-byte frame is
committed only if `_frame_valid()` passes (header bytes, checksum, button
nibble, uid not 0/0xFFFFFFFF) -- this is the *only* gate; the HITAG2
authenticator's genuineness is resolved afterwards, informationally.

The top level only waits, in a Reset state, for any edge that is a
short/long match for *either* variant (`_duration_is_pulse`); once found,
it clears both variants' buffers and starts feeding every subsequent edge
to both independently (`_FiatV1Decoder._feed_data`). If feeding an edge
produces no match at all for *either* variant, the top level falls back to
Reset (but a variant's own per-edge buffer-clear, e.g. after the trailing
boundary pulse, does not by itself force the fallback -- only "neither
variant matched this edge at all" does).

Known keys -- `_KNOWN_KEYS` ships all 9 of `fiat_v1_known_keys[9][6]`
(fiat_v1.c, ~line 549) verbatim; this is public firmware data, the same
policy as PSA's fully-public cipher material, not a withheld secret like
StarLine's manufacturer key or VAG's AUT64 key. `decode_fiat_v1()` tries
each of the 9 (both with the frame's own button, and -- mirroring
fiat_v1_key_matches_any_button -- with every other valid button, since a
capture's recorded button byte is sometimes wrong/replayed-from-a-
different-remote in upstream's own resolver) against `epoch=0`, the only
epoch usable without a prior capture's stored epoch value, and reports
which key (if any) reproduces the authenticator: `"encrypted": False` and
`"key_index"` set if one of the 9 matches, else `"encrypted": True` (hop
unresolved) -- but serial/button/counter are *always* reported either way,
since they are cleartext regardless (unlike StarLine/VAG/PSA Mode 0x36,
where the cleartext fields themselves are gated on resolving the cipher).

Encoder (fiat_v1_encoder_build_upload): one leading mark pulse
(lead_us=850, variant B's), then for each of the 104 bits MSB-first,
emit (bit, te) then (not bit, te) -- both calls are
`pp_emit_merge` in the source (lines ~647/652/653), i.e. the C code
*itself* says build-then-merge (or merge-as-you-go) is required here, not
just inferred from physical adjacency as in some other ports -- then one
trailing low gap (gap_us=1230, variant B's). `te` is always variant B's
te_short=100; a "long" pulse only ever arises from the merge of two
adjacent same-level half-bit emissions, which is exactly what the
decoder's "long match -> push 2 cells" logic exists to undo.

`encode_with_key_fiat_v1(key, counter, bits, te)`: the `_RollingProtocol`
interface has no serial/button/key-index parameters beyond `key`, so (like
every other rolling protocol in this registry packing more than one field
into `key`) this port's convention is: `key[0:4]` = the 32-bit uid
(big-endian), `key[4]` (if present; default 0) selects the button via
`_BUTTONS[key[4] & 0x3]`, `key[5]` (if present; default 0) selects which of
the 9 known keys to authenticate with, via `key[5] % 9`. `epoch` is always
0 (the only value this port, or a from-scratch real capture, can use with
no prior stored epoch) -- so the full round trip (encode -> decode ->
resolved key_index + original serial/counter/button) is always fully
testable, a capability real firmware's own from-scratch bootstrap doesn't
actually have (its own `fiat_v1_resolve_hitag2_key` tries epoch=0 against
known keys for an *existing* hop value it doesn't have yet when building
fresh -- a latent real-firmware gap this port does not replicate; it just
builds a frame that correctly authenticates with a key it deliberately
chose).
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

# -- Timing (fiat_v1.c's two SubGhzBlockConst variants) ---------------------
_TE_SHORT_A = 250
_TE_LONG_A = 500
_TE_DELTA_A = 100

_TE_SHORT_B = 100
_TE_LONG_B = 200
_TE_DELTA_B = 50

_BOUNDARY_MIN_US = 800

_WIRE_BITS = 104
_WIRE_BYTES = 13
_WIRE_CELLS = _WIRE_BITS * 2  # 208

_ENC_LEAD_US = 850   # FIAT_V1_ENC_LEAD_B_US -- variant B is the default/primary
_ENC_GAP_US = 1230   # FIAT_V1_ENC_GAP_B_US
_ENC_TE_US = _TE_SHORT_B

_DEFAULT_TAIL_BITS = 2

_BUTTONS = (0x1, 0x2, 0x4, 0x8)
_BUTTON_NAMES = {0x8: "Unlock", 0x4: "Lock", 0x2: "Trunk", 0x1: "Close"}


# -- HITAG2 cipher (fiat_v1_bcm_hitag2_* / protopirate_port.h, transliterated
# -- verbatim -- same primitives already proven in the Raspyjack port this
# -- is lifted from, re-verified here directly against fiat_v1.c itself) ---


def _hitag2_byte_bit(byte: int, bit: int) -> int:
    return (byte >> bit) & 1


def _hitag2_truth(table: int, index: int) -> int:
    return (table >> index) & 1


def _hitag2_filter_index(a: int, b: int, c: int, d: int) -> int:
    return ((a << 3) | (b << 2) | (c << 1) | d) & 0xFF


def _hitag2_parity8(value: int) -> int:
    value &= 0xFF
    value ^= value >> 4
    value ^= value >> 2
    value ^= value >> 1
    return value & 1


def _hitag2_filter(state: list[int]) -> int:
    bb = _hitag2_byte_bit
    group = _hitag2_truth(0x2C79, _hitag2_filter_index(
        bb(state[0], 1), bb(state[0], 2), bb(state[0], 4), bb(state[0], 5)))
    group |= _hitag2_truth(0x6671, _hitag2_filter_index(
        bb(state[1], 0), bb(state[1], 1), bb(state[1], 3), bb(state[1], 7))) << 1
    group |= _hitag2_truth(0x6671, _hitag2_filter_index(
        bb(state[3], 5), bb(state[2], 0), bb(state[2], 2), bb(state[2], 6))) << 2
    group |= _hitag2_truth(0x6671, _hitag2_filter_index(
        bb(state[4], 6), bb(state[3], 0), bb(state[3], 2), bb(state[3], 3))) << 3
    group |= _hitag2_truth(0x2C79, _hitag2_filter_index(
        bb(state[5], 1), bb(state[5], 3), bb(state[5], 4), bb(state[4], 5))) << 4
    return _hitag2_truth(0x7907287B, group)


_HITAG2_FEEDBACK_MASKS = (0xB3, 0x80, 0x83, 0x22, 0x00, 0x73)


def _hitag2_feedback(state: list[int]) -> int:
    fb = 0
    for i in range(6):
        fb ^= _hitag2_parity8(state[i] & _HITAG2_FEEDBACK_MASKS[i])
    return fb & 1


def _hitag2_shift(state: list[int], input_bit: int) -> None:
    for i in range(5):
        state[i] = ((state[i] << 1) | (state[i + 1] >> 7)) & 0xFF
    state[5] = ((state[5] << 1) | (input_bit & 1)) & 0xFF


def _hitag2_input_bit_u32_be(value: int, index: int) -> int:
    return (value >> (31 - index)) & 1


def _hitag2_input_bit_bytes_be(data: bytes, index: int) -> int:
    return (data[index >> 3] >> (7 - (index & 7))) & 1


def hitag2_generate_authenticator(uid: int, button: int, control: int, key: bytes, epoch: int) -> int:
    """fiat_v1_bcm_generate_authenticator, transliterated exactly. `key` is
    6 bytes. Public (exported) so cipher-primitive tests can exercise it
    directly, same as star_line.py's keeloq_encrypt/decrypt."""
    state = [
        (uid >> 24) & 0xFF, (uid >> 16) & 0xFF, (uid >> 8) & 0xFF, uid & 0xFF,
        key[4] & 0xFF, key[5] & 0xFF,
    ]
    iv = ((epoch & 0x3FFFF) << 14) | ((control & 0x03FF) << 4) | (button & 0x0F)
    for i in range(32):
        inp = (
            _hitag2_input_bit_u32_be(iv, i)
            ^ _hitag2_input_bit_bytes_be(key, i)
            ^ _hitag2_filter(state)
        )
        _hitag2_shift(state, inp)
    authenticator = 0
    for _ in range(32):
        authenticator = ((authenticator << 1) | _hitag2_filter(state)) & 0xFFFFFFFF
        _hitag2_shift(state, _hitag2_feedback(state))
    return authenticator & 0xFFFFFFFF


# -- 9 public known keys (fiat_v1_known_keys[9][6], fiat_v1.c ~line 549) ----

_KNOWN_KEYS: tuple[bytes, ...] = (
    bytes((0xB7, 0x92, 0x80, 0xAE, 0xCC, 0x37)),
    bytes((0xD4, 0x24, 0x28, 0xF7, 0xD9, 0x66)),
    bytes((0x4D, 0x34, 0x3F, 0xD4, 0xE7, 0xB6)),
    bytes((0x6D, 0x6B, 0xF2, 0x1D, 0x3A, 0x1A)),
    bytes((0xA3, 0xF3, 0xAC, 0xF7, 0xB9, 0x10)),
    bytes((0x4D, 0x49, 0x4B, 0x52, 0x4F, 0x4E)),
    bytes((0xCD, 0x49, 0x4B, 0x52, 0x4F, 0x4E)),
    bytes((0x33, 0xFA, 0x2F, 0xCD, 0xC3, 0x3B)),
    bytes((0xF6, 0x1A, 0xEF, 0x9C, 0xD0, 0x1B)),
)
_KNOWN_KEY_COUNT = len(_KNOWN_KEYS)


def _frame_xor(raw: bytes | bytearray) -> int:
    value = 0x01
    for i in range(_WIRE_BYTES - 1):
        value ^= raw[i]
    return value & 0xFF


def _build_raw(uid: int, button: int, control: int, auth: int, tail_bits: int) -> bytes:
    raw = bytearray(_WIRE_BYTES)
    raw[1] = 0x01
    raw[2] = (uid >> 24) & 0xFF
    raw[3] = (uid >> 16) & 0xFF
    raw[4] = (uid >> 8) & 0xFF
    raw[5] = uid & 0xFF
    raw[6] = ((button & 0x0F) << 4) | ((control >> 6) & 0x0F)
    raw[7] = ((control & 0x3F) << 2) | ((auth >> 30) & 0x03)
    raw[8] = (auth >> 22) & 0xFF
    raw[9] = (auth >> 14) & 0xFF
    raw[10] = (auth >> 6) & 0xFF
    raw[11] = ((auth << 2) & 0xFC) | (tail_bits & 0x03)
    raw[12] = _frame_xor(raw)
    return bytes(raw)


def _uid_of(raw: bytes) -> int:
    return (raw[2] << 24) | (raw[3] << 16) | (raw[4] << 8) | raw[5]


def _counter_of(raw: bytes) -> int:
    return ((raw[6] & 0x0F) << 6) | (raw[7] >> 2)


def _hop_of(raw: bytes) -> int:
    return ((raw[7] & 0x03) << 30) | (raw[8] << 22) | (raw[9] << 14) | (raw[10] << 6) | (raw[11] >> 2)


def _button_valid(button: int) -> bool:
    return button in _BUTTONS


def _frame_valid(raw: bytes) -> bool:
    if raw[0] != 0x00 or raw[1] != 0x01:
        return False
    if _frame_xor(raw) != raw[12]:
        return False
    if not _button_valid(raw[6] >> 4):
        return False
    uid = _uid_of(raw)
    return uid != 0 and uid != 0xFFFFFFFF


def _key_matches(uid: int, button: int, control: int, hop: int, key: bytes, epoch: int) -> bool:
    return hitag2_generate_authenticator(uid, button, control, key, epoch) == hop


def _key_matches_any_button(uid: int, control: int, hop: int, key: bytes, epoch: int) -> bool:
    return any(_key_matches(uid, b, control, hop, key, epoch) for b in _BUTTONS)


def _resolve_known_key(uid: int, button: int, control: int, hop: int) -> int | None:
    """fiat_v1_resolve_hitag2_key's known-keys fallback loop (no keystore
    file to try first here -- see module docstring), epoch fixed at 0."""
    for index, key in enumerate(_KNOWN_KEYS):
        if _key_matches(uid, button, control, hop, key, 0) or _key_matches_any_button(
            uid, control, hop, key, 0
        ):
            return index
    return None


# -- Decoder -----------------------------------------------------------------


class _Variant:
    def __init__(self, te_short: int, te_long: int, te_delta: int) -> None:
        self.te_short = te_short
        self.te_long = te_long
        self.te_delta = te_delta
        self.cells: list[int] = []

    def is_short(self, duration: int) -> bool:
        return abs(duration - self.te_short) < self.te_delta

    def is_long(self, duration: int) -> bool:
        return abs(duration - self.te_long) < self.te_delta

    def clear(self) -> None:
        self.cells = []

    def push_cell(self, level: bool) -> bytes | None:
        self.cells.append(1 if level else 0)
        if len(self.cells) > _WIRE_CELLS:
            self.cells.pop(0)
        if len(self.cells) == _WIRE_CELLS:
            return self._try_decode()
        return None

    def _try_decode(self) -> bytes | None:
        for invert in (False, True):
            raw = self._decode_window(invert)
            if raw is not None and _frame_valid(raw):
                return raw
        return None

    def _decode_window(self, invert: bool) -> bytes | None:
        raw = bytearray(_WIRE_BYTES)
        cells = self.cells
        for bit_index in range(_WIRE_BITS):
            first = cells[bit_index * 2]
            second = cells[bit_index * 2 + 1]
            if first == second:
                return None
            bit = bool(first)
            if invert:
                bit = not bit
            if bit:
                raw[bit_index >> 3] |= 1 << (7 - (bit_index & 7))
        return bytes(raw)


class _FiatV1Decoder:
    RESET, DATA = 0, 1

    def __init__(self) -> None:
        self.step = self.RESET
        self.variants = [
            _Variant(_TE_SHORT_A, _TE_LONG_A, _TE_DELTA_A),
            _Variant(_TE_SHORT_B, _TE_LONG_B, _TE_DELTA_B),
        ]
        self.result: dict | None = None

    def _is_pulse(self, duration: int) -> bool:
        return any(v.is_short(duration) or v.is_long(duration) for v in self.variants)

    def feed(self, level: bool, duration: int) -> None:
        if self.result is not None:
            return
        if self.step == self.RESET:
            if self._is_pulse(duration):
                for v in self.variants:
                    v.clear()
                self.step = self.DATA
                self._feed_data(level, duration)
        else:
            if not self._feed_data(level, duration):
                self.step = self.RESET

    def _feed_data(self, level: bool, duration: int) -> bool:
        matched = False
        for v in self.variants:
            raw: bytes | None = None
            if v.is_short(duration):
                raw = v.push_cell(level)
                matched = True
            elif v.is_long(duration):
                v.push_cell(level)
                raw = v.push_cell(level)
                matched = True
            else:
                if not level and duration >= _BOUNDARY_MIN_US:
                    raw = v.push_cell(False)
                v.clear()
            if raw is not None and self.result is None:
                self.result = _build_result(raw)
        return matched


def _build_result(raw: bytes) -> dict:
    uid = _uid_of(raw)
    control = _counter_of(raw)
    button = raw[6] >> 4
    hop = _hop_of(raw)
    key_index = _resolve_known_key(uid, button, control, hop)

    return {
        "protocol": "Fiat V1",
        "serial": uid,
        "counter": control,
        "button": button,
        "button_name": _BUTTON_NAMES.get(button, "Unknown"),
        "bit_len": _WIRE_BITS,
        "te": _TE_SHORT_B,
        "hop": hop,
        "key_index": key_index,
        "encrypted": key_index is None,
    }


def decode_fiat_v1(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _FiatV1Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


# -- Encoder (fiat_v1_encoder_build_upload, variant B / default timing) ----


def _merge_adjacent(edges: list[tuple[bool, int]]) -> list[tuple[bool, int]]:
    """pp_emit_merge's effect: fiat_v1.c's own encoder calls it at every
    emission site (lines ~647/652/653/656) -- see module docstring."""
    merged: list[tuple[bool, int]] = []
    for level, duration in edges:
        if merged and merged[-1][0] == level:
            merged[-1] = (level, merged[-1][1] + duration)
        else:
            merged.append((level, duration))
    return merged


def encode_with_key_fiat_v1(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Fiat V1 frame (variant B timing -- the default/primary
    one, and the only one fiat_v1.c's own encoder ever builds). `key`'s
    layout (see module docstring for the full rationale): `key[0:4]` is the
    32-bit uid, `key[4] & 0x3` selects the button out of {Close, Trunk,
    Lock, Unlock}, `key[5] % 9` selects which of the 9 public known keys
    (`_KNOWN_KEYS`) to authenticate with -- both default to index 0 if the
    corresponding byte is absent. `epoch` is always 0. `te` is accepted for
    interface compatibility but unused: timings are fixed constants,
    matching upstream's own encoder.
    """
    if bits not in (0, _WIRE_BITS):
        return None
    if len(key) < 4:
        return None

    uid = int.from_bytes(key[:4], "big") & 0xFFFFFFFF
    if uid == 0 or uid == 0xFFFFFFFF:
        return None

    button = _BUTTONS[key[4] & 0x3] if len(key) > 4 else _BUTTONS[0]
    key_index = (key[5] % _KNOWN_KEY_COUNT) if len(key) > 5 else 0
    control = counter & 0x3FF

    auth = hitag2_generate_authenticator(uid, button, control, _KNOWN_KEYS[key_index], 0)
    raw = _build_raw(uid, button, control, auth, _DEFAULT_TAIL_BITS)

    edges: list[tuple[bool, int]] = [(True, _ENC_LEAD_US)]
    for bit_index in range(_WIRE_BITS):
        bit = bool((raw[bit_index >> 3] >> (7 - (bit_index & 7))) & 1)
        edges.append((bit, _ENC_TE_US))
        edges.append((not bit, _ENC_TE_US))
    edges.append((False, _ENC_GAP_US))

    merged = _merge_adjacent(edges)
    return " ".join(str(duration if level else -duration) for level, duration in merged)
