"""PSA (Peugeot/Citroen) Mode 0x36 key-space search engine (issue #275,
ProtoPirate port).

Ported from ProtoPirate's protocols/bruteforce_core.c +
protocols/psa_crypto_bf.c + protocols/psa_crypto.c. Given a captured
PSA frame's public Key1/Key2 wire values (no secret needed -- these
are exactly what `tools.rf.subghz_protocols.psa.decode_psa()` already
reports for an undecodable Mode 0x36 frame), this searches two disjoint
24-bit "working key" subspaces the real firmware's own comment calls
out as its only Mode 0x36 answer ("TEA BF deferred - use Brute force in
receiver info" -- there is no secret keystore anywhere for this
protocol, see psa.py's module docstring): BF1 derives a 4-word TEA
working key from a counter via a fixed key schedule and two TEA
sub-encryptions, BF2 XORs a second fixed key schedule directly with the
counter. Both subspaces are the same size (0x01000000 = 16,777,216
candidates), decrypting the frame's TEA ciphertext once per candidate
and checking a bit-position+checksum gate (BF1: an 8-bit additive
checksum; BF2: a CRC16) before accepting a match.

This is an exhaustive, CPU-bound search -- ported faithfully (same two
ranges, same per-candidate gate, same 4096-candidate progress
granularity) rather than optimized beyond what pure Python allows; the
real firmware itself only makes this practical with `-O3`
loop-unrolling in C. `run()` takes `cancel`/`on_progress` callbacks
(not a shared mutable struct, unlike the origin's `BruteForceState`)
so the calling tool's worker thread owns all UI-visible state, and
accepts override `bf1_range`/`bf2_range` tuples purely so tests can
inject a small window instead of the full 16.7M-candidate range.

Reuses the already-ported TEA primitives from psa.py
(`psa_tea_encrypt`, `_tea_crc`, `_unpack_tea_result_to_buffer`,
`_setup_byte_buffer`, `_BF1_KEY_SCHEDULE`, `_BF1_CONST_U4/U5`) rather
than re-deriving them -- `bruteforce_tea_build_schedule` /
`bruteforce_tea_encrypt_with_schedule` (BF1's own precomputed-schedule
fast path) and `bruteforce_tea_decrypt` (the actual TEA *decrypt*
direction, structurally different from `psa_tea_encrypt`'s encrypt
loop -- sum starts at its final value and counts down) are new here,
since neither exists anywhere else in this registry.
"""
from __future__ import annotations

from typing import Callable

from tools.rf.subghz_protocols.psa import (
    _BF1_CONST_U4,
    _BF1_CONST_U5,
    _BF1_KEY_SCHEDULE,
    _setup_byte_buffer,
    _tea_crc,
    _unpack_tea_result_to_buffer,
)

STATUS_IDLE = 0
STATUS_RUNNING = 1
STATUS_FOUND = 2
STATUS_NOT_FOUND = 3
STATUS_CANCELLED = 4

_TEA_DELTA = 0x9E3779B9
_TEA_ROUNDS = 32

_BF2_KEY_SCHEDULE = (0x4039C240, 0xEDA92CAB, 0x4306C02A, 0x02192A04)

_BF1_START = 0x23000000
_BF1_END = 0x24000000
_BF2_START = 0xF3000000
_BF2_END = 0xF4000000

_PROGRESS_INTERVAL = 4096


def _u32(x: int) -> int:
    return x & 0xFFFFFFFF


def _tea_build_schedule(key: tuple[int, int, int, int]) -> tuple[list[int], list[int]]:
    """bruteforce_tea_build_schedule, transliterated exactly."""
    s0 = [0] * _TEA_ROUNDS
    s1 = [0] * _TEA_ROUNDS
    for i in range(_TEA_ROUNDS):
        sum0 = _u32(i * _TEA_DELTA)
        sum1 = _u32((i + 1) * _TEA_DELTA)
        s0[i] = _u32(key[sum0 & 3] + sum0)
        s1[i] = _u32(key[(sum1 >> 11) & 3] + sum1)
    return s0, s1


def _tea_encrypt_with_schedule(v0: int, v1: int, schedule: tuple[list[int], list[int]]) -> tuple[int, int]:
    """bruteforce_tea_encrypt_with_schedule, transliterated exactly."""
    s0, s1 = schedule
    a, b = _u32(v0), _u32(v1)
    for i in range(_TEA_ROUNDS):
        a = _u32(a + (s0[i] ^ _u32(_u32((b >> 5) ^ _u32(b << 4)) + b)))
        b = _u32(b + (s1[i] ^ _u32(_u32((a >> 5) ^ _u32(a << 4)) + a)))
    return a, b


def _tea_decrypt(v0: int, v1: int, key: tuple[int, int, int, int]) -> tuple[int, int]:
    """bruteforce_tea_decrypt, transliterated exactly -- sum starts at its
    final (post-32-round) value and counts down, the inverse of the TEA
    encrypt loop's ascending sum."""
    a, b = _u32(v0), _u32(v1)
    k = key
    sum_ = _u32(_TEA_DELTA * _TEA_ROUNDS)
    for _i in range(_TEA_ROUNDS):
        temp = _u32(k[(sum_ >> 11) & 3] + sum_)
        sum_ = _u32(sum_ - _TEA_DELTA)
        b = _u32(b - (temp ^ _u32(_u32((a >> 5) ^ _u32(a << 4)) + a)))
        temp = _u32(k[sum_ & 3] + sum_)
        a = _u32(a - (temp ^ _u32(_u32((b >> 5) ^ _u32(b << 4)) + b)))
    return a, b


