"""RealNfcHAL bring-up + NFC-A scan tests — no hardware.

Uses FakeSt25r3916, a small command-driven simulator of the chip + an
optional virtual tag, built to drive RealNfcHAL's real SPI/register/FIFO/IRQ
code paths (not a mock of RealNfcHAL itself). Exercises the exact bring-up
and NFC-A (ISO14443A) discovery/anticollision/select/halt sequence ported
from the vendor St25r3916Driver, validated on real CardputerZero hardware
(SP3 Passo 1/2, 2026-09-25): identity=0x2A, and a live physical tag scanned
end to end.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import copy
import time

import pytest

from flint.hal import _mifare_classic
from flint.hal.boards.profile import NfcPins
from flint.hal.cap_descriptor import CapOverlay
from flint.hal.mock.ext5v import MockExt5vPower
from flint.hal.mock.linux_gpio import MockLinuxGpio
from flint.hal.real.nfc import RealNfcHAL

_ZERO_NFC_PINS = NfcPins(
    spi_bus=0, spi_dev=2, cs_pin=-1, irq_pin=23,
    spi_mode=1, spi_speed_hz=5_000_000, power_strategy="cc1101_nfc",
    overlay=CapOverlay(name="spi0-spidev2-gpio22-overlay",
                        dtbo_path="/boot/firmware/overlays/spi0-spidev2-gpio22-overlay.dtbo"),
    ext5v=True,
)

_IRQ_RX_END          = 0x10000000
_IRQ_NO_RESPONSE     = 0x00400000
_IRQ_FIELD_GUARD_DONE = 0x00020000
_IRQ_TX_END          = 0x08000000

_REG_FIFO_STATUS1 = 0x1E
_REG_IC_IDENTITY  = 0x3F
_REG_AUX_DISPLAY  = 0x31
_REG_MAIN_INTERRUPT = 0x1A
_REG_ERROR_WAKEUP_IRQ = 0x1C
_REG_PASSIVE_TARGET_IRQ = 0x1D


class FakeSt25r3916:
    """Command-driven fake: reacts to the exact SPI byte sequences RealNfcHAL
    sends, optionally simulating a single-cascade-level NFC-A tag."""

    def __init__(self, irq_pin: int, gpio, identity: int = 0x2A, tag: "dict | None" = None) -> None:
        self._irq_pin = irq_pin
        self._gpio = gpio
        self.identity = identity
        self.tag = tag  # {"uid": [4 bytes], "atqa": [2 bytes], "sak": int}
        self.regs: dict[int, int] = {}
        self.regs_b: dict[int, int] = {}
        self._irq_main16 = 0
        self._irq_error8 = 0
        self._irq_passive8 = 0
        self._fifo_read: list[int] = []
        self._last_tx: list[int] = []
        self._iso_dep_last_key: "str | None" = None
        # ISO 14443-4 block-number tracking: a real card only advances a
        # chained response when our R(ACK) carries the PCD's *current* block
        # number (the I-block number we sent, toggled once per received
        # block). A wrong number reads as "retransmit", so the card resends
        # the previous fragment instead of the next one.
        self._iso_dep_expected_r_bn = 0
        self._iso_dep_last_frame: "list[int] | None" = None
        # ISO-DEP I/R/S-block byte patterns overlap plain ISO14443-3 command
        # bytes (e.g. SELECT's 0x93 has the same top 2 bits as an R-block);
        # only route to the ISO-DEP simulation once RATS has actually
        # succeeded for this session, same as a real tag would only accept
        # blocks after RATS.
        self._iso_dep_active = False
        # MIFARE Classic simulation: set once AUTH (0x60/0x61) is answered,
        # consumed by the raw 9-byte {NR,AR} frame and every READ_BLOCK
        # frame after it. tag["classic_key"] (6 bytes) and
        # tag["classic_blocks"] ({block: 16 bytes}) opt a tag into this.
        self._mf_nt: "bytes | None" = None
        self._mf_tag_cipher: "_mifare_classic.Crypto1 | None" = None
        self.write_aux_def_snapshots: list[int] = []
        self.opened_with: "tuple[int, int] | None" = None
        self.mode = -1
        self.max_speed_hz = -1
        self.bits_per_word = -1
        self.calls: list[list[int]] = []

    def open(self, bus: int, device: int) -> None:
        self.opened_with = (bus, device)

    # -- SPI dispatch ----------------------------------------------------- #

    def xfer2(self, data: list[int]) -> list[int]:
        self.calls.append(list(data))
        op = data[0]

        if op == 0x80:  # LOAD_FIFO
            self._last_tx = data[1:]
            return [0] * len(data)
        if op == 0x9F:  # READ_FIFO
            n = len(data) - 1
            out = (self._fifo_read + [0] * n)[:n]
            self._fifo_read = self._fifo_read[n:]
            return [0] + out
        if op == 0xFB:  # SPACE_B_ACCESS
            inner = data[1]
            if inner & 0x40:
                addr = inner & 0x3F
                return [0, 0, self.regs_b.get(addr, 0)]
            addr = inner & 0x3F
            self.regs_b[addr] = data[2]
            return [0, 0, 0]
        if 0x40 <= op <= 0x7F:  # register read
            addr = op & 0x3F
            return [0] + [self._read_reg_byte(addr + i) for i in range(len(data) - 1)]
        if 0x00 <= op <= 0x3F:  # register write (auto-increment)
            for i, v in enumerate(data[1:]):
                self.regs[op + i] = v
            return [0] * len(data)

        self._handle_command(op)
        return [0] * len(data)

    def _read_reg_byte(self, addr: int) -> int:
        if addr == _REG_MAIN_INTERRUPT:
            return (self._irq_main16 >> 8) & 0xFF
        if addr == _REG_MAIN_INTERRUPT + 1:
            v = self._irq_main16 & 0xFF
            self._irq_main16 = 0
            self._maybe_clear_gpio()
            return v
        if addr == _REG_ERROR_WAKEUP_IRQ:
            v = self._irq_error8
            self._irq_error8 = 0
            self._maybe_clear_gpio()
            return v
        if addr == _REG_PASSIVE_TARGET_IRQ:
            v = self._irq_passive8
            self._irq_passive8 = 0
            self._maybe_clear_gpio()
            return v
        if addr == _REG_FIFO_STATUS1:
            return min(len(self._fifo_read), 0xFF)
        if addr == _REG_FIFO_STATUS1 + 1:
            return 0
        if addr == _REG_AUX_DISPLAY:
            return 0x30  # osc_ok + tx_on always set, matches confirmed device log
        if addr == _REG_IC_IDENTITY:
            return self.identity
        return self.regs.get(addr, 0)

    def _maybe_clear_gpio(self) -> None:
        if self._irq_main16 == 0 and self._irq_error8 == 0 and self._irq_passive8 == 0:
            self._gpio.set_input(self._irq_pin, False)

    def _set_irq(self, flag: int) -> None:
        self._irq_main16 |= (flag >> 16) & 0xFFFF
        self._irq_error8 |= (flag >> 8) & 0xFF
        self._irq_passive8 |= flag & 0xFF
        self._gpio.set_input(self._irq_pin, True)

    def _field_on(self) -> bool:
        return bool(self.regs.get(0x02, 0) & 0x08)  # OP_CONTROL.tx_en

    def _handle_command(self, op: int) -> None:
        # A passive tag is powered by the reader's field: with the transmitter
        # off it cannot answer anything.
        if op in (0xC7, 0xC5, 0xC4) and self.tag is not None and not self._field_on():
            if not (op == 0xC4 and self._last_tx[:2] == [0x50, 0x00]):
                self._set_irq(_IRQ_NO_RESPONSE)
                return
        if op == 0xC8:  # INITIAL_FIELD_ON
            # Real hardware sets OP_CONTROL.tx_en autonomously as part of its
            # collision-avoidance field-on sequence — host software never
            # writes this bit directly (RealNfcHAL only verifies it stuck).
            self.regs[0x02] = self.regs.get(0x02, 0) | 0x08  # _OP_TRANSMITTER
            self._set_irq(_IRQ_FIELD_GUARD_DONE)
            return
        if op == 0xDB:  # CLEAR_FIFO
            self._fifo_read = []
            return
        if op == 0xC7:  # TRANSMIT_WUPA
            if self.tag is None:
                self._set_irq(_IRQ_NO_RESPONSE)
                return
            self._fifo_read = list(self.tag["atqa"])
            self._set_irq(_IRQ_RX_END)
            return
        if op == 0xC5:  # TRANSMIT_WITHOUT_CRC: anticollision, or (settings=0x01
                         # raw mode reused for) a MIFARE Classic custom-parity frame.
            classic = self._handle_classic_raw_frame()
            if classic is not None:
                return
            if self.tag is None:
                self._set_irq(_IRQ_NO_RESPONSE)
                return
            uid = self.tag["uid"]
            bcc = 0
            for b in uid:
                bcc ^= b
            self._fifo_read = list(uid) + [bcc]
            self._set_irq(_IRQ_RX_END)
            return
        if op == 0xC4:  # TRANSMIT_WITH_CRC (select, halt, Type2 READ/WRITE, ISO-DEP)
            if self._last_tx[:1] in ([0x60], [0x61]) and len(self._last_tx) == 2:  # MF AUTH
                key = (self.tag or {}).get("classic_key")
                if not key:
                    self._set_irq(_IRQ_NO_RESPONSE)
                    return
                self._mf_nt = bytes([0x12, 0x34, 0x56, 0x78])  # fixed for determinism
                self._mf_tag_cipher = None
                self._fifo_read = list(self._mf_nt)
                self._set_irq(_IRQ_RX_END)
                return
            if self._last_tx[:2] == [0x50, 0x00]:
                self._iso_dep_active = False
                self._set_irq(_IRQ_TX_END)
                return
            if self._last_tx[:1] == [0x60]:  # Type2 GET_VERSION (NTAG21x / Ultralight EV1 only)
                version = (self.tag or {}).get("version")
                if not version:
                    self._set_irq(_IRQ_NO_RESPONSE)   # older tags NAK; the chip sees no valid frame
                    return
                self._fifo_read = list(version)
                self._set_irq(_IRQ_RX_END)
                return
            if self._last_tx[:1] == [0x30] and len(self._last_tx) >= 2:  # Type2 READ(page)
                page = self._last_tx[1]
                pages = (self.tag or {}).get("pages")
                if not pages:
                    self._set_irq(_IRQ_NO_RESPONSE)
                    return
                if page in (self.tag or {}).get("read_nak_pages", ()):
                    self._set_irq(_IRQ_NO_RESPONSE)
                    return
                data: list[int] = []
                for p in range(page, page + 4):
                    data.extend(pages.get(p, [0, 0, 0, 0]))
                self._fifo_read = data
                self._set_irq(_IRQ_RX_END)
                return
            if self._last_tx[:1] == [0xA2] and len(self._last_tx) >= 6:  # Type2 WRITE(page, 4 bytes)
                self.write_aux_def_snapshots.append(self.regs.get(0x0A, 0))
                pages = (self.tag or {}).get("pages")
                if pages is None:
                    self._set_irq(_IRQ_NO_RESPONSE)
                    return
                page = self._last_tx[1]
                if page in (self.tag or {}).get("write_nak_pages", ()):
                    self._fifo_read = [0x00]  # a real NAK: some non-0xA nibble
                    self._set_irq(_IRQ_RX_END)
                    return
                pages[page] = self._last_tx[2:6]
                self._fifo_read = [0x0A]  # 4-bit ACK, modelled here as a single byte
                self._set_irq(_IRQ_RX_END)
                return
            if self._last_tx[:1] == [0xE0]:  # RATS
                ats = (self.tag or {}).get("ats")
                if not ats:
                    self._set_irq(_IRQ_NO_RESPONSE)
                    return
                self._iso_dep_active = True
                self._fifo_read = list(ats) + [0, 0]
                self._set_irq(_IRQ_RX_END)
                return
            if self._iso_dep_active and (self.tag or {}).get("iso_dep"):
                self._handle_iso_dep_block()
                return
            if self.tag is None:
                self._set_irq(_IRQ_NO_RESPONSE)
                return
            self._fifo_read = [self.tag["sak"], 0x00, 0x00]
            self._set_irq(_IRQ_RX_END)
            return

    def _handle_classic_raw_frame(self) -> "bool | None":
        """Dispatches a raw (ISO14443A_SETTINGS no_tx_par|no_rx_par = 0xC0)
        TRANSMIT_WITHOUT_CRC call to the MIFARE Classic simulation below, by
        the exact byte/bit count RealNfcHAL asked to transmit (read back
        from the TRANSMIT_BYTES1 register pair it wrote via
        _set_transmit_length) -- 9 full bytes for the {NR,AR} auth
        response, 4 bytes + 4 trailing bits for a READ_BLOCK command.
        Returns None (handle as ordinary anticollision instead, which uses
        the antcl bit, 0x01, a different value) for anything else."""
        if self.regs.get(0x05, 0) != 0xC0:
            return None
        raw16 = (self.regs.get(0x22, 0) << 8) | self.regs.get(0x23, 0)
        full_bytes, trailing_bits = raw16 >> 3, raw16 & 7
        if full_bytes == 9 and trailing_bits == 0:
            self._mf_handle_auth_response()
            return True
        if full_bytes == 4 and trailing_bits == 4:
            self._mf_handle_read_block()
            return True
        return None

    def _mf_handle_auth_response(self) -> None:
        key = (self.tag or {}).get("classic_key")
        if not key or self._mf_nt is None:
            self._set_irq(_IRQ_NO_RESPONSE)
            return
        received = _mifare_classic.unpack_data_bytes(self._last_tx, 8)
        if len(received) != 8:
            self._set_irq(_IRQ_NO_RESPONSE)
            return
        cuid = int.from_bytes(bytes(self.tag["uid"][-4:]), "big")
        tag_cipher = _mifare_classic.Crypto1()
        _mifare_classic.crypto1_init(tag_cipher, int.from_bytes(key, "big"))
        nt_num = int.from_bytes(self._mf_nt, "big")
        _mifare_classic.crypto1_word(tag_cipher, nt_num ^ cuid, False)
        # Bit-serial, data-coupled decrypt of NR -- see
        # test_mifare_classic_crypto.py's _tag_side_decrypt_data_coupled
        # for why this differs from the self-clocking decrypt used for
        # everything after auth.
        for enc_byte in received[:4]:
            for bitpos in range(8):
                ks_bit = _mifare_classic._filter(tag_cipher.odd)
                plain_bit = ((enc_byte >> bitpos) & 1) ^ ks_bit
                _mifare_classic.crypto1_bit(tag_cipher, plain_bit, False)
        nt_succ = _mifare_classic.crypto1_prng_successor(nt_num, 32)
        expected_ar = bytearray(4)
        for i in range(4):
            nt_succ = _mifare_classic.crypto1_prng_successor(nt_succ, 8)
            expected_ar[i] = _mifare_classic.crypto1_byte(tag_cipher, 0, False) ^ (nt_succ & 0xFF)
        if bytes(expected_ar) != bytes(received[4:]):
            self._set_irq(_IRQ_NO_RESPONSE)  # wrong key: the tag stays silent
            return
        at_enc, at_parity = _mifare_classic.encrypt_plain_frame(tag_cipher, bytes(4))
        fifo, _full, _trailing = _mifare_classic.pack_bits_with_parity(at_enc, at_parity)
        self._mf_tag_cipher = tag_cipher
        self._fifo_read = fifo
        self._set_irq(_IRQ_RX_END)

    def _mf_handle_read_block(self) -> None:
        if self._mf_tag_cipher is None:
            self._set_irq(_IRQ_NO_RESPONSE)
            return
        received = _mifare_classic.unpack_data_bytes(self._last_tx, 4)
        if len(received) != 4:
            self._set_irq(_IRQ_NO_RESPONSE)
            return
        plain_cmd = _mifare_classic.decrypt_bytes(self._mf_tag_cipher, bytes(received))
        block = plain_cmd[1]
        blocks = (self.tag or {}).get("classic_blocks", {})
        data = blocks.get(block)
        if data is None or _mifare_classic.crc_a(plain_cmd[:2]) != plain_cmd[2:]:
            self._set_irq(_IRQ_NO_RESPONSE)
            return
        plain_reply = data + _mifare_classic.crc_a(data)
        enc, parity = _mifare_classic.encrypt_plain_frame(self._mf_tag_cipher, plain_reply)
        fifo, _full, _trailing = _mifare_classic.pack_bits_with_parity(enc, parity)
        self._fifo_read = fifo
        self._set_irq(_IRQ_RX_END)

    def _handle_iso_dep_block(self) -> None:
        """Simulates an ISO-DEP tag's side of an I/R/S-block exchange: for a
        fresh I-block (a C-APDU), looks up the scripted reply queue for that
        exact command; for an R/S-block (our ACK of a chained/WTX reply),
        continues popping the same queue. `iso_dep["script"]` maps a hex
        C-APDU to a list of raw block byte-lists (PCB + body, no CRC) to
        emit in order across repeated calls."""
        script = self.tag["iso_dep"]["script"]
        block_type = self._last_tx[0] & 0xC0
        if block_type == 0x00:  # I-block: a fresh C-APDU
            key = bytes(self._last_tx[1:]).hex()
            self._iso_dep_last_key = key
            self._iso_dep_expected_r_bn = (self._last_tx[0] & 1) ^ 1
        else:
            key = self._iso_dep_last_key
        if block_type == 0x80:  # R-block: our ACK of a chained fragment
            if (self._last_tx[0] & 1) != self._iso_dep_expected_r_bn and self._iso_dep_last_frame:
                # Wrong block number -> the card retransmits the last fragment.
                self._fifo_read = list(self._iso_dep_last_frame) + [0, 0]
                self._set_irq(_IRQ_RX_END)
                return
            self._iso_dep_expected_r_bn ^= 1
        queue = script.get(key) if key else None
        if not queue:
            self._set_irq(_IRQ_NO_RESPONSE)
            return
        self._iso_dep_last_frame = list(queue.pop(0))
        self._fifo_read = list(self._iso_dep_last_frame) + [0, 0]
        self._set_irq(_IRQ_RX_END)
        # STOP_ALL / SET_DEFAULT / TEST_ACCESS / RESET_RX_GAIN /
        # MEASURE_POWER_SUPPLY / ADJUST_REGULATORS: no reaction needed.


def _make_hal(tag=None, identity: int = 0x2A, pins=_ZERO_NFC_PINS, apdu_max_exchange_s=None):
    gpio = MockLinuxGpio()
    ext5v = MockExt5vPower()
    # write_ndef() mutates a tag's "pages" dict in place (through the fake, to
    # simulate a real WRITE persisting) -- deep-copied here so no test can
    # ever leak a write into the shared module-level fixtures (_NDEF_TAG,
    # _BLANK_TAG, ...) and corrupt whichever test happens to run next
    # (regression found while debugging issue #73's real-hardware WRITE
    # failures, 2026-09-26: an earlier test's write silently made a later
    # test's mismatch check pass by coincidence).
    fake_spi = FakeSt25r3916(irq_pin=pins.irq_pin, gpio=gpio, identity=identity, tag=copy.deepcopy(tag))
    kwargs = {} if apdu_max_exchange_s is None else {"apdu_max_exchange_s": apdu_max_exchange_s}
    hal = RealNfcHAL(
        pins=pins, gpio=gpio, ext5v=ext5v, spi_factory=lambda: fake_spi,
        device_exists=lambda path: True, **kwargs,
    )
    return hal, gpio, ext5v, fake_spi


_TEST_TAG = {"uid": [0x04, 0x81, 0xB9, 0x52], "atqa": [0x00, 0x44], "sak": 0x00}

# NDEF Text record "Hi" (lang="en"): flags/TNF=0xD1 (MB|ME|SR|well-known),
# type_len=1, payload_len=5, type='T', payload=[status=0x02, 'e','n','H','i']
_NDEF_TEXT_RECORD = [0xD1, 0x01, 0x05, 0x54, 0x02, ord("e"), ord("n"), ord("H"), ord("i")]
_NDEF_TLV = [0x03, len(_NDEF_TEXT_RECORD)] + _NDEF_TEXT_RECORD + [0xFE]

_NDEF_TAG = {
    "uid": [0x04, 0x81, 0xB9, 0x52],
    "atqa": [0x00, 0x44],
    "sak": 0x00,
    "pages": {
        0: [0x04, 0x81, 0xB9, 0x52],
        1: [0xD6, 0x2A, 0x81, 0x00],
        2: [0x00, 0x00, 0x00, 0x00],
        3: [0xE1, 0x10, 0x06, 0x00],  # CC: magic=E1, v1.0, capacity=6*8=48, RW full
        **{4 + i // 4: _NDEF_TLV[i:i + 4] + [0] * (4 - len(_NDEF_TLV[i:i + 4])) for i in range(0, len(_NDEF_TLV), 4)},
    },
}

_BLANK_TAG = {
    "uid": [0x04, 0x11, 0x22, 0x33],
    "atqa": [0x00, 0x44],
    "sak": 0x00,
    "pages": {
        0: [0x04, 0x11, 0x22, 0x33],
        1: [0x44, 0x55, 0x66, 0x00],
        2: [0x00, 0x00, 0x00, 0x00],
        3: [0x00, 0x00, 0x00, 0x00],  # no CC magic -- not NDEF-formatted
    },
}

_CLASSIC_KEY = bytes.fromhex("FFFFFFFFFFFF")
_CLASSIC_TAG = {
    "uid": [0x04, 0x3E, 0x7A, 0x19],
    "atqa": [0x00, 0x04],
    "sak": 0x08,  # MIFARE Classic 1K
    "classic_key": _CLASSIC_KEY,
    "classic_blocks": {
        0: bytes([0x04, 0x3E, 0x7A, 0x19, 0x55, 0x08, 0x04, 0x00] + [0] * 8),
        1: b"flint real-hal! ",
    },
}


def test_ensure_hw_enables_shared_power_before_opening_spi():
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal._ensure_hw()
    assert ext5v.is_enabled() is True
    assert gpio.get_value(26) is True  # POWER_EN, shared with CC1101


def test_ensure_hw_opens_correct_spi_descriptor():
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal._ensure_hw()
    assert fake_spi.opened_with == (0, 2)  # /dev/spidev0.2
    assert fake_spi.mode == 1
    assert fake_spi.max_speed_hz == 5_000_000


def test_ensure_hw_requests_irq_line():
    hal, gpio, ext5v, fake_spi = _make_hal()
    hal._ensure_hw()
    assert gpio.get_value(23) is False  # requested as input, default state


def test_ensure_hw_reads_known_identity():
    hal, gpio, ext5v, fake_spi = _make_hal(identity=0x2A)
    hal._ensure_hw()  # must not raise — 0x2A matches expected type bits 0x28


def test_ensure_hw_raises_on_unexpected_identity():
    hal, gpio, ext5v, fake_spi = _make_hal(identity=0x00)
    with pytest.raises(RuntimeError):
        hal._ensure_hw()




def test_capabilities_true_for_known_identity():
    hal, *_ = _make_hal(identity=0x2A)
    caps = hal.capabilities()
    assert caps["has_nfc"] is True


def test_capabilities_false_when_probe_fails():
    hal, *_ = _make_hal(identity=0x00)
    caps = hal.capabilities()
    assert caps["has_nfc"] is False


def test_capabilities_reports_why_hardware_is_unavailable():
    hal, *_ = _make_hal(identity=0x00)
    caps = hal.capabilities()
    assert caps["has_nfc"] is False
    assert caps["error"], "the failure reason must reach the caller, not be swallowed"


def test_capabilities_has_no_error_when_available():
    hal, *_ = _make_hal(identity=0x2A)
    assert "error" not in hal.capabilities()


def test_scan_finds_no_tags_when_absent():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=None)
    result = hal.scan(timeout_s=0.05)
    assert result == []


def test_scan_reads_tag_uid_and_sak():
    """Full WUPA -> anticollision -> select -> halt pass against a simulated
    single-cascade-level NFC-A tag (SP3 Passo 2 acceptance: NFC Scan reads a
    real UID — this is the mock-first counterpart; validated live on device
    against a physical tag)."""
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_TEST_TAG)
    result = hal.scan(timeout_s=0.5)
    assert len(result) == 1
    tag = result[0]
    assert tag["type"] == "NFC-A"
    assert tag["uid"] == "04:81:B9:52"
    assert tag["sak"] == 0x00
    assert tag["atqa"] == "00:44"


def test_scan_fires_on_detected_before_the_slower_type2_reads():
    # Feedback 2026-12-02: the Read screen had no way to tell "a tag is
    # detected and being read" from "still waiting for one" until the whole
    # scan() call returned -- which, for an NTAG215's full 135-page dump,
    # can take a noticeable moment the person should be told to hold still
    # for. on_detected fires right after anticollision/SELECT, before any
    # of that.
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_TEST_TAG)
    detected = []
    result = hal.scan(timeout_s=0.5, on_detected=detected.append)
    assert detected == [{"uid": "04:81:B9:52", "type": "NFC-A", "atqa": "00:44", "sak": 0x00}]
    assert result[0]["uid"] == "04:81:B9:52"


def test_scan_does_not_fire_on_detected_when_no_tag_is_present():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=None)
    detected = []
    hal.scan(timeout_s=0.05, on_detected=detected.append)
    assert detected == []


def test_scan_reads_ndef_text_record_from_type2_tag():
    """Issue #65 (NFC Tag Read), rescoped to the native onboard HAL: reading
    NDEF content from a Type 2 (Ultralight/NTAG-compatible, SAK=0x00) tag,
    ported from the vendor's readType2Ndef/readType2Block."""
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_NDEF_TAG)
    result = hal.scan(timeout_s=0.5)
    assert len(result) == 1
    tag = result[0]
    assert tag["sak"] == 0x00
    ndef = tag.get("ndef")
    assert ndef is not None
    assert ndef["supported"] is True
    assert ndef["readable"] is True
    assert ndef["capacity"] == 48
    assert ndef["message"] == bytes(_NDEF_TEXT_RECORD)


