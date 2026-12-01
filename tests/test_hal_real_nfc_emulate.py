"""RealNfcHAL.emulate() tests — no hardware (issue #225).

Uses FakeListenerChip, a small command-driven simulator playing the *reader*
side (the reverse of FakeSt25r3916 in test_hal_real_nfc.py, which plays a
tag). A scripted list of inbound reader frames is delivered one at a time,
each time RealNfcHAL calls CLEAR_FIFO while listen mode is armed (MODE_
DEFINITION's targ bit set) — the same trigger point RealNfcHAL's
_listen_wait_rx() uses and _listen_send() deliberately avoids, so a reply
send is never mistaken for a fresh RX wait. Every frame RealNfcHAL
transmits in reply is captured in `sent_frames` for assertion.

HARDWARE STATUS: this only proves the protocol state machine against a
scripted fake chip, same tier as RATS/Type2 WRITE before their own
on-device pass. The listen-mode register bring-up itself
(_enter_listen_mode) has never been exercised against a real reader — see
docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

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

_REG_MODE_DEFINITION  = 0x03
_REG_OP_CONTROL       = 0x02
_REG_AUXILIARY_DISPLAY = 0x31
_REG_FIFO_STATUS1     = 0x1E
_REG_IC_IDENTITY      = 0x3F
_REG_MAIN_INTERRUPT   = 0x1A
_REG_ERROR_WAKEUP_IRQ = 0x1C
_REG_PASSIVE_TARGET_IRQ = 0x1D

_IRQ_RX_END       = 0x10000000
_IRQ_TX_END       = 0x08000000
_IRQ_OSCILLATOR   = 0x80000000

_MODE_TARG = 0x02

_UID4 = [0x04, 0xAB, 0xCD, 0xEF]
_UID7 = [0x04, 0x81, 0xB9, 0x52, 0xD6, 0x2A, 0x81]
_ATQA = [0x00, 0x04]
_SAK_T2 = 0x00


def _bcc(frame: list[int]) -> int:
    v = 0
    for b in frame:
        v ^= b
    return v


class FakeListenerChip:
    def __init__(self, irq_pin: int, gpio, reader_script: "list[list[int]]") -> None:
        self._irq_pin = irq_pin
        self._gpio = gpio
        self.identity = 0x2A
        self.regs: dict[int, int] = {}
        self.regs_b: dict[int, int] = {}
        self._irq_main16 = 0
        self._irq_error8 = 0
        self._irq_passive8 = 0
        self._fifo_read: list[int] = []
        self._last_loaded: list[int] = []
        self.sent_frames: list[list[int]] = []
        self.reader_script = list(reader_script)
        self._listening = False
        self.mode = -1
        self.max_speed_hz = -1
        self.opened_with = None

    def open(self, bus: int, device: int) -> None:
        self.opened_with = (bus, device)

    def close(self) -> None:
        pass

    def xfer2(self, data: list[int]) -> list[int]:
        op = data[0]
        if op == 0x80:  # LOAD_FIFO
            self._last_loaded = data[1:]
            return [0] * len(data)
        if op == 0x9F:  # READ_FIFO
            n = len(data) - 1
            out = (self._fifo_read + [0] * n)[:n]
            self._fifo_read = self._fifo_read[n:]
            return [0] + out
        if op == 0xFB:  # SPACE_B_ACCESS
            inner = data[1]
            addr = inner & 0x3F
            if inner & 0x40:
                return [0, 0, self.regs_b.get(addr, 0)]
            self.regs_b[addr] = data[2]
            return [0, 0, 0]
        if 0x40 <= op <= 0x7F:  # register read
            addr = op & 0x3F
            return [0] + [self._read_reg_byte(addr + i) for i in range(len(data) - 1)]
        if 0x00 <= op <= 0x3F:  # register write (auto-increment)
            for i, v in enumerate(data[1:]):
                addr = op + i
                self.regs[addr] = v
                if addr == _REG_MODE_DEFINITION:
                    self._listening = bool(v & _MODE_TARG)
                if addr == _REG_OP_CONTROL and (v & 0x80):  # oscillator-enable bit
                    self._set_irq(_IRQ_OSCILLATOR)
            return [0] * len(data)
        self._handle_command(op)
        return [0] * len(data)

    def _read_reg_byte(self, addr: int) -> int:
        if addr == _REG_MAIN_INTERRUPT:
            v = (self._irq_main16 >> 8) & 0xFF
            self._irq_main16 &= 0x00FF
            self._maybe_clear_gpio()
            return v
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
        if addr == _REG_AUXILIARY_DISPLAY:
            return 0x10  # osc_ok always set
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

    def _handle_command(self, op: int) -> None:
        if op == 0xDB:  # CLEAR_FIFO: the sole trigger for delivering the next
                         # scripted reader frame, and only once listen mode
                         # is armed (bring-up's own CLEAR_FIFO call must not
                         # consume the script).
            self._fifo_read = []
            if self._listening and self.reader_script:
                frame = self.reader_script.pop(0)
                self._fifo_read = list(frame)
                self._set_irq(_IRQ_RX_END)
            return
        if op in (0xC4, 0xC5):  # our own reply (TRANSMIT_WITH/WITHOUT_CRC)
            self.sent_frames.append(list(self._last_loaded))
            self._set_irq(_IRQ_TX_END)
            return
        if op == 0xC8:  # INITIAL_FIELD_ON -- only reached during bring-up's
                         # initiator-mode _configure_nfc_a(), before emulate()
                         # ever switches into listen mode.
            self.regs[0x02] = self.regs.get(0x02, 0) | 0x08  # _OP_TRANSMITTER
            self._set_irq(0x00020000)  # _IRQ_FIELD_GUARD_DONE
            return
        # STOP_ALL, SET_DEFAULT, TEST_ACCESS, RESET_RX_GAIN, MEASURE_POWER_SUPPLY,
        # ADJUST_REGULATORS: no-op, nothing asserted on these here.


def _make_hal(reader_script: "list[list[int]]") -> "tuple[RealNfcHAL, FakeListenerChip]":
    gpio = MockLinuxGpio()
    chip = FakeListenerChip(_ZERO_NFC_PINS.irq_pin, gpio, reader_script)
    hal = RealNfcHAL(
        _ZERO_NFC_PINS, gpio=gpio, ext5v=MockExt5vPower(),
        spi_factory=lambda: chip, device_exists=lambda path: True,
    )
    return hal, chip


def _stop_after(n: int):
    calls = {"i": 0}

    def stop() -> bool:
        calls["i"] += 1
        return calls["i"] > n
    return stop


def test_emulate_uid_only_tag_answers_atqa_anticollision_and_sak():
    select_cl1 = [0x93, 0x20]
    sel_cl1 = [0x93, 0x70] + _UID4 + [_bcc(_UID4)]
    script = [[0x26], select_cl1, sel_cl1]
    hal, chip = _make_hal(script)

    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    events = []
    hal.emulate(tag, stop=_stop_after(len(script) + 2), on_event=events.append)

    assert chip.sent_frames[0] == _ATQA
    assert chip.sent_frames[1] == _UID4 + [_bcc(_UID4)]
    assert chip.sent_frames[2] == [0x08]
    assert {"kind": "selected"} in events


def test_emulate_seven_byte_uid_uses_two_cascade_levels():
    cascade1 = [0x88] + _UID7[0:3]
    cascade2 = _UID7[3:7]
    script = [
        [0x26],
        [0x93, 0x20], [0x93, 0x70] + cascade1 + [_bcc(cascade1)],
        [0x95, 0x20], [0x95, 0x70] + cascade2 + [_bcc(cascade2)],
    ]
    hal, chip = _make_hal(script)
    tag = {"uid": ":".join(f"{b:02X}" for b in _UID7), "atqa": "00:04", "sak": 0x00}
    events = []
    hal.emulate(tag, stop=_stop_after(len(script) + 2), on_event=events.append)

    assert chip.sent_frames[0] == _ATQA
    assert chip.sent_frames[1] == cascade1 + [_bcc(cascade1)]
    assert chip.sent_frames[2] == [0x04]  # more cascade levels follow
    assert chip.sent_frames[3] == cascade2 + [_bcc(cascade2)]
    assert chip.sent_frames[4] == [0x00]  # final SAK
    assert {"kind": "selected"} in events


def test_emulate_type2_tag_serves_read_and_write():
    page4 = [0xAA, 0xBB, 0xCC, 0xDD]
    script = [
        [0x26], [0x93, 0x20], [0x93, 0x70] + _UID4 + [_bcc(_UID4)],
        [0x30, 4],              # Type 2 READ page 4
        [0xA2, 4] + page4,      # Type 2 WRITE page 4
        [0x50, 0x00],           # HLTA
    ]
    hal, chip = _make_hal(script)
    pages = [bytes(4) for _ in range(8)]
    pages[4] = bytes([1, 2, 3, 4])
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00, "pages": pages}
    events = []
    hal.emulate(tag, stop=_stop_after(len(script) + 2), on_event=events.append)

    kinds = [e["kind"] for e in events]
    assert kinds == ["selected", "read", "write", "halted"]
    read_reply = chip.sent_frames[3]  # 0: ATQA, 1: anticoll, 2: SAK, 3: READ reply
    assert read_reply[:4] == [1, 2, 3, 4]  # page 4's original content, read back
    write_ack = chip.sent_frames[4]
    assert write_ack == [0x0A]
    # The caller's own tag dict (and its pages list) must never be mutated.
    assert tag["pages"][4] == bytes([1, 2, 3, 4])


def test_emulate_stop_true_immediately_never_touches_the_radio():
    hal, chip = _make_hal([[0x26]])
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    events = []
    hal.emulate(tag, stop=lambda: True, on_event=events.append)
    assert events == []
    assert chip.sent_frames == []


def test_emulate_restores_initiator_mode_on_exit():
    hal, chip = _make_hal([])
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    hal.emulate(tag, stop=_stop_after(1))
    assert chip.regs.get(_REG_MODE_DEFINITION) == 0x08  # targ bit cleared again