def _crc16_bf2(data: bytes) -> int:
    """psa_crypto_crc16_bf2, transliterated exactly (poly 0x8005, MSB-first,
    init 0 -- unrelated to _crc16 in ford_v1.py's CCITT poly 0x1021)."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x8005) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF
    return crc & 0xFFFF


def _prepare_tea_data(buffer: bytearray) -> tuple[int, int]:
    """psa_crypto_prepare_tea_data, transliterated exactly."""
    w0 = (buffer[3] << 16) | (buffer[2] << 24) | (buffer[4] << 8) | buffer[5]
    w1 = (buffer[7] << 16) | (buffer[6] << 24) | (buffer[8] << 8) | buffer[9]
    return _u32(w0), _u32(w1)


def _fill_result_from_buffer(buffer: bytearray) -> dict:
    """bruteforce_fill_state_from_buffer, transliterated exactly."""
    button = (buffer[5] >> 4) & 0xF
    serial = (buffer[3] << 8) | (buffer[2] << 16) | buffer[4]
    counter = (buffer[7] << 8) | (buffer[6] << 16) | buffer[8] | ((buffer[5] & 0xF) << 24)
    crc = buffer[9]
    return {
        "decrypted_button": button,
        "decrypted_serial": serial & 0xFFFFFF,
        "decrypted_counter": counter & 0xFFFFFFF,
        "decrypted_crc": crc,
        "decrypted_seed": serial & 0xFFFFFF,
        "decrypted_type": 0x36,
    }


def run(
    key1: int,
    key2: int,
    *,
    cancel: Callable[[], bool] = lambda: False,
    on_progress: Callable[[int, int], None] | None = None,
    bf1_range: tuple[int, int] = (_BF1_START, _BF1_END),
    bf2_range: tuple[int, int] = (_BF2_START, _BF2_END),
) -> dict:
    """psa_brute_force_run, transliterated: search BF1 then (if not found
    and not cancelled) BF2. `cancel()` is polled every candidate (same as
    the origin's per-iteration `state->cancel` check) so a cancellation
    request is never more than one candidate late."""
    key1_low = key1 & 0xFFFFFFFF
    key1_high = (key1 >> 32) & 0xFFFFFFFF
    buffer = _setup_byte_buffer(key1_low, key1_high, key2)
    w0, w1 = _prepare_tea_data(buffer)

    bf1_start, bf1_end = bf1_range
    bf2_start, bf2_end = bf2_range
    total = (bf1_end - bf1_start) + (bf2_end - bf2_start)

    bf1_schedule = _tea_build_schedule(_BF1_KEY_SCHEDULE)

    for counter in range(bf1_start, bf1_end):
        if cancel():
            return {"status": STATUS_CANCELLED, "progress_current": counter - bf1_start,
                    "progress_total": total}
        if on_progress is not None and (counter & (_PROGRESS_INTERVAL - 1)) == 0:
            on_progress(counter - bf1_start, total)

        wk2, wk3 = _tea_encrypt_with_schedule(_BF1_CONST_U4, counter, bf1_schedule)
        wk0, wk1 = _tea_encrypt_with_schedule(_u32((counter << 8) | 0x0E), _BF1_CONST_U5, bf1_schedule)
        working_key = (wk0, wk1, wk2, wk3)

        dec_v0, dec_v1 = _tea_decrypt(w0, w1, working_key)

        if (counter & 0xFFFFFF) == (dec_v0 >> 8):
            crc = _tea_crc(dec_v0, dec_v1)
            if crc == (dec_v1 & 0xFF):
                _unpack_tea_result_to_buffer(buffer, dec_v0, dec_v1)
                result = _fill_result_from_buffer(buffer)
                result["status"] = STATUS_FOUND
                result["progress_current"] = counter - bf1_start
                result["progress_total"] = total
                return result

    if on_progress is not None:
        on_progress(bf1_end - bf1_start, total)

    for counter in range(bf2_start, bf2_end):
        if cancel():
            return {"status": STATUS_CANCELLED,
                    "progress_current": (bf1_end - bf1_start) + (counter - bf2_start),
                    "progress_total": total}
        if on_progress is not None and (counter & (_PROGRESS_INTERVAL - 1)) == 0:
            on_progress((bf1_end - bf1_start) + (counter - bf2_start), total)

        working_key = (
            _u32(_BF2_KEY_SCHEDULE[0] ^ counter),
            _u32(_BF2_KEY_SCHEDULE[1] ^ counter),
            _u32(_BF2_KEY_SCHEDULE[2] ^ counter),
            _u32(_BF2_KEY_SCHEDULE[3] ^ counter),
        )
        dec_v0, dec_v1 = _tea_decrypt(w0, w1, working_key)

        if (counter & 0xFFFFFF) == (dec_v0 >> 8):
            _unpack_tea_result_to_buffer(buffer, dec_v0, dec_v1)
            crc_buffer = bytes((
                (dec_v0 >> 24) & 0xFF,
                (dec_v0 >> 8) & 0xFF,
                (dec_v0 >> 16) & 0xFF,
                dec_v0 & 0xFF,
                (dec_v1 >> 24) & 0xFF,
                (dec_v1 >> 16) & 0xFF,
            ))
            crc16 = _crc16_bf2(crc_buffer)
            expected_crc = dec_v1 & 0xFFFF
            if crc16 == expected_crc:
                result = _fill_result_from_buffer(buffer)
                result["status"] = STATUS_FOUND
                result["progress_current"] = (bf1_end - bf1_start) + (counter - bf2_start)
                result["progress_total"] = total
                return result

    return {"status": STATUS_NOT_FOUND, "progress_current": total, "progress_total": total}
