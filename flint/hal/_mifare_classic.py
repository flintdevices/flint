"""MIFARE Classic Crypto1 cipher and raw-frame plumbing, shared by
RealNfcHAL (flint/hal/real/nfc.py) and tested standalone. Pure Python, no
I/O, no hardware -- the mock HAL does not need any of this (it decides
auth success by comparing key bytes directly; see flint/hal/mock/nfc.py).

Crypto1 itself -- the cipher, not flint's use of it -- is ported line by
line from Momentum's lib/nfc/helpers/crypto1.c (itself credited there to
https://github.com/RfidResearchGroup/proxmark3.git), per issue #224's
"our reference is the Flipper" instruction: this is a fixed, publicly
documented algorithm, not something to reconstruct from memory, since any
bit-level mistake here would silently fail to authenticate with a real
MIFARE Classic card even once the HAL's raw-frame transport (the part
actually flagged as a hardware unknown) works.
"""
from __future__ import annotations

from dataclasses import dataclass

_LF_POLY_ODD = 0x29CE5C
_LF_POLY_EVEN = 0x870804


def _bit(x: int, n: int) -> int:
    return (x >> n) & 1


def _bebit(x: int, n: int) -> int:
    return _bit(x, n ^ 24)


def _even_parity8(b: int) -> int:
    return bin(b & 0xFF).count("1") & 1


def _even_parity32(x: int) -> int:
    return bin(x & 0xFFFFFFFF).count("1") & 1


def _odd_parity8(b: int) -> int:
    return 1 - _even_parity8(b)


def _swap_endian32(x: int) -> int:
    return int.from_bytes((x & 0xFFFFFFFF).to_bytes(4, "big")[::-1], "big")


def crc_a(data: bytes) -> bytes:
    """ISO14443-3 CRC_A, init 0x6363, little-endian on the wire. Ports
    iso14443_crc_calculate() (type A) from Momentum's iso14443_crc.c
    byte-for-byte -- see that module's docstring on why this is a direct
    port rather than a from-memory reimplementation."""
    crc = 0x6363
    for raw_byte in data:
        b = raw_byte ^ (crc & 0xFF)
        b = (b ^ (b << 4)) & 0xFF
        crc = ((crc >> 8) ^ (b << 8) ^ (b << 3) ^ (b >> 4)) & 0xFFFF
    return bytes([crc & 0xFF, (crc >> 8) & 0xFF])


@dataclass
class Crypto1:
    """Two 24-bit LFSRs (odd/even), together the 48-bit Crypto1 state."""
    odd: int = 0
    even: int = 0


def crypto1_init(c: Crypto1, key: int) -> None:
    """Seeds `c` from a 48-bit key (big-endian, as MfClassicKey bytes)."""
    c.odd = 0
    c.even = 0
    for i in range(47, 0, -2):
        c.odd = ((c.odd << 1) | _bit(key, (i - 1) ^ 7)) & 0xFFFFFF
        c.even = ((c.even << 1) | _bit(key, i ^ 7)) & 0xFFFFFF


def _filter(x: int) -> int:
    f = (0xF22C0 >> (x & 0xF)) & 16
    f |= (0x6C9C0 >> ((x >> 4) & 0xF)) & 8
    f |= (0x3C8B0 >> ((x >> 8) & 0xF)) & 4
    f |= (0x1E458 >> ((x >> 12) & 0xF)) & 2
    f |= (0x0D938 >> ((x >> 16) & 0xF)) & 1
    return _bit(0xEC57E80A, f)


def crypto1_bit(c: Crypto1, inp: int, is_encrypted: bool) -> int:
    out = _filter(c.odd)
    feed = (out & 1) if is_encrypted else 0
    feed ^= 1 if inp else 0
    feed ^= _even_parity32(_LF_POLY_ODD & c.odd)
    feed ^= _even_parity32(_LF_POLY_EVEN & c.even)
    new_even = ((c.even << 1) | feed) & 0xFFFFFF
    c.odd, c.even = new_even, c.odd
    return out


