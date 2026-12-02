"""RealNfcHAL.emulate() tests — no hardware (issue #225).

Uses FakeListenerChip, a small command-driven simulator of the ST25R3916's
passive-target automatics, per the datasheet (DS12484 Rev 8 Section 4.2.14):
the host loads PT_Memory (NFCID1/SENS_RES/SEL_RES) via a distinct SPI op
(0xA0, "PT_memory load A-config") and issues "Go to sense" (0xCD); the chip
then handles REQA/WUPA/anticollision/SELECT entirely in hardware and raises
I_wu_a once a reader has selected it. This fake fires I_wu_a itself, on a
configurable "Go to sense" call number, standing in for "a reader is
present" since there's no software-level frame exchange left to script for
that phase. Only post-selection application traffic (Type 2 READ/WRITE,
HLTA) is still a scripted reader-frame exchange over the FIFO, delivered via
CLEAR_FIFO the same way test_hal_real_nfc.py's initiator-side fake works in
reverse. Every frame RealNfcHAL transmits in reply is captured in
`sent_frames` for assertion.

HARDWARE STATUS: this proves the protocol state machine and the exact
PT_Memory/register content RealNfcHAL sends, against a scripted fake chip --
it cannot prove the ST25R3916 actually arms its automatic responder from
this sequence on real silicon. See
docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md.
"""
import logging
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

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
_REG_AUX_DEFINITION   = 0x0A
_REG_AUXILIARY_DISPLAY = 0x31
_REG_FIFO_STATUS1     = 0x1E
_REG_IC_IDENTITY      = 0x3F
_REG_MAIN_INTERRUPT   = 0x1A
_REG_ERROR_WAKEUP_IRQ = 0x1C
_REG_PASSIVE_TARGET_IRQ = 0x1D

_IRQ_RX_END       = 0x10000000
_IRQ_TX_END       = 0x08000000
_IRQ_OSCILLATOR   = 0x80000000
_IRQ_WU_A         = 0x00000001
_IRQ_WU_A_STAR    = 0x00000002
_IRQ_CRC_ERROR    = 0x00008000

_MODE_TARG = 0x80
_PT_MEMORY_LOAD_A_OP = 0xA0
_CMD_GOTO_SENSE = 0xCD
_CMD_GOTO_SLEEP = 0xCE

_UID4 = [0x04, 0xAB, 0xCD, 0xEF]
_UID7 = [0x04, 0x81, 0xB9, 0x52, 0xD6, 0x2A, 0x81]
_ATQA = [0x00, 0x04]


class FakeListenerChip:
    def __init__(
        self, irq_pin: int, gpio, reader_script: "list[list[int]] | None" = None,
        select_on_sense_number: int = 1, reader_sends_immediately: bool = False,
    ) -> None:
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
        self.pt_memory: list[int] = []
        self.sense_calls = 0
        self.sleep_calls = 0
        self.mode_definition_writes: list[int] = []
        self.aux_definition_writes: list[int] = []
        self.select_on_sense_number = select_on_sense_number
        self.reader_script = list(reader_script or [])
        # Models a reader fast enough to transmit its first command before
        # the host even reaches its own first CLEAR_FIFO call in the serve
        # loop -- confirmed on real hardware (2026-12-01, round 12 of
        # docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md): a
        # Proxmark3 `hf 14a raw -sc` probe landed in the FIFO this fast, and
        # the old unconditional CLEAR_FIFO at the top of _listen_wait_rx()
        # discarded it before ever reading it.
        self.reader_sends_immediately = reader_sends_immediately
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
        if op == _PT_MEMORY_LOAD_A_OP:
            self.pt_memory = list(data[1:])
            return [0] * len(data)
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
                    self.mode_definition_writes.append(v)
                if addr == _REG_AUX_DEFINITION:
                    self.aux_definition_writes.append(v)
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
        if op == _CMD_GOTO_SENSE:
            self.sense_calls += 1
            if self.sense_calls == self.select_on_sense_number:
                # Stands in for "a reader is present": on real hardware the
                # chip's own automatics would do REQA/anticollision/SELECT
                # before raising this -- there is nothing left to script in
                # software for that phase.
                self._set_irq(_IRQ_WU_A)
                if self.reader_sends_immediately and self.reader_script:
                    frame = self.reader_script.pop(0)
                    self._fifo_read = list(frame)
                    self._set_irq(_IRQ_RX_END)
            return
        if op == _CMD_GOTO_SLEEP:
            self.sleep_calls += 1
            return
        if op == 0xDB:  # CLEAR_FIFO: the sole trigger for delivering the next
                         # scripted reader frame (post-selection application
                         # traffic only), and only once listen mode is armed
                         # (bring-up's own CLEAR_FIFO call must not consume
                         # the script). Skipped if reader_sends_immediately
                         # already delivered this frame straight off SELECT.
            if self.reader_sends_immediately:
                return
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


