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
import time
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

_REPLY_TIMEOUT_S = 0.05      # reader gives up waiting for a reply we never send
_REST_AFTER_READS = 4         # main-interrupt reads before a partial frame's tail lands

_UID4 = [0x04, 0xAB, 0xCD, 0xEF]
_UID7 = [0x04, 0x81, 0xB9, 0x52, 0xD6, 0x2A, 0x81]
_ATQA = [0x00, 0x04]


class FakeListenerChip:
    def __init__(
        self, irq_pin: int, gpio, reader_script: "list[list[int]] | None" = None,
        select_on_sense_number: int = 1, partial_first_frame_split: "int | None" = None,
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
        # Round 31: order of every direct command, and a snapshot of the
        # register files at the FIRST "Go to sense" -- i.e. the analog /
        # listen configuration as it stands while the chip is armed, before
        # _exit_listen_mode() restores anything.
        self.command_log: list[int] = []
        self.xfer_count = 0
        self.regs_at_sense: "dict[int, int] | None" = None
        self.regs_b_at_sense: "dict[int, int] | None" = None
        self.select_on_sense_number = select_on_sense_number
        self.reader_script = list(reader_script or [])
        # Reader model (half duplex, like a real PCD): the first scripted frame
        # is on the air right after SELECT; every later frame follows our
        # reply (TRANSMIT), or -- when we deliberately stay silent -- a reader
        # timeout (_REPLY_TIMEOUT_S) later. Nothing is keyed to CLEAR_FIFO
        # any more: a host that clears the FIFO mid-frame must lose data here
        # exactly as it does on the chip (round 31: the `[141, 95]` frames).
        self._awaiting_since: "float | None" = None
        # partial_first_frame_split=k: the first frame's first k bytes are in the
        # FIFO at selection (reception in progress, no RX_END yet); the rest
        # lands after _REST_AFTER_READS main-interrupt reads, then RX_END.
        self._partial_split = partial_first_frame_split
        self._rest: "list[int] | None" = None
        self._rest_reads = 0
        self._listening = False
        self.mode = -1
        self.max_speed_hz = -1
        self.opened_with = None

    def open(self, bus: int, device: int) -> None:
        self.opened_with = (bus, device)

    def close(self) -> None:
        pass

    def xfer2(self, data: list[int]) -> list[int]:
        self.xfer_count += 1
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
            if not self._fifo_read and self.reader_script:
                self._awaiting_since = time.monotonic()  # frame consumed; reader waits for our reply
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

    def _deliver_next_frame(self) -> None:
        if not self.reader_script:
            return
        self._awaiting_since = None
        frame = self.reader_script.pop(0)
        if self._partial_split is not None:
            k, self._partial_split = self._partial_split, None
            self._fifo_read = list(frame[:k])
            self._rest = list(frame[k:])
            self._rest_reads = 0
            return
        self._fifo_read = list(frame)
        self._set_irq(_IRQ_RX_END)

    def _tick_reader(self) -> None:
        """Called on every main-interrupt read: lets time-based reader events land."""
        if self._rest is not None:
            self._rest_reads += 1
            if self._rest_reads >= _REST_AFTER_READS:
                self._fifo_read += self._rest
                self._rest = None
                self._set_irq(_IRQ_RX_END)
        elif self._awaiting_since is not None and time.monotonic() - self._awaiting_since > _REPLY_TIMEOUT_S:
            self._deliver_next_frame()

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
            # Only after BOTH bytes of the 16-bit read: an event raised between
            # them would be wiped by this very read, like a real clear-on-read.
            self._tick_reader()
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
        self.command_log.append(op)
        if op == _CMD_GOTO_SENSE:
            if self.regs_at_sense is None:
                self.regs_at_sense = dict(self.regs)
                self.regs_b_at_sense = dict(self.regs_b)
            self.sense_calls += 1
            if self.sense_calls == self.select_on_sense_number:
                # Stands in for "a reader is present": on real hardware the
                # chip's own automatics would do REQA/anticollision/SELECT
                # before raising this -- there is nothing left to script in
                # software for that phase.
                self._set_irq(_IRQ_WU_A)
                self._deliver_next_frame()
            return
        if op == _CMD_GOTO_SLEEP:
            self.sleep_calls += 1
            return
        if op == 0xDB:  # CLEAR_FIFO: empties the FIFO, nothing more (see reader model above)
            self._fifo_read = []
            return
        if op in (0xC4, 0xC5):  # our own reply (TRANSMIT_WITH/WITHOUT_CRC)
            self.sent_frames.append(list(self._last_loaded))
            self._set_irq(_IRQ_TX_END)
            self._deliver_next_frame()  # the reader reacts to our reply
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
    partial_first_frame_split: "int | None" = None,
    cc1101_sleep=None, cc1101_wake=None,
) -> "tuple[RealNfcHAL, FakeListenerChip]":
    gpio = MockLinuxGpio()
    chip = FakeListenerChip(_ZERO_NFC_PINS.irq_pin, gpio, reader_script, select_on_sense_number,
                            partial_first_frame_split)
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
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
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
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00}  # Type 2, no "version" key at all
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
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00}  # Type 2: this diagnostic is its code path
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
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00}  # Type 2: this diagnostic is its code path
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