def test_scan_reports_ndef_unsupported_for_blank_tag():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_BLANK_TAG)
    result = hal.scan(timeout_s=0.5)
    assert len(result) == 1
    tag = result[0]
    assert tag.get("ndef") is None


def test_scan_does_not_attempt_ndef_for_non_type2_sak():
    non_type2_tag = dict(_NDEF_TAG)
    non_type2_tag["sak"] = 0x08  # MIFARE Classic 1K -- not Type2/Ultralight
    hal, gpio, ext5v, fake_spi = _make_hal(tag=non_type2_tag)
    result = hal.scan(timeout_s=0.5)
    assert len(result) == 1
    assert result[0].get("ndef") is None
    read_calls = [c for c in fake_spi.calls if c and c[0] == 0x80 and c[1:2] == [0x30]]
    assert not read_calls, "must not send a Type2 READ command for a non-Type2 SAK"


# NTAG213 GET_VERSION response (NXP datasheet): header, vendor NXP, type NTAG,
# subtype 50 pF, major/minor 1.0, storage 0x0F (144 B), protocol ISO14443-3.
_NTAG213_VERSION = [0x00, 0x04, 0x04, 0x02, 0x01, 0x00, 0x0F, 0x03]


def test_scan_reads_the_chip_version_of_a_type2_tag():
    tag = dict(_NDEF_TAG, version=_NTAG213_VERSION)
    hal, gpio, ext5v, fake_spi = _make_hal(tag=tag)
    (found,) = hal.scan(timeout_s=0.5)
    assert found["version"] == bytes(_NTAG213_VERSION)
    assert found["ndef"]["message"] == bytes(_NDEF_TEXT_RECORD), "NDEF must still be read"