def crypto1_byte(c: Crypto1, inp: int, is_encrypted: bool) -> int:
    out = 0
    for i in range(8):
        out |= crypto1_bit(c, _bit(inp, i), is_encrypted) << i
    return out & 0xFF


def crypto1_word(c: Crypto1, inp: int, is_encrypted: bool) -> int:
    out = 0
    for i in range(32):
        out |= crypto1_bit(c, _bebit(inp, i), is_encrypted) << (24 ^ i)
    return out & 0xFFFFFFFF


def crypto1_prng_successor(x: int, n: int) -> int:
    x = _swap_endian32(x)
    for _ in range(n):
        fb = (((x >> 16) ^ (x >> 18) ^ (x >> 19) ^ (x >> 21)) & 1)
        x = ((x >> 1) | (fb << 31)) & 0xFFFFFFFF
    return _swap_endian32(x)


def encrypt_reader_nonce(
    key: bytes, cuid: int, nt: bytes, nr: bytes,
) -> "tuple[bytes, list[bool], Crypto1]":
    """Builds the 8-byte {NR, AR} reader response to a tag's NT challenge.

    `key` is 6 bytes, `cuid` the tag's 4-byte UID as an int, `nt` the 4
    plain bytes the tag just answered with, `nr` 4 reader-chosen bytes
    (random in a real session; a test may pin it for determinism).

    Returns (8 encrypted bytes, 8 per-byte custom parity bits, the Crypto1
    state left running -- feed it to encrypt_plain_frame()/decrypt_bytes()
    for the block reads that follow in the same authenticated session).
    Ports crypto1_encrypt_reader_nonce() (non-nested case only; flint does
    not implement nested/offline auth) from Momentum's crypto1.c.
    """
    key_int = int.from_bytes(key, "big")
    nt_num = int.from_bytes(nt, "big")
    c = Crypto1()
    crypto1_init(c, key_int)
    crypto1_word(c, nt_num ^ cuid, False)

    out = bytearray(8)
    parity = [False] * 8
    for i in range(4):
        byte = crypto1_byte(c, nr[i], False) ^ nr[i]
        parity[i] = bool((_filter(c.odd) ^ _odd_parity8(nr[i])) & 1)
        out[i] = byte

    nt_num = crypto1_prng_successor(nt_num, 32)
    for i in range(4, 8):
        nt_num = crypto1_prng_successor(nt_num, 8)
        successor_byte = nt_num & 0xFF
        byte = crypto1_byte(c, 0, False) ^ successor_byte
        parity[i] = bool((_filter(c.odd) ^ _odd_parity8(successor_byte)) & 1)
        out[i] = byte

    return bytes(out), parity, c


