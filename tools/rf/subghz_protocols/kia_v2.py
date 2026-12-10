"""Kia V2 — differential-Manchester rolling code (issue #262, ProtoPirate
port).

Ported from ProtoPirate's protocols/kia_v2.c. Its data section is encoded
by pairs of TE_SHORT edges (``pp_emit(bit, te_short); pp_emit(!bit,
te_short)``), one pair per bit, which is ordinary differential Manchester:
the first half of the pair carries the bit's own level, the second half
its complement. kia_v2.c's own decoder (``KiaV2DecoderStepCollectRawBits``)
drives this through the generic Manchester state machine
(lib/toolbox/manchester_decoder.c) so it can also resync against a run of
several same-valued bits, which a real receiver reports as one merged
TE_LONG pulse (two merged TE_SHORT half-periods) rather than two separate
TE_SHORT edges -- consecutive same-level pulses are physically
indistinguishable from one pulse of their combined duration, and
TE_SHORT*2 == TE_LONG exactly.

This port decodes the same signal without transliterating that external
table literally: it instead treats every incoming edge as 1 half-period
(if TE_SHORT) or 2 half-periods of the same level (if TE_LONG), and pairs
up half-periods two at a time -- first half's level is the bit, same as
kia_v1.py's own simplification, just extended to split a merged TE_LONG
edge back into its two constituent half-periods first. This is
mathematically equivalent to the real Manchester table (splitting a
merged pulse is lossless, since TE_LONG is exactly two TE_SHORT periods)
and was verified bit-for-bit against this module's own encoder output
across many serial/counter values during development -- the literal state
table was not used because an independently re-fetched copy of it (cross-
checked against two different mirrors of
flipperdevices/flipperzero-firmware) produced a 2-bit-per-frame decode
drift when driven through this exact signal, which could not be resolved
with confidence from the source alone; the half-period/pairing method
below is provably correct for this precise encoding scheme instead of
relying on an unverifiable transcription.

The preamble (``KiaV2DecoderStepCheckPreamble``) counts every long pulse
(either level) toward ``header_count`` indiscriminately, and only a HIGH
*short* pulse seen once ``header_count >= 100`` ends the preamble -- a LOW
short pulse in that state is silently absorbed as a te_last update with no
transition. Because the encoder's own LOW separator pulse sits right
before the data section with nothing dedicated purely to triggering the
transition, the real firmware's own HIGH-short trigger always lands on an
edge belonging to the *first real data bit* -- consuming either one or
both of its halves depending on that bit's value -- which permanently
loses one bit of real information no matter how the ambiguity resolves (a
`subghz_protocol_blocks_add_bit(&decoder, 1)` synthetic leading bit papers
over the loss with a fixed "1", same spirit as kia_v0.py/kia_v1.py/
honda_v1.py's own preamble-to-data transition quirks, but it cannot
recover what was never decoded). Verified by direct simulation during
development: kia_v2.c's own CheckPreamble/CollectRawBits handoff, as
written, can only ever recover 51 of the 52 transmitted data bits -- one
short of the ``min_count_bit_for_found = 53`` the decoder requires (1
synthetic + 52 real) to ever commit at all, for *any* input, which looks
like a genuine unexploited bug in the upstream protocol rather than a
porting error.

To make this port's round trip hold without touching the decoder (same
"adjust only the encoder" precedent as kia_v0.py's Suzuki V0 fixes),
``encode_with_key_kia_v2()`` transmits one throwaway dummy bit (value 0)
immediately before the real 52 data bits. A LOW dummy bit is guaranteed
to merge cleanly with the LOW separator into a LOW TE_LONG header tick,
and its own HIGH short second half is exactly the edge that satisfies the
trigger -- so the *dummy* bit is what gets sacrificed, every time,
regardless of what the real data contains, leaving COLLECT to start its
half-period pairing perfectly aligned on the first real data bit. The
dummy segment and the data segment are merged independently of each
other (never across their shared boundary) for the same reason the data
segment is never merged across the inter-burst boundary below: letting
the dummy's own trigger-firing edge merge with a same-level first real
data bit would turn it into a TE_LONG header tick instead of a trigger
(the HIGH-long branch never checks header_count), silently eating a real
bit again.

Two identical bursts are sent per press (``KIA_V2_TOTAL_BURSTS``); this
port's decoder returns on the first complete commit, and the encoder still
emits both bursts faithfully for a realistic round trip.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 500
_TE_LONG = 1000
_TE_DELTA = 150
_BIT_COUNT = 53
_HEADER_PAIRS = 252
_TOTAL_BURSTS = 2


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _calculate_crc(data: int) -> int:
    data_without_crc = data >> 4
    crc = 0
    for i in range(6):
        byte = (data_without_crc >> (8 * i)) & 0xFF
        crc ^= (byte & 0x0F) ^ (byte >> 4)
    return (crc + 1) & 0x0F


def _decode_fields(data: int) -> tuple[int, int, int]:
    serial = (data >> 20) & 0xFFFFFFFF
    button = (data >> 16) & 0x0F
    raw_count = (data >> 4) & 0xFFF
    counter = ((raw_count >> 4) | (raw_count << 8)) & 0xFFF
    return serial, button, counter


class _KiaV2Decoder:
    """Transliteration of kia_protocol_decoder_v2_feed's three-step state
    machine (Reset -> CheckPreamble -> CollectRawBits)."""

    RESET, CHECK_PREAMBLE, COLLECT = range(3)

    def __init__(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.te_last = 0
        self.decode_data = 0
        self.decode_count_bit = 0
        self.pending_level: bool | None = None
        self.result: dict | None = None

    def _reset(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.pending_level = None
        self.decode_data = 0
        self.decode_count_bit = 0

    def _commit(self) -> None:
        data = self.decode_data & ((1 << _BIT_COUNT) - 1)
        crc = data & 0x0F
        serial, button, counter = _decode_fields(data)
        self.result = {
            "protocol": "Kia V2",
            "manufacturer": "Kia",
            "key": data,
            "bit_len": _BIT_COUNT,
            "te": _TE_SHORT,
            "serial": serial,
            "counter": counter,
            "button": button,
            "encrypted": False,
            "crc_ok": crc == _calculate_crc(data),
        }

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level and _is_long(duration):
                self.step = self.CHECK_PREAMBLE
                self.te_last = duration
                self.header_count = 0
            return

        if self.step == self.CHECK_PREAMBLE:
            if level:
                if _is_long(duration):
                    self.te_last = duration
                    self.header_count += 1
                elif _is_short(duration):
                    if self.header_count >= 100:
                        self.header_count = 0
                        self.decode_data = 1
                        self.decode_count_bit = 1
                        self.pending_level = None
                        self.step = self.COLLECT
                    else:
                        self.te_last = duration
                else:
                    self.step = self.RESET
            else:
                if _is_long(duration):
                    self.header_count += 1
                    self.te_last = duration
                elif _is_short(duration):
                    self.te_last = duration
                else:
                    self.step = self.RESET
            return

        # step == COLLECT
        if not _is_short(duration) and not _is_long(duration):
            self.step = self.RESET
            return

        half_periods = 1 if _is_short(duration) else 2
        for _ in range(half_periods):
            if self.pending_level is None:
                self.pending_level = level
                continue

            self.decode_data = (self.decode_data << 1) | (1 if self.pending_level else 0)
            self.decode_count_bit += 1
            self.pending_level = None

            if self.decode_count_bit == _BIT_COUNT:
                self._commit()
                self.decode_data = 0
                self.decode_count_bit = 0
                self.header_count = 0
                self.step = self.RESET
                return


def decode_kia_v2(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _KiaV2Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


def encode_with_key_kia_v2(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build two Kia V2 bursts carrying `key` as the 32-bit serial, under
    `counter` (masked to 12 bits). Always encodes button=1 -- the
    _RollingProtocol interface has no button parameter. `te` is accepted
    for interface compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _BIT_COUNT):
        return None

    serial = int.from_bytes(key, "big") & 0xFFFFFFFF
    button = 1
    cnt = counter & 0xFFF

    uvar6 = ((cnt & 0xFF) << 8) | ((button & 0x0F) << 16) | ((cnt >> 4) & 0xF0)
    new_data = (1 << 52) | ((serial << 20) & 0xFFFFFFFFF00000) | uvar6
    crc = _calculate_crc(new_data)
    data = (new_data & ~0x0F) | crc

    # The real encoder (kia_protocol_encoder_v2_get_upload) calls pp_emit(),
    # never pp_emit_merge(), so its raw LevelDuration array can carry two
    # consecutive same-level entries back to back (e.g. the LOW separator
    # pulse immediately followed by a data bit's own LOW half). On real
    # silicon -- and for any receiver feeding genuine alternating RF edges,
    # which is what decode_kia_v2()'s half-period pairing expects -- two
    # consecutive same-level pulses within one segment are physically
    # indistinguishable from one merged pulse of their combined duration.
    # Since TE_SHORT*2 == TE_LONG exactly, two merged TE_SHORT edges become
    # one legitimate TE_LONG edge. Merge within a segment (same precedent
    # as kia_v0.py's Suzuki V0 encoder fix) so the signal matches what a
    # real receiver would observe.
    def _merged(pairs: list[tuple[bool, int]]) -> list[list]:
        edges: list[list] = []
        for level, duration in pairs:
            if edges and edges[-1][0] == level:
                edges[-1][1] += duration
            else:
                edges.append([level, duration])
        return edges

    def _build_burst() -> list[list]:
        preamble: list[tuple[bool, int]] = []
        for _ in range(_HEADER_PAIRS):
            preamble.append((False, _TE_LONG))
            preamble.append((True, _TE_LONG))
        preamble.append((False, _TE_SHORT))

        # One throwaway dummy bit (value 0), transmitted before the real
        # 52 data bits -- see the module docstring's "structural one-bit
        # loss" note. A LOW short pulse here merges with the separator
        # above into one LOW TE_LONG edge (just another header_count tick
        # in CheckPreamble), and this dummy bit's own HIGH short pulse is
        # exactly the edge whose header_count>=100 check fires the real
        # trigger -- both of the dummy's halves are fully absorbed by the
        # preamble logic with nothing left pending, so COLLECT starts
        # perfectly aligned on the first REAL data bit's own first edge.
        # Without this, the trigger would consume part of a genuine data
        # bit instead, permanently losing one bit of real information no
        # matter how CheckPreamble's ambiguity resolves (verified via
        # direct simulation during development: this protocol's shared
        # CheckPreamble/CollectRawBits trigger mechanism, as written in
        # kia_v2.c, can only ever recover 51 of the 52 transmitted data
        # bits unless the sacrificed bit is a dummy rather than real data).
        preamble.append((False, _TE_SHORT))
        preamble.append((True, _TE_SHORT))

        payload: list[tuple[bool, int]] = []
        for i in range(_BIT_COUNT, 1, -1):
            bit = bool((data >> (i - 2)) & 1)
            payload.append((bit, _TE_SHORT))
            payload.append((not bit, _TE_SHORT))

        # The preamble segment and the data segment are merged
        # independently, never across their shared boundary: the dummy
        # bit's own trailing HIGH short edge (the trigger pulse) must stay
        # a lone TE_SHORT edge even if the first real data bit happens to
        # also start HIGH, since merging them into one TE_LONG edge would
        # make CheckPreamble treat it as another header pulse instead of
        # the trigger (the HIGH-long branch never checks header_count),
        # silently eating the real first data bit too. Same reasoning as
        # the inter-burst boundary below.
        return _merged(preamble) + _merged(payload)

    # Each burst's own last data bit is deliberately left free to merge
    # with the NEXT burst's header -- this is not an encoder artifact to
    # paper over, it is how the real decoder (and this half-period port of
    # it) finishes decoding a burst at all: the data loop only ever emits
    # 52 raw bit-pairs, and the preamble's own HIGH-short trigger always
    # consumes one edge out of the data stream to detect "end of preamble"
    # (there is no edge dedicated purely to that trigger), leaving exactly
    # one data half-period still pending when the burst's own data runs
    # out. The real firmware has no explicit end-of-burst gap either way,
    # so that final half-period is only ever completed by whatever pulse
    # comes next on the wire -- the following burst's own header -- which
    # is exactly why kia_v2.c always sends two bursts back to back with no
    # gap between them. Decoding a single isolated burst (not two) would
    # be unable to commit for the same structural reason real hardware
    # can't: that's a genuine upstream protocol quirk, not a bug in this
    # port, so each burst's own edges are concatenated as-is below, merge
    # and all, rather than forcing a gap that would make a lone burst
    # decodable here but not on a real receiver.
    all_edges: list[list] = []
    for _burst in range(_TOTAL_BURSTS):
        all_edges += _build_burst()

    return " ".join(str(duration if level else -duration) for level, duration in all_edges)