# ---------------------------------------------------------------------------
# Round 31 (2026-12-02): opt-in listen-mode tweaks, each one a documented
# difference between flint's listen configuration and M5Stack's own working
# NFC-A emulation on this exact board (M5Unit-NFC,
# emulation_layer_a_ST25R3916.cpp). OFF by default -- see the spec's
# "Thirty-first round". Every tweak must restore the value it found.
# ---------------------------------------------------------------------------

_TAG4 = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x08}
_CMD_UNMASK_RECEIVE_DATA = 0xD1


def _listen_once(monkeypatch, tweaks=None, aat=None, reader_script=None, tag=None):
    for name, value in (("FLINT_NFC_LISTEN_TWEAKS", tweaks), ("FLINT_NFC_LISTEN_AAT", aat)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    hal, chip = _make_hal(reader_script=reader_script, select_on_sense_number=1)
    n = len(reader_script or []) + 1
    hal.emulate(tag or _TAG4, stop=_stop_after(n), on_event=None)
    assert chip.regs_at_sense is not None, "listen mode was never armed"
    return hal, chip


def test_listen_tweaks_are_off_by_default(monkeypatch):
    _, chip = _listen_once(monkeypatch)
    at = chip.regs_at_sense
    assert (at[0x26], at[0x27]) == (0x82, 0x82)
    assert [chip.regs_b_at_sense[r] for r in (0x30, 0x31, 0x32, 0x33)] == [0x40, 0x03, 0x40, 0x03]
    assert 0x0F not in at                       # MRT never written
    assert at[0x02] & 0x03 == 0x01              # en_fd_c = collision-avoidance threshold (reader value)
    assert at[0x08] & 0x0D == 0x00              # auto-SENSF_RES / AP2P recognition left enabled
    assert _CMD_UNMASK_RECEIVE_DATA not in chip.command_log


def test_listen_tweak_aat_uses_m5_extremes_and_restores(monkeypatch):
    _, chip = _listen_once(monkeypatch, tweaks="aat")
    assert (chip.regs_at_sense[0x26], chip.regs_at_sense[0x27]) == (0x00, 0xFF)
    assert (chip.regs[0x26], chip.regs[0x27]) == (0x82, 0x82)


def test_listen_tweak_aat_value_comes_from_env_for_sweeping(monkeypatch):
    # ST's own advice (community thread on CE-mode sensitivity): try the four
    # extremes 00/00, FF/FF, FF/00, 00/FF and keep the one furthest from 13.56 MHz.
    _, chip = _listen_once(monkeypatch, tweaks="aat", aat="0xFF,0x00")
    assert (chip.regs_at_sense[0x26], chip.regs_at_sense[0x27]) == (0xFF, 0x00)
    assert (chip.regs[0x26], chip.regs[0x27]) == (0x82, 0x82)


def test_listen_tweak_aat_falls_back_on_unparseable_env(monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        _, chip = _listen_once(monkeypatch, tweaks="aat", aat="banana")
    assert (chip.regs_at_sense[0x26], chip.regs_at_sense[0x27]) == (0x00, 0xFF)
    assert any("FLINT_NFC_LISTEN_AAT" in r.getMessage() for r in caplog.records)


def test_listen_tweak_shoot_disables_over_and_undershoot_protection_and_restores(monkeypatch):
    _, chip = _listen_once(monkeypatch, tweaks="shoot")
    assert [chip.regs_b_at_sense[r] for r in (0x30, 0x31, 0x32, 0x33)] == [0, 0, 0, 0]
    assert [chip.regs_b[r] for r in (0x30, 0x31, 0x32, 0x33)] == [0x40, 0x03, 0x40, 0x03]


def test_listen_tweak_mrt_masks_receiver_after_own_tx_and_restores(monkeypatch):
    # M5: mrt_step=1 (512/fc), MRT = calculate_mrt(100us) clamped to its 4 minimum.
    _, chip = _listen_once(monkeypatch, tweaks="mrt")
    at = chip.regs_at_sense
    assert at[0x0F] == 0x04
    assert at[0x12] & 0x08 == 0x08              # mrt_step
    assert at[0x12] & 0xE0 == 0x00              # GPT trigger source off
    assert chip.regs[0x0F] == 0x00              # restored to what it was (never written -> 0)


def test_listen_tweak_fd_uses_automatic_field_detector_threshold_and_restores(monkeypatch):
    _, chip = _listen_once(monkeypatch, tweaks="fd")
    assert chip.regs_at_sense[0x02] & 0x03 == 0x03   # en_fd_c = 11 (automatic)
    assert chip.regs[0x02] & 0x03 == 0x01            # back to the reader value


def test_listen_tweak_ap2p_disables_unused_automatic_responders_and_restores(monkeypatch):
    _, chip = _listen_once(monkeypatch, tweaks="ap2p")
    at = chip.regs_at_sense
    assert at[0x08] & 0x0D == 0x0C                   # d_ac_ap2p | d_212/424_1r set, d_106_ac_a clear
    assert chip.regs[0x08] & 0x0C == 0x00


def test_listen_tweak_unmask_sends_unmask_receive_data_before_go_to_sense(monkeypatch):
    _, chip = _listen_once(monkeypatch, tweaks="unmask")
    assert _CMD_UNMASK_RECEIVE_DATA in chip.command_log
    assert chip.command_log.index(_CMD_UNMASK_RECEIVE_DATA) < chip.command_log.index(_CMD_GOTO_SENSE)


def test_listen_tweaks_m5_alias_enables_every_documented_difference(monkeypatch):
    _, chip = _listen_once(monkeypatch, tweaks="m5")
    at = chip.regs_at_sense
    assert (at[0x26], at[0x27]) == (0x00, 0xFF)
    assert [chip.regs_b_at_sense[r] for r in (0x30, 0x31, 0x32, 0x33)] == [0, 0, 0, 0]
    assert at[0x0F] == 0x04
    assert at[0x02] & 0x03 == 0x03
    assert at[0x08] & 0x0D == 0x0C
    assert _CMD_UNMASK_RECEIVE_DATA in chip.command_log


def test_listen_tweaks_unknown_names_are_ignored_with_a_warning(monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        _, chip = _listen_once(monkeypatch, tweaks="bogus, aat")
    assert (chip.regs_at_sense[0x26], chip.regs_at_sense[0x27]) == (0x00, 0xFF)
    assert any("bogus" in r.getMessage() for r in caplog.records)


def test_listen_entry_logs_the_active_analog_profile(monkeypatch, caplog):
    # Every on-device run must be self-describing, so a hit rate can always
    # be matched to the exact configuration that produced it.
    with caplog.at_level(logging.WARNING):
        _listen_once(monkeypatch, tweaks="aat,fd")
    msg = " ".join(r.getMessage() for r in caplog.records if "listen profile" in r.getMessage())
    assert "tweaks=aat,fd" in msg
    assert "AAT=00/FF" in msg


def test_emulate_logs_rx_end_to_transmit_latency_for_every_reply(monkeypatch, caplog):
    # Never measured before round 31: ISO14443-3 gives the reader a bounded
    # window (NFC Forum T2T: ~5 ms) and the Python path between RX_END and
    # TRANSMIT is ~10 SPI transactions long.
    with caplog.at_level(logging.WARNING):
        _listen_once(monkeypatch, reader_script=[[0x30, 0x00, 0x00, 0x00]],
                     tag={**_TAG4, "sak": 0x00, "pages": [bytes(4)] * 8})
    lines = [r.getMessage() for r in caplog.records if "reply timing" in r.getMessage()]
    assert len(lines) == 1
    assert "rx_end->TRANSMIT" in lines[0] and "TRANSMIT->TX_END" in lines[0]


# ---------------------------------------------------------------------------
# Round 31 root cause (2026-12-02): the reply to a reader must go out within
# ~5 ms, but emulate() runs in a worker thread beside a UI thread that
# re-renders an animated screen at 30 FPS on a Pi Zero-class CPU. Every SPI
# ioctl releases the GIL, and getting it back costs up to the interpreter's
# switch interval (5 ms by default) while the UI thread is busy -- with ~10
# transactions between RX_END and TRANSMIT that is tens of milliseconds.
# Measured on the device with a saturating Python thread standing in for the
# UI: switch interval 5 ms -> rx_end->TRANSMIT ~77 ms, 0/30 replies seen by the
# Proxmark; 0.2 ms -> ~4.5 ms, 29/30.
# ---------------------------------------------------------------------------

def test_emulate_shrinks_the_gil_switch_interval_for_the_session_and_restores_it(monkeypatch):
    import sys
    monkeypatch.delenv("FLINT_NFC_LISTEN_TWEAKS", raising=False)
    before = sys.getswitchinterval()
    inside = []
    hal, chip = _make_hal(select_on_sense_number=1)
    hal.emulate(_TAG4, stop=_stop_after(1), on_event=lambda e: inside.append(sys.getswitchinterval()))

    assert inside, "the session never selected"
    assert all(v == pytest.approx(0.0002) for v in inside)
    assert sys.getswitchinterval() == pytest.approx(before)


def test_emulate_restores_the_gil_switch_interval_even_if_entering_listen_mode_raises(monkeypatch):
    import sys
    before = sys.getswitchinterval()
    hal, chip = _make_hal(select_on_sense_number=1)

    def boom(*a, **kw):
        raise RuntimeError("chip refused listen mode")

    monkeypatch.setattr(hal, "_enter_listen_mode", boom)
    with pytest.raises(RuntimeError):
        hal.emulate(_TAG4, stop=_stop_after(1), on_event=None)
    assert sys.getswitchinterval() == pytest.approx(before)


# ---------------------------------------------------------------------------
# Round 31, second root cause (2026-12-02): _listen_wait_rx() cleared the FIFO
# and the interrupt flags on entry whenever RX_END had not arrived yet. If the
# worker thread woke up late -- UI thread hogging the GIL -- the reader's
# command was already mid-reception: CLEAR_FIFO wiped the bytes received so
# far and only the tail landed. On the device, 17 of 30 selections produced
# exactly `[141, 95]`, the CRC tail of `30 F0 8D 5F` (and `[2, 168]` for
# `30 00 02 A8`); the same re-read of the interrupt registers could also eat
# RX_END itself ("selected, then no command ever arrived").
# ---------------------------------------------------------------------------

def test_emulate_does_not_wipe_a_command_whose_reception_is_still_in_progress():
    script = [[0x30, 0x04, 0xAA, 0xBB]]          # READ page 4 + CRC bytes
    hal, chip = _make_hal(reader_script=script, partial_first_frame_split=2)
    pages = [bytes([i] * 4) for i in range(8)]
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00, "pages": pages}
    events = []
    hal.emulate(tag, stop=_stop_after(3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected", "read"]
    assert chip.sent_frames[0][:4] == [4, 4, 4, 4]   # page 4, served from the intact frame


def test_emulate_a_reader_that_waits_for_our_reply_gets_the_next_command_served():
    # Half-duplex reader model sanity check: READ -> reply -> WRITE -> ack -> HLTA.
    script = [[0x30, 4], [0xA2, 4, 1, 2, 3, 4], [0x50, 0x00]]
    hal, chip = _make_hal(reader_script=script)
    tag = {"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00, "pages": [bytes(4)] * 8}
    events = []
    hal.emulate(tag, stop=_stop_after(len(script) + 3), on_event=events.append)
    assert [e["kind"] for e in events] == ["selected", "read", "write", "halted"]


# ---------------------------------------------------------------------------
# Flipper Zero compatibility (round 31, user report 2026-12-02)
# ---------------------------------------------------------------------------
# The real NTAG215 reads 135/135 pages on a Flipper; the emulation read as
# "NTAG203" (42 pages) or stopped at 24/42. The app log of that session shows
# why: after GET_VERSION the Flipper sends READ_SIG (3C 00 + CRC), which a real
# NTAG21x answers with 32 bytes and we left unanswered; it then gave up on the
# session after its timeout. When GET_VERSION itself arrived late it fell back
# to the Ultralight-C probe (1A 00) and settled on NTAG203. Replies also need to
# leave quickly: every SPI transaction between RX_END and TRANSMIT can lose the
# GIL to the UI thread.

_NTAG215_VERSION = bytes.fromhex("0004040201001103")


def _ntag_tag(version=_NTAG215_VERSION):
    tag = {"uid": "04:81:B9:52:D6:2A:81", "atqa": "44:00", "sak": 0x00, "pages": [bytes(4)] * 8}
    if version is not None:
        tag["version"] = version
    return tag


def test_read_sig_gets_a_32_byte_reply_like_a_real_ntag21x():
    script = [[0x3C, 0x00, 0xA2, 0x01]]
    hal, chip = _make_hal(reader_script=script)
    events = []
    hal.emulate(_ntag_tag(), stop=_stop_after(3), on_event=events.append)
    assert chip.sent_frames == [[0] * 32]


def test_read_cnt_gets_a_3_byte_reply():
    script = [[0x39, 0x02, 0x00, 0x00]]
    hal, chip = _make_hal(reader_script=script)
    hal.emulate(_ntag_tag(), stop=_stop_after(3), on_event=None)
    assert chip.sent_frames == [[0, 0, 0]]


def test_read_sig_and_read_cnt_stay_silent_on_a_tag_that_never_had_a_version():
    # plain Ultralight (no GET_VERSION) has neither command
    script = [[0x3C, 0x00, 0xA2, 0x01], [0x39, 0x02, 0x00, 0x00]]
    hal, chip = _make_hal(reader_script=script)
    hal.emulate(_ntag_tag(version=None), stop=_stop_after(4), on_event=None)
    assert chip.sent_frames == []


# why: a real Flipper read of 135/135 pages (user report, 2026-12-02) still
# showed "password-protected pages!" and docked 2 pages to 133/135. Its
# basic read flow always finishes with PWD_AUTH (1B) using the factory
# default password FF FF FF FF, then CHECK_TEARING (3E) on counter 2 if the
# version claims single-counter support -- both unanswered here before this
# fix. An unprotected NTAG21x (the only kind scan() can ever read a usable
# page dump from) always accepts the factory default password, so matching
# that is correct for every card this emulation can actually capture.

def test_pwd_auth_with_the_factory_default_password_gets_the_default_pack():
    script = [[0x1B, 0xFF, 0xFF, 0xFF, 0xFF, 0x00, 0x00]]  # PWD_AUTH + CRC
    hal, chip = _make_hal(reader_script=script)
    hal.emulate(_ntag_tag(), stop=_stop_after(3), on_event=None)
    assert chip.sent_frames == [[0x00, 0x00]]  # default PACK


def test_pwd_auth_with_any_other_password_gets_naked():
    script = [[0x1B, 0x11, 0x22, 0x33, 0x44, 0x00, 0x00]]
    hal, chip = _make_hal(reader_script=script)
    hal.emulate(_ntag_tag(), stop=_stop_after(3), on_event=None)
    assert chip.sent_frames == [[0x00]]


def test_check_tearing_gets_the_never_torn_flag():
    script = [[0x3E, 0x02, 0x00, 0x00]]  # CHECK_TEARING counter 2 + CRC
    hal, chip = _make_hal(reader_script=script)
    hal.emulate(_ntag_tag(), stop=_stop_after(3), on_event=None)
    assert chip.sent_frames == [[0xBD]]  # MF_ULTRALIGHT_TEARING_FLAG_DEFAULT


def test_pwd_auth_and_check_tearing_stay_silent_on_a_tag_that_never_had_a_version():
    script = [[0x1B, 0xFF, 0xFF, 0xFF, 0xFF, 0x00, 0x00], [0x3E, 0x02, 0x00, 0x00]]
    hal, chip = _make_hal(reader_script=script)
    hal.emulate(_ntag_tag(version=None), stop=_stop_after(4), on_event=None)
    assert chip.sent_frames == []


# why: real hardware (2026-12-02) -- a Proxmark3's `hf mfu info` stalled on
# every one of three tries, always right after READ_CNT, never reaching
# Signature/Version/Configuration/Password the way the same read against a
# Flipper Zero did. The device log showed a 1-byte frame (0x52 -- WUPA, per
# ISO14443-3) arriving at exactly that point and being treated like any
# other unrecognized short frame: logged and ignored, leaving the session's
# 0.5s command-read timeout to run out before _arm_sense() got a chance to
# re-arm the chip's automatic responder. ISO14443-3 says WUPA always
# re-wakes a tag regardless of its current state, even already SELECTED --
# a reader may send it instead of HLTA to start a fresh read phase, and
# Proxmark's own retry window is far shorter than 0.5s.

def test_a_mid_session_wupa_ends_the_session_so_sense_re_arms_promptly():
    # Must assert on elapsed time, not just that sense_calls eventually
    # reaches 2 -- the old "log and keep waiting" fallback also gets there
    # eventually, via the 0.5s command-read timeout; that 0.5s real-time
    # stall against a reader whose own retry window is much shorter is
    # exactly the bug, so a test that doesn't measure time can't catch it
    # (confirmed: it passed before this fix was written).
    script = [[0x39, 0x02, 0x00, 0x00], [0x52]]  # READ_CNT, then WUPA (no CRC: 7-bit short frame)
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    events = []
    t0 = time.monotonic()
    hal.emulate(_ntag_tag(), stop=_stop_after(5), on_event=events.append)
    elapsed = time.monotonic() - t0
    assert [e["kind"] for e in events] == ["selected"]  # not "halted" -- this isn't HLTA
    assert chip.sense_calls >= 2  # re-armed, not left waiting on the old automatic responder
    assert elapsed < 0.3, f"took {elapsed:.3f}s -- still waiting out the 0.5s command timeout"


def test_a_mid_session_reqa_ends_the_session_too():
    script = [[0x39, 0x02, 0x00, 0x00], [0x26]]  # READ_CNT, then REQA
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    events = []
    t0 = time.monotonic()
    hal.emulate(_ntag_tag(), stop=_stop_after(5), on_event=events.append)
    elapsed = time.monotonic() - t0
    assert [e["kind"] for e in events] == ["selected"]
    assert chip.sense_calls >= 2
    assert elapsed < 0.3, f"took {elapsed:.3f}s -- still waiting out the 0.5s command timeout"


def test_read_interrupts_is_a_single_spi_transaction():
    # 0x1A..0x1D are contiguous and auto-increment: one burst instead of three
    # separate reads, on every poll of the wait loops.
    hal, chip = _make_hal()
    hal._ensure_hw()
    before = chip.xfer_count
    hal._read_interrupts()
    assert chip.xfer_count - before == 1


def test_read_interrupts_keeps_the_same_bit_layout():
    hal, chip = _make_hal()
    hal._ensure_hw()
    chip._set_irq(_IRQ_RX_END | _IRQ_WU_A | 0x0000A500)   # main, passive target, error byte
    flags = hal._read_interrupts()
    assert flags & _IRQ_RX_END and flags & _IRQ_WU_A and (flags >> 8) & 0xFF == 0xA5


def test_the_reply_path_does_not_re_read_interrupt_registers_before_transmitting(monkeypatch):
    # every SPI transaction on the RX_END -> TRANSMIT path is a GIL hand-off
    script = [[0x30, 0x04, 0xAA, 0xBB]]
    hal, chip = _make_hal(reader_script=script)

    def forbidden():
        raise AssertionError("_clear_interrupts() on the reply path")

    monkeypatch.setattr(hal, "_clear_interrupts", lambda: None)  # allowed at (re-)arm time
    calls = []
    real_send = hal._listen_send

    def spy(frame, *, with_crc):
        monkeypatch.setattr(hal, "_clear_interrupts", forbidden)
        try:
            return real_send(frame, with_crc=with_crc)
        finally:
            monkeypatch.setattr(hal, "_clear_interrupts", lambda: None)
        calls.append(1)

    monkeypatch.setattr(hal, "_listen_send", spy)
    hal.emulate(_ntag_tag(), stop=_stop_after(3), on_event=None)
    assert chip.sent_frames and chip.sent_frames[0][:4] == [0, 0, 0, 0]


def test_the_fifo_size_is_read_once_per_received_frame():
    script = [[0x30, 0x04, 0xAA, 0xBB]]
    hal, chip = _make_hal(reader_script=script)
    status_reads = []
    original = chip._read_reg_byte

    def counting(addr):
        if addr == _REG_FIFO_STATUS1:
            status_reads.append(1)
        return original(addr)

    chip._read_reg_byte = counting
    hal.emulate(_ntag_tag(), stop=_stop_after(3), on_event=None)
    assert len(status_reads) == 1


# ---------------------------------------------------------------------------
# MIFARE Classic emulation (issue #225 follow-up): AUTH + READ against a
# cracked sector's saved key/block data. No hardware -- exercises
# RealNfcHAL._listen_serve_classic_commands()/_listen_serve_classic_auth()/
# _listen_serve_classic_reads() through the same FakeListenerChip used for
# Type 2 above, with the reader's {NR,AR}/command frames precomputed with
# flint.hal._mifare_classic's own reader-side functions (the same ones
# RealNfcHAL.mifare_classic_auth()/mifare_classic_read_block() use) so this
# proves the tag-side (Listener) functions agree with the already-proven
# reader-side ones end to end, same spirit as
# test_full_classic_session_round_trip_reader_and_tag_stay_in_sync() in
# test_mifare_classic_crypto.py but through RealNfcHAL's actual register
# sequence instead of calling the pure functions directly.
# ---------------------------------------------------------------------------
from flint.hal import _mifare_classic  # noqa: E402

_CLASSIC_KEY = bytes.fromhex("A0A1A2A3A4A5")
_CLASSIC_NT = bytes.fromhex("9E3D1A7C")
_CLASSIC_NR = bytes.fromhex("01020304")
_CLASSIC_UID = "04:AB:CD:EF"
_CLASSIC_CUID = 0x04ABCDEF


def _classic_tag(blocks: "dict[int, bytes]") -> dict:
    return {"uid": _CLASSIC_UID, "atqa": "00:04", "sak": 0x08, "classic_blocks": blocks}


def test_emulate_classic_serves_a_read_after_successful_auth(monkeypatch):
    trailer = bytearray(16)
    trailer[0:6] = _CLASSIC_KEY            # key A
    trailer[6:10] = bytes([0xFF, 0x07, 0x80, 0x69])  # access bits + GPB (default-ish)
    trailer[10:16] = bytes.fromhex("B0B1B2B3B4B5")   # key B (unused here)
    target_block_data = bytes(range(16))
    blocks = {3: bytes(trailer), 1: target_block_data}

    reader_enc8, reader_parity8, reader_cipher = _mifare_classic.encrypt_reader_nonce(
        _CLASSIC_KEY, _CLASSIC_CUID, _CLASSIC_NT, _CLASSIC_NR)
    auth_response_fifo, _full, _trailing = _mifare_classic.pack_bits_with_parity(
        reader_enc8, reader_parity8)

    # The tag's AT occupies 32 bits of keystream the reader must also
    # consume before any further command, even though it never checks AT's
    # content (RealNfcHAL.mifare_classic_auth() does the same real advance).
    _mifare_classic.crypto1_word(reader_cipher, 0, False)
    read_cmd_plain = bytes([0x30, 1]) + _mifare_classic.crc_a(bytes([0x30, 1]))
    read_cmd_cipher, read_cmd_parity = _mifare_classic.encrypt_plain_frame(reader_cipher, read_cmd_plain)
    read_cmd_fifo, _full2, _trailing2 = _mifare_classic.pack_bits_with_parity(
        read_cmd_cipher, read_cmd_parity)

    script = [[0x60, 1], auth_response_fifo, read_cmd_fifo]
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    monkeypatch.setattr("flint.hal.real.nfc.os.urandom", lambda n: _CLASSIC_NT)

    events = []
    hal.emulate(_classic_tag(blocks), stop=_stop_after(len(script) + 3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected", "read"]
    assert events[1]["page"] == 1
    # sent_frames[0] is NT, sent through the standard-parity path (it is
    # plaintext, not Crypto1 keystream -- see _listen_serve_classic_auth()'s
    # docstring on why only no_rx_par, not no_tx_par, is armed before it);
    # [1] is AT (raw, packed); [2] is the encrypted block-1 reply (raw,
    # packed) -- unpack it against the SAME reader-side cipher advanced by
    # the AT's 32 bits, like a real reader.
    assert bytes(chip.sent_frames[0]) == _CLASSIC_NT
    reply_cipher_bytes = _mifare_classic.unpack_data_bytes(chip.sent_frames[2], 18)
    reply_plain = _mifare_classic.decrypt_bytes(reader_cipher, bytes(reply_cipher_bytes))
    assert reply_plain[:16] == target_block_data
    assert reply_plain[16:] == _mifare_classic.crc_a(target_block_data)


def test_emulate_classic_stays_silent_for_an_uncracked_sector(monkeypatch):
    script = [[0x60, 1]]  # AUTH for a block whose sector was never cracked
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    events = []
    hal.emulate(_classic_tag({}), stop=_stop_after(len(script) + 3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected"]
    assert chip.sent_frames == []  # no NT, no AT -- a real card with no key stays silent too


def test_emulate_classic_rejects_wrong_key_ar(monkeypatch):
    trailer = bytearray(16)
    trailer[0:6] = _CLASSIC_KEY
    blocks = {3: bytes(trailer)}

    wrong_key = bytes.fromhex("B0B1B2B3B4B5")
    reader_enc8, reader_parity8, _c = _mifare_classic.encrypt_reader_nonce(
        wrong_key, _CLASSIC_CUID, _CLASSIC_NT, _CLASSIC_NR)
    auth_response_fifo, _full, _trailing = _mifare_classic.pack_bits_with_parity(
        reader_enc8, reader_parity8)

    script = [[0x60, 1], auth_response_fifo]
    hal, chip = _make_hal(reader_script=script, select_on_sense_number=1)
    monkeypatch.setattr("flint.hal.real.nfc.os.urandom", lambda n: _CLASSIC_NT)

    events = []
    hal.emulate(_classic_tag(blocks), stop=_stop_after(len(script) + 3), on_event=events.append)

    assert [e["kind"] for e in events] == ["selected"]
    assert len(chip.sent_frames) == 1  # NT only -- no AT, since AR never verified