def decrypt_reader_response(
    key: bytes, cuid: int, nt: bytes, cipher: bytes,
) -> "tuple[bool, bytes, Crypto1]":
    """Tag (Listener) side of the AUTH handshake's second message (issue
    #225's MIFARE Classic emulation): decrypts the reader's 8-byte
    {NR,AR} ciphertext against the tag's own NT challenge and checks AR
    against the expected crypto1_prng_successor(NT, 64) -- the tag's half
    of mutual authentication, mirroring what RealNfcHAL.
    mifare_classic_auth() already checks from the other side (there, by
    the physical exchange failing instead of an explicit compare -- here
    the tag must decide for itself whether to keep talking).

    Ports encrypt_reader_nonce()'s two loops in reverse, bit for bit:
    NR's 4 bytes used self-synchronizing feedback on the *plaintext* bit
    when the reader encrypted them (is_encrypted=False there, inp=plain
    bit); the receiver only has the ciphertext bit, so it feeds that back
    instead (is_encrypted=True here) -- crypto1_bit's feed reduces to the
    same value either way (out_bit ^ cipher_bit ^ poly = plain_bit ^
    poly, since cipher_bit = out_bit ^ plain_bit), which is exactly why
    Crypto1 lets a receiver resynchronize without ever learning the
    plaintext bit through a separate channel. AR's 4 bytes use the same
    no-feedback keystream mode as decrypt_bytes() -- consistent with
    encrypt_reader_nonce() itself never feeding AR's successor bytes back
    into the LFSR either.

    Returns (ar_matches, the 4 plain NR bytes, the running Crypto1 state
    -- valid either way: a wrong key still leaves *a* cipher running,
    just one the reader's own session will never agree with, so the
    caller should go silent rather than continue it)."""
    key_int = int.from_bytes(key, "big")
    nt_num = int.from_bytes(nt, "big")
    c = Crypto1()
    crypto1_init(c, key_int)
    crypto1_word(c, nt_num ^ cuid, False)

    nr = bytearray(4)
    for i in range(4):
        ks = crypto1_byte(c, cipher[i], True)
        nr[i] = ks ^ cipher[i]

    ar = bytearray(4)
    for i in range(4, 8):
        ks = crypto1_byte(c, 0, False)
        ar[i - 4] = ks ^ cipher[i]

    expected_ar = crypto1_prng_successor(nt_num, 64).to_bytes(4, "big")
    return bytes(ar) == expected_ar, bytes(nr), c


def tag_auth_response(c: Crypto1, nt: bytes) -> "tuple[bytes, list[bool]]":
    """Tag (Listener) side of the AUTH handshake's third message (AT):
    crypto1_prng_successor(NT, 96), encrypted the same no-feedback
    keystream way as AR in encrypt_reader_nonce() -- consistent with that
    function's own AR loop, and with RealNfcHAL.mifare_classic_auth()
    advancing its reader-side cipher by the same 32 bits (one
    crypto1_word(cipher, 0, False) call) right after receiving AT, since
    both sides must consume those bit-clocks even though neither flint
    side ever checks AT's content against the other (see that function's
    docstring) -- a stricter PCD (Proxmark3, a real reader) does check
    it, which is why the tag sends a correct one anyway. Mutates `c` in
    place; the 4 crypto1_byte() calls below already are that 32-bit
    advance, so the caller needs no extra step afterward."""
    nt_num = int.from_bytes(nt, "big")
    at_bytes = crypto1_prng_successor(nt_num, 96).to_bytes(4, "big")
    out = bytearray(4)
    parity = [False] * 4
    for i in range(4):
        ks = crypto1_byte(c, 0, False)
        parity[i] = bool((_filter(c.odd) ^ _odd_parity8(at_bytes[i])) & 1)
        out[i] = ks ^ at_bytes[i]
    return bytes(out), parity


def encrypt_plain_frame(c: Crypto1, plain: bytes) -> "tuple[bytes, list[bool]]":
    """Encrypts `plain` (a command + its CRC_A, already appended) under the
    keystream continuing from `c`'s current state, mutating `c` in place --
    one authenticated session's cipher keeps running across every command
    sent after auth, exactly like a real exchange. Returns (ciphertext,
    per-byte custom parity bits). Ports crypto1_encrypt()'s byte path
    (keystream=NULL) from Momentum's crypto1.c."""
    out = bytearray(len(plain))
    parity = [False] * len(plain)
    for i, b in enumerate(plain):
        out[i] = crypto1_byte(c, 0, False) ^ b
        parity[i] = bool((_filter(c.odd) ^ _odd_parity8(b)) & 1)
    return bytes(out), parity


def decrypt_bytes(c: Crypto1, data: bytes) -> bytes:
    """Decrypts `data` under the keystream continuing from `c`'s current
    state, mutating `c` in place. Ports crypto1_decrypt()'s byte path from
    Momentum's crypto1.c. Custom parity bits in the reply are not checked
    here (flint does not verify AT either -- see RealNfcHAL.
    mifare_classic_auth(): a wrong key is caught by the physical-layer
    exchange failing, same as Momentum's own poller)."""
    return bytes(crypto1_byte(c, 0, False) ^ b for b in data)