def test_scan_omits_the_version_when_the_tag_does_not_answer_get_version():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_NDEF_TAG)
    (found,) = hal.scan(timeout_s=0.5)
    assert "version" not in found
    assert found["ndef"] is not None


def test_get_version_is_sent_after_the_ndef_read_and_before_halt():
    """A tag without GET_VERSION support NAKs and may drop out of the active
    state, which would lose a later NDEF read; so NDEF goes first. The full
    page dump (subproject A) deliberately reads more pages *after*
    GET_VERSION succeeds (it needs the chip's page count from that reply),
    so only the *first* Type 2 READ -- the NDEF phase -- is checked against
    GET_VERSION here; a later READ after it is expected, not a regression."""
    tag = dict(_NDEF_TAG, version=_NTAG213_VERSION)
    hal, gpio, ext5v, fake_spi = _make_hal(tag=tag)
    hal.scan(timeout_s=0.5)
    sent = [c[1:3] for c in fake_spi.calls if c and c[0] == 0x80]
    first_read = min(i for i, c in enumerate(sent) if c[:1] == [0x30])
    version = sent.index([0x60])
    halt = sent.index([0x50, 0x00])
    assert first_read < version < halt


def test_scan_does_not_send_get_version_to_non_type2_tags():
    tag = dict(_NDEF_TAG, sak=0x08, version=_NTAG213_VERSION)
    hal, gpio, ext5v, fake_spi = _make_hal(tag=tag)
    (found,) = hal.scan(timeout_s=0.5)
    assert "version" not in found
    assert not [c for c in fake_spi.calls if c and c[0] == 0x80 and c[1:2] == [0x60]]