def _make_hal(
    reader_script: "list[list[int]] | None" = None, select_on_sense_number: int = 1,
    reader_sends_immediately: bool = False,
    cc1101_sleep=None, cc1101_wake=None,
) -> "tuple[RealNfcHAL, FakeListenerChip]":
    gpio = MockLinuxGpio()
    chip = FakeListenerChip(_ZERO_NFC_PINS.irq_pin, gpio, reader_script, select_on_sense_number,
                            reader_sends_immediately)
    hal = RealNfcHAL(
        _ZERO_NFC_PINS, gpio=gpio, ext5v=MockExt5vPower(),
        spi_factory=lambda: chip, device_exists=lambda path: True,
        cc1101_sleep=cc1101_sleep, cc1101_wake=cc1101_wake,
    )
    return hal, chip


def _stop_after(n: int):
    calls = {"i": 0}

    def stop() -> bool:
        calls["i"] += 1
        return calls["i"] > n
    return stop


def test_emulate_resets_no_tx_par_no_rx_par_left_from_a_classic_dictionary_attack():
    # DS12484 Rev 8 Table 27, footnote 1: ISO14443A_SETTINGS's no_tx_par/
    # no_rx_par bits (set by the MIFARE Classic Crypto1 custom-parity path,
    # ADR-0027) are "Supported in reader modes only, not supported in card
    # emulation modes". A Read -> Mimic flow that ran a Classic dictionary
    # attack earlier in the same process would otherwise enter listen mode
    # with these left set -- the same leftover-initiator-state class of bug
    # already fixed for tx_en/no_crc_rx.
    hal, chip = _make_hal(select_on_sense_number=1)
    hal._ensure_hw()  # bring-up already ran, as if an earlier HAL call did it
    chip.regs[0x05] = 0x80 | 0x40  # simulate leftover no_tx_par | no_rx_par
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    hal.emulate(tag, stop=_stop_after(2), on_event=None)

    assert chip.regs[0x05] == 0x00


def test_emulate_loads_pt_memory_and_mode_for_a_4_byte_uid():
    hal, chip = _make_hal(select_on_sense_number=1)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    events = []
    hal.emulate(tag, stop=_stop_after(2), on_event=events.append)

    assert chip.pt_memory[0:4] == _UID4            # NFCID1
    assert chip.pt_memory[10:12] == _ATQA           # SENS_RES
    assert chip.pt_memory[12] == 0x08               # SEL_RES level 1 == the real SAK (single cascade)
    # 0x88 = targ=1 (bit7) | om=0001 (ISO14443A passive target); 0x08 is the
    # restore-to-initiator write _exit_listen_mode() makes once emulate()
    # returns, so both must appear, in that order.
    assert 0x88 in chip.mode_definition_writes
    assert chip.mode_definition_writes[-1] == 0x08
    assert all(v & 0x30 == 0 for v in chip.aux_definition_writes)  # nfc_id<1:0>=00 -> 4-byte NFCID1
    assert chip.sense_calls >= 1
    assert {"kind": "selected"} in events