def pack_bits_with_parity(data: bytes, parity: "list[bool]") -> "tuple[list[int], int, int]":
    """Packs `data` bytes with one custom parity bit after each byte into a
    continuous LSB-first-per-byte raw bitstream, for a chip raw/bit-oriented
    transmit mode (ISO14443A_SETTINGS=0x01 + TRANSMIT_WITHOUT_CRC on the
    ST25R3916, the same register path already proven on real hardware for
    anticollision -- see RealNfcHAL._transceive_raw_with_parity()).

    Returns (fifo_bytes, full_bytes, trailing_bits) ready for
    RealNfcHAL._set_transmit_length(full_bytes, trailing_bits).
    """
    bits: list[int] = []
    for b, p in zip(data, parity):
        for k in range(8):
            bits.append((b >> k) & 1)
        bits.append(1 if p else 0)
    fifo: list[int] = []
    for i in range(0, len(bits), 8):
        chunk = bits[i:i + 8]
        byte = 0
        for k, bit in enumerate(chunk):
            byte |= bit << k
        fifo.append(byte)
    return fifo, len(bits) // 8, len(bits) % 8


# ---------------------------------------------------------------------------
# Sector/block layout -- an intrinsic property of the chip family (not
# business logic), shared by the real/mock HAL and tools/nfc/_classic.py's
# dictionary-attack orchestration. 1K/Mini: every sector is 4 blocks. 4K:
# the first 32 sectors are 4 blocks each (128 blocks), the last 8 are 16
# blocks each (128 blocks) -- 256 blocks total.
# ---------------------------------------------------------------------------
BLOCK_COUNTS = {"1K": 64, "4K": 256, "Mini": 20}

# SAK -> total block count, for the SAK values tools/nfc/nfc.py's
# _SAK_FAMILY already recognises as a MIFARE Classic variant.
SAK_BLOCK_COUNTS = {0x08: 64, 0x09: 20, 0x18: 256, 0x28: 64, 0x38: 256}


def block_count_for_sak(sak: "int | None") -> "int | None":
    return SAK_BLOCK_COUNTS.get(sak) if sak is not None else None


def sector_count(block_count: int) -> int:
    if block_count == 64:
        return 16
    if block_count == 256:
        return 40
    if block_count == 20:
        return 5
    raise ValueError(f"unsupported MIFARE Classic block_count: {block_count}")


def sector_first_block(sector: int, block_count: int) -> int:
    if block_count == 256 and sector >= 32:
        return 128 + (sector - 32) * 16
    return sector * 4


def sector_block_count(sector: int, block_count: int) -> int:
    return 16 if (block_count == 256 and sector >= 32) else 4


def sector_for_block(block: int, block_count: int) -> int:
    if block_count == 256 and block >= 128:
        return 32 + (block - 128) // 16
    return block // 4


def sector_trailer_block(sector: int, block_count: int) -> int:
    return sector_first_block(sector, block_count) + sector_block_count(sector, block_count) - 1


def unpack_data_bytes(fifo_bytes: "list[int]", n_data_bytes: int) -> "list[int]":
    """Reverses pack_bits_with_parity() on receive, dropping the parity bit
    after every 8 data bits. Returns as many data bytes as the input
    actually covers (fewer than `n_data_bytes` if the raw bitstream was
    short)."""
    bits: list[int] = []
    for byte in fifo_bytes:
        for k in range(8):
            bits.append((byte >> k) & 1)
    out: list[int] = []
    for i in range(n_data_bytes):
        group = bits[i * 9: i * 9 + 8]
        if len(group) < 8:
            break
        byte = 0
        for k, bit in enumerate(group):
            byte |= bit << k
        out.append(byte)
    return out