def test_scan_stops_field_after_finding_a_tag():
    """scan() previously returned immediately on a found tag without ever
    disabling the RF field — since GPIO26/EXT5V stay powered continuously
    (shared with the LCD bus, retained by design) and the chip is never
    power-cycled between scans, the NFC-A field could be left radiating
    indefinitely after any successful scan. Vendor stopNfcA() always issues
    STOP_ALL + clears OP_CONTROL's transmitter/receiver bits; scan() must do
    the same regardless of whether a tag was found."""
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_TEST_TAG)
    hal.scan(timeout_s=0.5)
    stop_all_calls = [c for c in fake_spi.calls if c == [0xC2]]
    assert stop_all_calls, "expected a STOP_ALL direct command after the scan"
    assert (fake_spi.regs.get(0x02, 0) & 0x08) == 0, "OP_CONTROL transmitter bit must be cleared"
    assert (fake_spi.regs.get(0x02, 0) & 0x40) == 0, "OP_CONTROL receiver bit must be cleared"


def test_scan_stops_field_when_no_tag_found():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=None)
    hal.scan(timeout_s=0.05)
    assert (fake_spi.regs.get(0x02, 0) & 0x08) == 0
    assert (fake_spi.regs.get(0x02, 0) & 0x40) == 0


def test_second_scan_still_finds_the_tag():
    """Regression: scan() disables the RF field in its `finally` (vendor
    stopNfcA()), but the field was only ever enabled during the one-time
    hardware bring-up. Every scan after the first therefore ran with the
    transmitter off and reported "No Tags Found" (seen on device). The vendor
    driver re-runs configureNfcA()/enableField() whenever discovery has been
    stopped (startNfcA())."""
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_TEST_TAG)
    first = hal.scan(timeout_s=0.5)
    second = hal.scan(timeout_s=0.5)
    third = hal.scan(timeout_s=0.5)
    assert len(first) == 1
    assert len(second) == 1, "second scan must re-enable the field and find the tag"
    assert len(third) == 1