def test_emulate_seven_byte_uid_sets_two_cascade_levels_and_nfc_id1_bit():
    hal, chip = _make_hal(select_on_sense_number=1)
    tag = {"uid": ":".join(f"{b:02X}" for b in _UID7), "atqa": "00:04", "sak": 0x00}
    events = []
    hal.emulate(tag, stop=_stop_after(2), on_event=events.append)

    assert chip.pt_memory[0:7] == _UID7
    assert chip.pt_memory[10:12] == _ATQA
    assert chip.pt_memory[12] == 0x04   # SEL_RES level 1: cascade-continue
    assert chip.pt_memory[13] == 0x00   # SEL_RES level 2: the real SAK
    assert 0x10 in [v & 0x30 for v in chip.aux_definition_writes]  # nfc_id<1:0>=01 -> 7-byte NFCID1
    assert {"kind": "selected"} in events


def test_emulate_type2_tag_serves_read_and_write_after_selection():
    page4 = [0xAA, 0xBB, 0xCC, 0xDD]
    script = [
        [0x30, 4],              # Type 2 READ page 4
        [0xA2, 4] + page4,      # Type 2 WRITE page 4
        [0x50, 0x00],           # HLTA
    ]
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    pages = [bytes(4) for _ in range(8)]
    pages[4] = bytes([1, 2, 3, 4])
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00, "pages": pages}
    events = []
    hal.emulate(tag, stop=_stop_after(len(script) + 3), on_event=events.append)

    kinds = [e["kind"] for e in events]
    assert kinds == ["selected", "read", "write", "halted"]
    read_reply, write_ack = chip.sent_frames[0], chip.sent_frames[1]
    assert read_reply[:4] == [1, 2, 3, 4]  # page 4's original content, read back
    assert write_ack == [0x0A]
    # The caller's own tag dict (and its pages list) must never be mutated.
    assert tag["pages"][4] == bytes([1, 2, 3, 4])


