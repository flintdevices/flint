"""HITAG2 stream cipher — BCM rolling-key authenticator (Fiat V1 / Renault V1
keyfobs): 48-bit LFSR + 5x4 filter network, 32-bit challenge/response.

Ported from ProtoPirate's `protocols/fiat_v1.c`
(fiat_v1_bcm_generate_authenticator and its filter/feedback/shift helpers).
Pure function, no hardware/HAL dependency — see
docs/superpowers/plans/2026-12-04-protopirate-port.md, issue #243.
"""

_FEEDBACK_MASKS = (0xB3, 0x80, 0x83, 0x22, 0x00, 0x73)


def _byte_bit(byte: int, bit: int) -> int:
    return (byte >> bit) & 1


def _truth(table: int, index: int) -> int:
    return (table >> index) & 1


def _filter_index(a: int, b: int, c: int, d: int) -> int:
    return (a << 3) | (b << 2) | (c << 1) | d


def _filter(state: bytes) -> int:
    group = _truth(0x2C79, _filter_index(
        _byte_bit(state[0], 1), _byte_bit(state[0], 2), _byte_bit(state[0], 4), _byte_bit(state[0], 5)))
    group |= _truth(0x6671, _filter_index(
        _byte_bit(state[1], 0), _byte_bit(state[1], 1), _byte_bit(state[1], 3), _byte_bit(state[1], 7))) << 1
    group |= _truth(0x6671, _filter_index(
        _byte_bit(state[3], 5), _byte_bit(state[2], 0), _byte_bit(state[2], 2), _byte_bit(state[2], 6))) << 2
    group |= _truth(0x6671, _filter_index(
        _byte_bit(state[4], 6), _byte_bit(state[3], 0), _byte_bit(state[3], 2), _byte_bit(state[3], 3))) << 3
    group |= _truth(0x2C79, _filter_index(
        _byte_bit(state[5], 1), _byte_bit(state[5], 3), _byte_bit(state[5], 4), _byte_bit(state[4], 5))) << 4
    return _truth(0x7907287B, group)


def _parity8(value: int) -> int:
    value ^= value >> 4
    value ^= value >> 2
    value ^= value >> 1
    return value & 1


def _feedback(state: bytes) -> int:
    fb = 0
    for i in range(6):
        fb ^= _parity8(state[i] & _FEEDBACK_MASKS[i])
    return fb & 1


def _shift(state: bytearray, input_bit: int) -> None:
    for i in range(5):
        state[i] = ((state[i] << 1) | (state[i + 1] >> 7)) & 0xFF
    state[5] = ((state[5] << 1) | (input_bit & 1)) & 0xFF


def _input_bit_u32_be(value: int, index: int) -> int:
    return (value >> (31 - index)) & 1


def _input_bit_bytes_be(data: bytes, index: int) -> int:
    return (data[index >> 3] >> (7 - (index & 7))) & 1


def generate_authenticator(uid: int, button: int, control: int, key: bytes, epoch: int) -> int:
    """32-bit BCM authenticator for a given (uid, button, control, epoch).
    `key` is the 6-byte HITAG2 key; `uid` is the 32-bit keyfob serial."""
    state = bytearray((
        (uid >> 24) & 0xFF, (uid >> 16) & 0xFF, (uid >> 8) & 0xFF, uid & 0xFF,
        key[4], key[5],
    ))

    iv = ((epoch & 0x3FFFF) << 14) | ((control & 0x03FF) << 4) | (button & 0x0F)

    for i in range(32):
        bit = _input_bit_u32_be(iv, i) ^ _input_bit_bytes_be(key, i) ^ _filter(bytes(state))
        _shift(state, bit)

    authenticator = 0
    for _ in range(32):
        authenticator = ((authenticator << 1) | _filter(bytes(state))) & 0xFFFFFFFF
        _shift(state, _feedback(bytes(state)))
    return authenticator