def test_scan_re_enables_field_before_polling_after_a_stop():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=None)
    hal.scan(timeout_s=0.05)
    fake_spi.calls.clear()
    hal.scan(timeout_s=0.05)
    field_on = [i for i, c in enumerate(fake_spi.calls) if c == [0xC8]]
    wupa = [i for i, c in enumerate(fake_spi.calls) if c == [0xC7]]
    assert field_on, "INITIAL_FIELD_ON must be issued again on the second scan"
    assert field_on[0] < wupa[0], "the field must be on before the first WUPA"


def test_scan_halts_tag_after_select():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_TEST_TAG)
    hal.scan(timeout_s=0.5)
    # Last transmit-with-CRC command's payload should be the HLTA frame.
    halt_calls = [c for c in fake_spi.calls if c and c[0] == 0x80 and c[1:3] == [0x50, 0x00]]
    assert halt_calls, "expected a LOAD_FIFO call carrying the [0x50, 0x00] HLTA frame"


# ---------------------------------------------------------------------------
# ISO-DEP: opportunistic RATS during a plain scan (Level 2)
# ---------------------------------------------------------------------------

_ISO_DEP_TAG = {"uid": [0x04, 0x11, 0x22, 0x33], "atqa": [0x03, 0x44], "sak": 0x20,
                "ats": [0x06, 0x75, 0x77, 0x81, 0x02, 0x80]}


def test_scan_captures_ats_for_an_iso_dep_tag():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_ISO_DEP_TAG)
    (found,) = hal.scan(timeout_s=0.5)
    assert found["sak"] == 0x20
    assert found["ats"] == bytes([0x06, 0x75, 0x77, 0x81, 0x02, 0x80])