def test_emulate_serves_a_command_that_arrived_before_the_first_clear_fifo():
    # Real hardware (2026-12-01, round 12 of docs/superpowers/specs/
    # 2026-12-01-nfc-card-emulation-design.md): a Proxmark3 `hf 14a raw -sc`
    # probe sent right after the chip's automatic SELECT was confirmed
    # transmitted over RF (per the Proxmark's own trace) but flint's log
    # showed zero commands served that session -- straight from "selected"
    # to "command session ended" with nothing in between. Root cause: the
    # reader's frame landed in the FIFO before _listen_wait_rx()'s own first
    # CLEAR_FIFO call, which unconditionally discarded both the pending
    # RX_END interrupt and the FIFO bytes before ever reading them.
    script = [[0x30, 240]]  # Type 2 READ page 240 (out of range -- NAK expected)
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1,
                          reader_sends_immediately=True)
    pages = [bytes(4) for _ in range(8)]
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00, "pages": pages}
    events = []
    hal.emulate(tag, stop=_stop_after(3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected"]
    assert chip.sent_frames == [[0x00]]  # the NAK was actually served, not lost to the race


def test_emulate_naks_out_of_range_read_instead_of_wrapping():
    # Real hardware (2026-12-01, docs/superpowers/specs/2026-12-01-nfc-card-
    # emulation-design.md round 8): a Proxmark3 probing an emulated NTAG215
    # sent a READ for page 240 (far past the tag's 135 pages) and flint's
    # modulo-wrapped reply led Proxmark to flag "Magic capabilities" and
    # under-classify it as generic "MIFARE Ultralight" instead of "NTAG
    # 2xx" -- a real Type 2 tag NAKs a start address past its own memory
    # instead of wrapping.
    script = [[0x30, 240], [0x50, 0x00]]  # Type 2 READ page 240 (out of range), then HLTA
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    pages = [bytes(4) for _ in range(8)]
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00, "pages": pages}
    events = []
    hal.emulate(tag, stop=_stop_after(len(script) + 3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected", "halted"]  # no "read" event
    assert chip.sent_frames == [[0x00]]  # NAK, not wrapped page data


def test_emulate_naks_out_of_range_write_instead_of_wrapping():
    script = [[0xA2, 240, 0xAA, 0xBB, 0xCC, 0xDD], [0x50, 0x00]]  # Type 2 WRITE page 240, then HLTA
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    pages = [bytes(4) for _ in range(8)]
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00, "pages": pages}
    events = []
    hal.emulate(tag, stop=_stop_after(len(script) + 3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected", "halted"]  # no "write" event
    assert chip.sent_frames == [[0x00]]  # NAK, not an ACK
    assert all(p == bytes(4) for p in tag["pages"])  # nothing mutated


def test_emulate_serves_get_version_when_the_tag_carries_it():
    version = [0x00, 0x04, 0x04, 0x02, 0x01, 0x00, 0x0F, 0x03]  # NTAG213, arbitrary but 8 bytes
    script = [[0x60], [0x50, 0x00]]  # GET_VERSION, then HLTA
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00,
           "pages": [bytes(4) for _ in range(8)], "version": bytes(version)}
    events = []
    hal.emulate(tag, stop=_stop_after(len(script) + 3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected", "get_version", "halted"]
    assert chip.sent_frames[0] == version


def test_emulate_ignores_get_version_when_the_tag_has_none():
    script = [[0x60], [0x50, 0x00]]  # GET_VERSION (unanswerable), then HLTA
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}  # no "version" key at all
    events = []
    hal.emulate(tag, stop=_stop_after(len(script) + 3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected", "halted"]
    assert chip.sent_frames == []  # GET_VERSION got no reply, same as a real tag that NAKs it


def test_emulate_re_arms_sense_after_a_halt():
    script = [[0x50, 0x00]]  # HLTA right after selection
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    events = []
    hal.emulate(tag, stop=_stop_after(3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected", "halted"]
    assert chip.sense_calls >= 2  # the initial arm, plus a re-arm after HALT
    # An ST support engineer on the community forum, debugging the same
    # "reader gives up on a Type 2 emulation" symptom class on this chip,
    # confirmed the host must issue GOTO_SLEEP on HLTA so the chip's
    # internal state correctly reflects ISO14443-3 HALT (silent to REQA,
    # only wakes on WUPA) before the outer loop re-arms via "Go to sense".
    assert chip.sleep_calls >= 1


def test_emulate_stop_true_immediately_never_selects():
    hal, chip = _make_hal(select_on_sense_number=1)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    events = []
    hal.emulate(tag, stop=lambda: True, on_event=events.append)
    assert events == []
    assert chip.sent_frames == []


def test_emulate_restores_initiator_mode_on_exit():
    # select_on_sense_number=99: never reached within this short run, so the
    # outer loop just idles and times out via the heartbeat path.
    hal, chip = _make_hal(select_on_sense_number=99)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    hal.emulate(tag, stop=_stop_after(1))
    assert chip.regs.get(_REG_MODE_DEFINITION) == 0x08  # targ bit cleared again
    assert chip.regs.get(_REG_AUX_DEFINITION, 0) & 0x30 == 0  # nfc_id bits cleared again


def test_emulate_puts_cc1101_to_sleep_before_entering_listen_mode():
    """ADR-0028: the CC1101 shares the Cap's power/SPI bus with this chip and
    on-device evidence links its running oscillator to short-frame (ACK/NAK)
    reception failures during listen mode."""
    calls = []
    hal, chip = _make_hal(
        select_on_sense_number=99,
        cc1101_sleep=lambda: calls.append("sleep"),
        cc1101_wake=lambda: calls.append("wake"),
    )
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    hal.emulate(tag, stop=_stop_after(1))
    assert calls == ["sleep", "wake"]  # sleep before listening, wake after


def test_emulate_wakes_cc1101_even_if_entering_listen_mode_raises(monkeypatch):
    calls = []
    hal, chip = _make_hal(
        select_on_sense_number=99,
        cc1101_sleep=lambda: calls.append("sleep"),
        cc1101_wake=lambda: calls.append("wake"),
    )

    def boom(*a, **kw):
        raise RuntimeError("listen mode entry failed")

    monkeypatch.setattr(hal, "_enter_listen_mode", boom)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    with pytest.raises(RuntimeError):
        hal.emulate(tag, stop=_stop_after(1))
    assert calls == ["sleep", "wake"]


def test_emulate_runs_normally_without_cc1101_coordination_wired():
    """No cc1101_sleep/cc1101_wake injected (e.g. a board profile with no
    CC1101) must behave exactly as before this ADR."""
    hal, chip = _make_hal(select_on_sense_number=99)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    hal.emulate(tag, stop=_stop_after(1))  # must not raise


def test_listen_wait_rx_logs_on_pure_timeout_after_selection(caplog):
    """New on-device anomaly (2026-12-02 round): a session was selected
    (I_wu_a fired) then ended with no command ever logged at all -- the old
    `if frame is None: return` branch in _listen_serve_commands() is silent.
    Diagnostic-only logging (same pattern as round 18's TX_END warning) so
    the next real-hardware repro can tell "reader never transmitted" apart
    from "reader transmitted but the frame was corrupted" (RX error)."""
    hal, chip = _make_hal()
    hal._ensure_hw()
    with caplog.at_level(logging.WARNING):
        frame = hal._listen_wait_rx(0.01)
    assert frame is None
    assert any("no command arrived" in r.getMessage() for r in caplog.records)


def test_emulate_flags_a_too_short_frame_as_likely_corrupted(caplog):
    """New on-device finding (2026-12-02 round): one real selection out of 9
    produced `ignored command [95]` -- a single byte matching only the CRC
    trailer of the expected 4-byte out-of-range READ (`30 F0 8D 5F`), i.e.
    the reader's command arrived truncated, not merely unrecognized. Every
    real ISO14443-3/Type 2 full-byte command this driver receives carries at
    least a 1-byte command plus its 2-byte CRC (3 bytes); anything shorter
    is flagged distinctly from an ordinary unrecognized-but-complete command,
    to start measuring an RX-corruption rate the same way the isolated
    short-frame test already measures a TX-reception rate (ADR-0028)."""
    script = [[0x5F]]  # exactly the real on-device symptom: a lone CRC byte
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    with caplog.at_level(logging.WARNING):
        hal.emulate(tag, stop=_stop_after(len(script) + 2), on_event=None)
    assert any("likely corrupted" in r.getMessage() for r in caplog.records)
    assert not any("ignored command" in r.getMessage() for r in caplog.records)


def test_emulate_still_logs_ignored_command_for_a_complete_unknown_frame(caplog):
    """A real unrecognized-but-complete frame (e.g. RATS, already proven
    harmless) must keep using the generic message, not the new corrupted-
    frame one -- length alone (>= 3 bytes) is the distinguishing signal."""
    script = [[0xE0, 0x80, 0x31, 0x73]]  # RATS: 4 bytes, complete, just unhandled
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
    with caplog.at_level(logging.WARNING):
        hal.emulate(tag, stop=_stop_after(len(script) + 2), on_event=None)
    assert any("ignored command" in r.getMessage() for r in caplog.records)
    assert not any("likely corrupted" in r.getMessage() for r in caplog.records)


def test_listen_wait_rx_logs_distinctly_on_rx_error(caplog):
    hal, chip = _make_hal()
    hal._ensure_hw()
    chip._set_irq(_IRQ_CRC_ERROR)
    with caplog.at_level(logging.WARNING):
        frame = hal._listen_wait_rx(0.01)
    assert frame is None
    assert any("rx error" in r.getMessage().lower() for r in caplog.records)