def test_scan_omits_ats_when_rats_is_not_answered():
    tag = dict(_ISO_DEP_TAG)
    del tag["ats"]
    hal, gpio, ext5v, fake_spi = _make_hal(tag=tag)
    (found,) = hal.scan(timeout_s=0.5)
    assert "ats" not in found


def test_scan_does_not_attempt_rats_for_a_non_iso_dep_sak():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_TEST_TAG)  # sak=0x00
    hal.scan(timeout_s=0.5)
    rats_calls = [c for c in fake_spi.calls if c and c[0] == 0x80 and c[1:2] == [0xE0]]
    assert not rats_calls


# ---------------------------------------------------------------------------
# ISO-DEP APDU session (Level 2: apdu_select / apdu_transceive / apdu_close)
# ---------------------------------------------------------------------------

def _iso_dep_tag(script):
    return dict(_ISO_DEP_TAG, iso_dep={"script": script})


def test_apdu_select_returns_none_when_no_iso_dep_tag_is_present():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_TEST_TAG)  # sak=0x00, not ISO-DEP
    assert hal.apdu_select(timeout_s=0.1) is None


def test_apdu_select_finds_and_selects_an_iso_dep_tag():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag({}))
    found = hal.apdu_select(timeout_s=0.5)
    assert found["uid"] == "04:11:22:33"
    assert found["sak"] == 0x20
    assert found["ats"] == bytes([0x06, 0x75, 0x77, 0x81, 0x02, 0x80])


def test_apdu_transceive_single_frame_round_trip():
    capdu = bytes([0x00, 0xA4, 0x04, 0x00])
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag({capdu.hex(): [[0x02, 0x90, 0x00]]}))
    hal.apdu_select(timeout_s=0.5)
    assert hal.apdu_transceive(capdu) == bytes([0x90, 0x00])


def test_apdu_transceive_reassembles_a_chained_response():
    capdu = bytes([0x00, 0xB2, 0x01, 0x0C])
    # First fragment: I-block, chaining bit set (0x12); second: final I-block (0x02).
    script = {capdu.hex(): [[0x12, 0xAA, 0xBB], [0x02, 0xCC, 0xDD, 0x90, 0x00]]}
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag(script))
    hal.apdu_select(timeout_s=0.5)
    assert hal.apdu_transceive(capdu) == bytes([0xAA, 0xBB, 0xCC, 0xDD, 0x90, 0x00])


def test_apdu_transceive_chained_ack_carries_the_readers_current_block_number():
    # Three fragments force the R(ACK) block number to toggle twice. The
    # simulated card retransmits the previous fragment on a wrong number, so
    # a reader that echoes the received I-block's number never completes.
    capdu = bytes([0x00, 0xB2, 0x01, 0x0C])
    script = {capdu.hex(): [[0x12, 0xAA], [0x13, 0xBB], [0x02, 0xCC, 0x90, 0x00]]}
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag(script), apdu_max_exchange_s=1.0)
    hal.apdu_select(timeout_s=0.5)
    assert hal.apdu_transceive(capdu) == bytes([0xAA, 0xBB, 0xCC, 0x90, 0x00])


def test_apdu_transceive_block_number_stays_in_sync_after_a_chained_response():
    chained = bytes([0x00, 0xB2, 0x01, 0x0C])
    follow_up = bytes([0x00, 0xA4, 0x04, 0x00])
    script = {
        chained.hex(): [[0x12, 0xAA], [0x03, 0xCC, 0x90, 0x00]],
        follow_up.hex(): [[0x02, 0x90, 0x00]],
    }
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag(script), apdu_max_exchange_s=1.0)
    hal.apdu_select(timeout_s=0.5)
    assert hal.apdu_transceive(chained) == bytes([0xAA, 0xCC, 0x90, 0x00])
    # I(0) + R(ACK 1) toggled the number twice, so the next I-block is 0 again.
    assert hal.apdu_transceive(follow_up) == bytes([0x90, 0x00])


def test_apdu_transceive_acks_a_wait_time_extension():
    capdu = bytes([0x80, 0xA8, 0x00, 0x00])
    # S(WTX) request (0xF2, power byte), then the real answer.
    script = {capdu.hex(): [[0xF2, 0x01], [0x02, 0x80, 0x06, 0x19, 0x80, 0x08, 0x01, 0x01, 0x00, 0x90, 0x00]]}
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag(script))
    hal.apdu_select(timeout_s=0.5)
    result = hal.apdu_transceive(capdu)
    assert result is not None and result[-2:] == bytes([0x90, 0x00])


def test_apdu_transceive_without_a_selected_tag_raises():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag({}))
    with pytest.raises(RuntimeError):
        hal.apdu_transceive(bytes([0x00, 0xA4, 0x04, 0x00]))


def test_apdu_transceive_a_single_failed_exchange_does_not_end_the_session():
    """Regression: a plain no-response for one command used to deactivate
    the whole ISO-DEP session, so the *next* command in a multi-command flow
    (e.g. EMV's read_emv()) raised 'no ISO-DEP tag selected' instead of just
    skipping the one that failed (issue #67 follow-up, 2026-09-26, hit on
    real hardware)."""
    ok_capdu = bytes([0x00, 0xA4, 0x04, 0x00])
    missing_capdu = bytes([0x80, 0xCA, 0x9F, 0x36])
    script = {ok_capdu.hex(): [[0x02, 0x90, 0x00]]}  # missing_capdu has no scripted reply -> NO_RESPONSE
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag(script))
    hal.apdu_select(timeout_s=0.5)

    assert hal.apdu_transceive(missing_capdu, timeout_s=0.05) is None
    assert hal.apdu_transceive(ok_capdu) == bytes([0x90, 0x00]), \
        "the session must still be usable after one command got no response"


def test_apdu_transceive_rejects_a_too_long_command():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag({}))
    hal.apdu_select(timeout_s=0.5)
    with pytest.raises(ValueError):
        hal.apdu_transceive(bytes(255))


def test_apdu_close_stops_the_field_and_ends_the_session():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag({}))
    hal.apdu_select(timeout_s=0.5)
    hal.apdu_close()
    assert (fake_spi.regs.get(0x02, 0) & 0x08) == 0, "field must be off after apdu_close()"
    with pytest.raises(RuntimeError):
        hal.apdu_transceive(bytes([0x00]))


def test_apdu_close_is_a_no_op_without_a_session():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_iso_dep_tag({}))
    hal.apdu_close()  # must not raise


def test_scan_after_an_abandoned_apdu_session_still_works():
    """A caller that forgets apdu_close() must not permanently wedge scan()."""
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_TEST_TAG)
    hal.apdu_select(timeout_s=0.05)  # no ISO-DEP tag present -> times out, session never opens
    result = hal.scan(timeout_s=0.5)
    assert len(result) == 1


# ---------------------------------------------------------------------------
# Type 2 NDEF write (issue #73)
# ---------------------------------------------------------------------------

def test_write_ndef_returns_none_when_no_tag_is_presented():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=None)
    assert hal.write_ndef(b"hello", timeout_s=0.05) is None


def test_write_ndef_stops_early_when_stop_fires():
    # Bug found 2026-12-02: BACK did nothing while this call was waiting for
    # a tag -- it blocks for up to timeout_s with no way out before `stop`
    # existed. No tag ever presented here; `stop` fires on the very first
    # check, so this must return near-instantly, not after `timeout_s`.
    hal, gpio, ext5v, fake_spi = _make_hal(tag=None)
    t0 = time.monotonic()
    result = hal.write_ndef(b"hello", timeout_s=5.0, stop=lambda: True)
    elapsed = time.monotonic() - t0
    assert result is None
    assert elapsed < 1.0, f"took {elapsed:.3f}s -- stop did not cut the wait short"


def test_write_ndef_refuses_a_non_type2_tag():
    tag = dict(_NDEF_TAG, sak=0x08)
    hal, gpio, ext5v, fake_spi = _make_hal(tag=tag)
    result = hal.write_ndef(b"\xd1\x01\x02Thi", timeout_s=0.1)
    assert result["written"] is False and "Type 2" in result["reason"]


def test_write_ndef_keeps_searching_past_a_non_type2_tag_until_the_timeout():
    """Regression: write_ndef() used to give up on the very first tag found,
    of any family, instead of continuing to listen for a writable one -- a
    wallet/phone can easily present a bank card or transit tag ahead of the
    target tag on a given tap (issue #73 follow-up, 2026-09-26)."""
    non_type2_tag = dict(_NDEF_TAG, sak=0x08)
    hal, gpio, ext5v, fake_spi = _make_hal(tag=non_type2_tag)
    start = time.monotonic()
    result = hal.write_ndef(b"\xd1\x01\x02Thi", timeout_s=0.2)
    elapsed = time.monotonic() - start
    assert elapsed >= 0.15, "must keep listening for the full timeout, not give up on the first mismatch"
    assert result["written"] is False and "not a Type 2" in result["reason"]


def test_write_ndef_refuses_an_unformatted_tag():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_BLANK_TAG)
    result = hal.write_ndef(b"\xd1\x01\x02Thi", timeout_s=0.5)
    assert result["written"] is False and "not NDEF-formatted" in result["reason"]


def test_write_ndef_refuses_a_message_too_big_for_capacity():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_NDEF_TAG)  # capacity=48
    result = hal.write_ndef(b"x" * 100, timeout_s=0.5)
    assert result["written"] is False and "capacity" in result["reason"]


def test_write_ndef_succeeds_and_is_visible_on_the_next_scan():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_NDEF_TAG)
    new_message = bytes([0xD1, 0x01, 0x02, ord("T"), 0x02, ord("H"), ord("i")])
    result = hal.write_ndef(new_message, timeout_s=0.5)
    assert result["written"] is True and result["reason"] is None
    (found,) = hal.scan(timeout_s=0.5)
    assert found["ndef"]["message"] == new_message


def test_write_type2_block_disables_crc_receive_checking():
    """Regression: an earlier version left CRC receive-checking on for the
    WRITE ACK read, which has no CRC of its own -- on real hardware the chip
    flagged a spurious CRC error on every WRITE, regardless of message size
    (issue #73 follow-up, 2026-09-26). _AUX_NO_CRC_RECEIVE (bit 0x80 of
    _REG_AUX_DEFINITION, 0x0A) must be SET while writing, like WUPA/
    anticollision, not cleared like SELECT/READ/RATS/APDU."""
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_NDEF_TAG)
    hal.write_ndef(bytes([0xD1, 0x01, 0x01, ord("T"), ord("x")]), timeout_s=0.5)
    assert fake_spi.write_aux_def_snapshots, "expected at least one Type2 WRITE"
    assert all(v & 0x80 for v in fake_spi.write_aux_def_snapshots), \
        "AUX_DEFINITION.no_crc_receive must be set while awaiting each WRITE's ACK"


def test_write_ndef_reports_a_specific_reason_when_a_page_fails_readback_verification():
    """A page that fails verification must not be reported as a capacity
    problem -- they need different fixes (issue #73 follow-up, 2026-09-26:
    a real tag's failed WRITE was being shown to the user as 'message
    exceeds tag capacity' for an 8-byte message on a 48-byte-capacity tag).

    Verification is by read-back (not the WRITE command's own 4-bit ACK):
    real hardware reported no reply at all to the ACK read even with CRC
    receive-checking disabled (issue #73 follow-up, 2026-09-26, second
    finding), so the already-hardware-proven Type 2 READ path is the
    ground truth for whether a WRITE actually took."""
    tag = dict(_NDEF_TAG, write_nak_pages={4})
    hal, gpio, ext5v, fake_spi = _make_hal(tag=tag)
    result = hal.write_ndef(bytes([0xD1, 0x01, 0x01, ord("T"), ord("x")]), timeout_s=0.5)
    assert result["written"] is False
    assert "could not be verified" in result["reason"]
    assert "capacity" not in result["reason"]


def test_write_ndef_still_reports_capacity_when_the_message_is_actually_too_big():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_NDEF_TAG)  # capacity=48
    result = hal.write_ndef(b"x" * 100, timeout_s=0.5)
    assert result["written"] is False
    assert "capacity" in result["reason"]
    assert "could not be verified" not in result["reason"]


def test_write_ndef_succeeds_even_when_the_ack_nibble_is_never_captured():
    """The WRITE ACK is only a diagnostic hint now, not the success gate --
    a tag that never answers the ACK read at all (reply=None, the exact
    real-hardware symptom this regression test is named for) must still be
    treated as written if the page reads back correctly."""
    class _NoAckFakeSt25r3916(FakeSt25r3916):
        def _handle_command(self, op: int) -> None:
            if op == 0xC4 and self._last_tx[:1] == [0xA2] and len(self._last_tx) >= 6:
                pages = (self.tag or {}).get("pages")
                if pages is not None:
                    pages[self._last_tx[1]] = self._last_tx[2:6]
                self._set_irq(_IRQ_NO_RESPONSE)  # ACK never captured -- ground truth is the read-back
                return
            super()._handle_command(op)

    gpio = MockLinuxGpio()
    ext5v = MockExt5vPower()
    fake_spi = _NoAckFakeSt25r3916(irq_pin=_ZERO_NFC_PINS.irq_pin, gpio=gpio, tag=copy.deepcopy(_NDEF_TAG))
    hal = RealNfcHAL(pins=_ZERO_NFC_PINS, gpio=gpio, ext5v=ext5v, spi_factory=lambda: fake_spi,
                      device_exists=lambda path: True)
    result = hal.write_ndef(bytes([0xD1, 0x01, 0x01, ord("T"), ord("x")]), timeout_s=0.5)
    assert result["written"] is True and result["reason"] is None


# ---------------------------------------------------------------------------
# Full Type 2 page dump (subproject A: .nfc file format / Saved library)
# ---------------------------------------------------------------------------

def _full_ntag213_tag() -> dict:
    """A 45-page NTAG213-shaped tag (matches _NTAG213_VERSION's storage-size
    code): the same CC/NDEF layout as _NDEF_TAG, padded with zero pages out
    to the chip's real total, so _type2_page_count(_NTAG213_VERSION) == 45
    is exercised against a tag that actually has that many pages."""
    pages = dict(_NDEF_TAG["pages"])
    for p in range(len(pages), 45):
        pages[p] = [0, 0, 0, 0]
    return {**_NDEF_TAG, "pages": pages, "version": _NTAG213_VERSION}


def test_scan_dumps_the_full_page_memory_of_a_known_chip():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_full_ntag213_tag())
    (found,) = hal.scan(timeout_s=0.5)
    assert found["pages_complete"] is True
    assert len(found["pages"]) == 45
    assert found["pages"][3] == bytes([0xE1, 0x10, 0x06, 0x00])  # CC page, unchanged
    assert all(isinstance(p, bytes) and len(p) == 4 for p in found["pages"])


def test_scan_reports_a_partial_dump_for_an_unknown_chip():
    """No GET_VERSION answer at all (older Ultralight/NTAG203): falls back
    to only the NDEF-area pages already reachable through the CC, marked
    incomplete -- never inventing pages past what was actually read."""
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_NDEF_TAG)  # no "version" key
    (found,) = hal.scan(timeout_s=0.5)
    assert found["pages_complete"] is False
    assert len(found["pages"]) * 4 == 16 + found["ndef"]["capacity"]


def test_scan_dump_stops_on_a_failed_read_mid_dump():
    """A tag lifted off the reader mid-dump must not raise and must not
    pad with invented data -- the dump returns exactly the pages it got."""
    tag = _full_ntag213_tag()
    tag["read_nak_pages"] = {8}  # fails the 3rd READ (pages 8-11), after two good ones
    hal, gpio, ext5v, fake_spi = _make_hal(tag=tag)
    (found,) = hal.scan(timeout_s=0.5)
    assert found["pages_complete"] is False
    assert len(found["pages"]) == 8  # pages 0-7 only (two successful 4-page READs)


def test_scan_omits_pages_for_a_non_type2_sak():
    tag = dict(_full_ntag213_tag(), sak=0x08)  # MIFARE Classic 1K
    hal, gpio, ext5v, fake_spi = _make_hal(tag=tag)
    (found,) = hal.scan(timeout_s=0.5)
    assert "pages" not in found
    assert "pages_complete" not in found


# ---------------------------------------------------------------------------
# write_ndef() progress callback (subproject A: Write screen ProgressBar)
# ---------------------------------------------------------------------------

def test_write_ndef_reports_progress():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_NDEF_TAG)
    calls = []
    result = hal.write_ndef(bytes([0xD1, 0x01, 0x01, ord("T"), ord("x")]), timeout_s=0.5,
                             on_progress=lambda d, t: calls.append((d, t)))
    assert result["written"] is True
    assert calls
    assert calls[-1][0] == calls[-1][1]
    assert [d for d, _ in calls] == list(range(1, calls[-1][1] + 1))


# ---------------------------------------------------------------------------
# MIFARE Classic auth/read (issue #224). Logic-complete against
# FakeSt25r3916's Crypto1 tag simulation -- NOT validated against a real
# MIFARE Classic card; see _transceive_raw_with_parity()'s docstring in
# flint/hal/real/nfc.py for the exact hardware assumption this cannot
# confirm without a physical Cap CC1101+NFC + card.
# ---------------------------------------------------------------------------

def test_mifare_classic_auth_succeeds_with_the_correct_key():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    assert hal.mifare_classic_auth(0, _CLASSIC_KEY, "A") is True


def test_mifare_classic_auth_fails_with_the_wrong_key():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    assert hal.mifare_classic_auth(0, bytes.fromhex("000000000000"), "A") is False


def test_mifare_classic_auth_fails_when_no_tag_present():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=None)
    assert hal.mifare_classic_auth(0, _CLASSIC_KEY, "A") is False


def test_mifare_classic_auth_rejects_bad_key_length():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    with pytest.raises(ValueError):
        hal.mifare_classic_auth(0, b"\x00" * 5, "A")


def test_mifare_classic_read_block_without_auth_raises():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    with pytest.raises(RuntimeError):
        hal.mifare_classic_read_block(0)


def test_mifare_classic_read_block_returns_correct_plaintext():
    """The real end-to-end proof: RealNfcHAL's own encrypted command must
    decrypt, on the fake tag's independently-keyed cipher, to a valid
    CRC_A-checked READ_BLOCK(1); RealNfcHAL must then correctly decrypt the
    fake's encrypted reply back to the exact 16 bytes configured above."""
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    assert hal.mifare_classic_auth(0, _CLASSIC_KEY, "A") is True
    block = hal.mifare_classic_read_block(1)
    assert block == _CLASSIC_TAG["classic_blocks"][1]


def test_mifare_classic_read_block_reads_block_0_too():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    assert hal.mifare_classic_auth(0, _CLASSIC_KEY, "A") is True
    assert hal.mifare_classic_read_block(0) == _CLASSIC_TAG["classic_blocks"][0]


def test_mifare_classic_read_block_outside_authenticated_sector_raises():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    assert hal.mifare_classic_auth(0, _CLASSIC_KEY, "A") is True
    with pytest.raises(RuntimeError):
        hal.mifare_classic_read_block(4)  # sector 1, not sector 0


def test_mifare_classic_close_ends_the_session_and_stops_the_field():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    assert hal.mifare_classic_auth(0, _CLASSIC_KEY, "A") is True
    hal.mifare_classic_close()
    with pytest.raises(RuntimeError):
        hal.mifare_classic_read_block(0)


def test_mifare_classic_close_without_a_session_is_a_no_op():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    hal.mifare_classic_close()


def test_scan_after_an_abandoned_classic_session_still_works():
    hal, gpio, ext5v, fake_spi = _make_hal(tag=_CLASSIC_TAG)
    assert hal.mifare_classic_auth(0, _CLASSIC_KEY, "A") is True
    tags = hal.scan(timeout_s=0.5)
    assert len(tags) == 1
    with pytest.raises(RuntimeError):
        hal.mifare_classic_read_block(0)
