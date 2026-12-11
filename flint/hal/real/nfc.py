"""Real NFC HAL — ST25R3916 via SPI on the M5Stack Cap CC1101+NFC bus.

Routed through the SP1 Cap-Bus primitives (CapSpiResolver, CapPowerStrategy,
LinuxGpio) — shares the GPIO26+EXT5V power strategy with CC1101 (both chips
live on the same Cap). Bring-up, IC-identity probe, full chip initialize()
and the NFC-A (ISO14443A) discovery/anticollision/select sequence are ported
1:1 from the vendor St25r3916Driver
(`Cap-CC1101-NFC/src/nfc/st25r3916_driver.cpp`) and validated on real
CardputerZero hardware (SP3 Passo 1/2, 2026-09-25): identity=0x2A read, and
a physical NFC-A tag scanned end to end. See
docs/superpowers/specs/2026-09-25-cap-hal-rebase-design.md.

Only NFC-A (ISO14443A) is implemented — the only protocol validated against
a real tag. ISO14443B/ISO15693 support was removed (an unvalidated,
never-working placeholder that predated this port) rather than kept as dead
fallback code.

The WUPA/anticollision/select/HALT sequence and the Type 2 READ/GET_VERSION
path above are the parts proven end to end on device. The ISO14443-4 layer
added on top of it (RATS, I/R/S-block framing, Type 2 WRITE) is logic-complete
and unit-tested against a scripted fake chip, but has NOT been exercised
against a physical ISO-DEP tag or a Type 2 WRITE exchange in this
environment — no Cap CC1101+NFC + a real DESFire/EMV/writable NTAG tag was
available. Treat it as unproven on real silicon until confirmed on device.

MIFARE Classic (mifare_classic_auth/read_block/close, issue #224) is
validated end to end on real hardware (a Cap CC1101+NFC + a MIFARE
Classic 1K card, 2026-11-30): auth with the correct key succeeds and
reads back real block data (including the card's own manufacturer block
0 and trailer access bits) on every sector tried, a wrong key correctly
fails, and a key that doesn't apply to a given sector correctly fails
without side effects. An earlier revision of _transceive_raw_with_parity()
reused antcl (ISO14443A_SETTINGS=0x01, anticollision's own bit) and got
_IRQ_NO_RESPONSE every time -- antcl is anticollision-phase-only, not a
general raw-bits-to-a-selected-tag bypass. The fix was the bits the
datasheet (DS12484 Rev 8, Table 27) actually documents for this:
no_tx_par/no_rx_par on the same register, confirmed by an ST support
engineer as the supported way to send/receive host-defined parity through
the FIFO (not antcl, and not the undocumented "Transparent mode" that
would need real-time SPI bit-banging).
"""
from __future__ import annotations

import copy
import logging
import sys
import time
from typing import Any, Callable

import os

from flint.core.errors import FlintHWLimitationError
from flint.hal import _mifare_classic
from flint.hal.cap_descriptor import CapSpiDescriptor
from flint.hal.ports import NfcPort
from flint.hal.real.cap_power import make_power_strategy
from flint.hal.real.cap_spi import CapSpiResolver
from flint.hal.real.ext5v import Ext5vPower
from flint.hal.real.linux_gpio import LinuxGpio

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# ST25R3916 SPI header bits / register addressing
# ---------------------------------------------------------------------------
_READ_REGISTER_OP = 0x40
_LOAD_FIFO_OP      = 0x80
_READ_FIFO_OP       = 0x9F

# Space-A (default) registers
_REG_IO_CONF1              = 0x00
_REG_IO_CONF2              = 0x01
_REG_OP_CONTROL            = 0x02
_REG_MODE_DEFINITION       = 0x03
_REG_BITRATE_DEFINITION    = 0x04
_REG_ISO14443A_SETTINGS    = 0x05
_REG_AUX_DEFINITION        = 0x0A
_REG_RX_CONF1              = 0x0B
_REG_RX_CONF2              = 0x0C
_REG_RX_CONF3              = 0x0D
_REG_RX_CONF4              = 0x0E
_REG_NO_RESPONSE_TIMER1    = 0x10  # 16-bit (0x10-0x11)
_REG_TIMER_EMV_CONTROL     = 0x12
_REG_NFC_FIELD_ON_GUARD    = 0x15  # space-B
_REG_MASK_MAIN_INTERRUPT   = 0x16  # 32-bit (0x16-0x19)
_REG_MAIN_INTERRUPT        = 0x1A  # 16-bit (0x1A-0x1B)
_REG_ERROR_WAKEUP_IRQ      = 0x1C
_REG_PASSIVE_TARGET_IRQ    = 0x1D
_REG_FIFO_STATUS1          = 0x1E  # 16-bit (0x1E-0x1F)
_REG_COLLISION_DISPLAY     = 0x20
_REG_TRANSMIT_BYTES1       = 0x22  # 16-bit (0x22-0x23)
_REG_AD_CONVERTER_OUTPUT   = 0x25
_REG_ANTENNA_TUNING1       = 0x26
_REG_ANTENNA_TUNING2       = 0x27
_REG_TX_DRIVER             = 0x28
_REG_PASSIVE_TARGET_MOD    = 0x29
_REG_NFCIP_PASSIVE_TARGET  = 0x08  # confirmed against the vendor driver (kRegNfcipPassiveTarget,
# Cap-CC1101-NFC/src/nfc/st25r3916_driver.cpp) -- a distinct register from
# AUX_DEFINITION (0x0A), not a reuse of it. The previous 0x0A here was a
# transcription bug from the original port: it silently modified
# AUX_DEFINITION instead of the real passive-target register during
# _initialize_chip(), so register 0x08 was never actually configured.
# Found 2026-12-01 while debugging emulate() (#225) never receiving any
# reader frame on real hardware -- see docs/superpowers/specs/
# 2026-12-01-nfc-card-emulation-design.md.
_REG_EXTERNAL_FIELD_ON     = 0x2A
_REG_EXTERNAL_FIELD_OFF    = 0x2B
_REG_AUXILIARY_DISPLAY     = 0x31
_REG_IC_IDENTITY           = 0x3F

# Space-B registers (accessed via _CMD_SPACE_B_ACCESS prefix byte)
_REG_B_EMD_SUPPRESSION      = 0x05
_REG_B_CORRELATOR_CONF1     = 0x0C
_REG_B_CORRELATOR_CONF2     = 0x0D
_REG_B_RESISTIVE_AM_MOD     = 0x2A
_REG_B_REGULATOR_DISPLAY    = 0x2C
_REG_B_OVERSHOOT1           = 0x30
_REG_B_OVERSHOOT2           = 0x31
_REG_B_UNDERSHOOT1          = 0x32
_REG_B_UNDERSHOOT2          = 0x33

# Direct commands
_CMD_SET_DEFAULT          = 0xC1
_CMD_STOP_ALL             = 0xC2
_CMD_TRANSMIT_WITH_CRC    = 0xC4
_CMD_TRANSMIT_WITHOUT_CRC = 0xC5
_CMD_TRANSMIT_WUPA        = 0xC7
_CMD_INITIAL_FIELD_ON     = 0xC8
_CMD_RESET_RX_GAIN        = 0xD5
_CMD_ADJUST_REGULATORS    = 0xD6
_CMD_CLEAR_FIFO           = 0xDB
_CMD_MEASURE_POWER_SUPPLY = 0xDF
_CMD_SPACE_B_ACCESS       = 0xFB
_CMD_TEST_ACCESS          = 0xFC

# OP_CONTROL bits
_OP_OSCILLATOR             = 0x80
_OP_RECEIVER                = 0x40
_OP_TRANSMITTER              = 0x08
_OP_WAKEUP                    = 0x04
_OP_FIELD_DETECTOR             = 0x03
_OP_FIELD_DETECTOR_CA           = 0x01

_AUX_NO_CRC_RECEIVE        = 0x80
_AUX_DISABLE_CORRELATOR    = 0x04
_AUX_DISPLAY_TX_ON         = 0x20
_AUX_DISPLAY_OSC_OK        = 0x10

# ISO14443A and NFC 106kb/s settings register (0x05) bits used for MIFARE
# Classic's custom-parity frames (datasheet DS12484 Rev 8, Table 27) --
# distinct from _select_command()'s antcl (bit 0, anticollision-phase-only,
# confirmed on real hardware not to carry bits to an already-selected tag):
# no_tx_par (bit 7) stops the chip generating TX parity so the host can
# supply its own per-byte parity bit via the FIFO bitstream (TX must use
# TRANSMIT_WITHOUT_CRC); no_rx_par (bit 6) puts the raw received bitstream
# (data + the tag's own parity bits) straight into the FIFO with no parity
# or CRC checking, 106 kbit/s only -- exactly MIFARE Classic's rate.
_ISO14443A_NO_TX_PAR = 0x80
_ISO14443A_NO_RX_PAR = 0x40
_TIMER_NRT_EMV             = 0x02

# Interrupt bitmask (main<<16(16b) | error<<8(8b) | passive(8b), matches vendor's combined uint32)
_IRQ_OSCILLATOR      = 0x80000000
_IRQ_RX_START        = 0x20000000
_IRQ_RX_END          = 0x10000000
_IRQ_TX_END          = 0x08000000
_IRQ_COLLISION       = 0x04000000
_IRQ_NO_RESPONSE     = 0x00400000
_IRQ_FIELD_COLLISION = 0x00040000
_IRQ_FIELD_GUARD_DONE = 0x00020000
_IRQ_CRC_ERROR       = 0x00008000
_IRQ_PARITY_ERROR    = 0x00004000
_IRQ_HARD_ERROR      = 0x00003000
_IRQ_RX_ERRORS       = _IRQ_CRC_ERROR | _IRQ_PARITY_ERROR | _IRQ_HARD_ERROR

_IDENTITY_TYPE_MASK = 0xF8
_ST25R3916_IDENTITY_TYPE = 0x28

# NFC Forum Type 2 Tag (Ultralight/NTAG-compatible) READ/WRITE + NDEF TLV parsing
_CMD_TYPE2_READ = 0x30
_CMD_TYPE2_WRITE = 0xA2
_CMD_TYPE2_GET_VERSION = 0x60   # NTAG21x / Ultralight EV1; older tags NAK it
_CMD_TYPE2_READ_SIG = 0x3C      # NTAG21x / EV1: 32-byte originality signature (addr byte 0x00)
_CMD_TYPE2_READ_CNT = 0x39      # NTAG21x / EV1: 24-bit NFC counter (addr byte 0x00-0x02)
_CMD_TYPE2_CHECK_TEARING = 0x3E  # NTAG21x / EV1: 1-byte tearing flag for a counter
_CMD_TYPE2_PWD_AUTH = 0x1B      # NTAG21x / EV1: 4-byte password -> 2-byte PACK or NAK
_NTAG_TEARING_FLAG_DEFAULT = 0xBD  # never-torn sentinel (datasheet default)
_NTAG_DEFAULT_PASSWORD = bytes([0xFF, 0xFF, 0xFF, 0xFF])  # factory default
_NTAG_DEFAULT_PACK = bytes([0x00, 0x00])                  # factory default
_NDEF_CC_MAGIC = 0xE1
_NDEF_TLV_NULL = 0x00
_NDEF_TLV_TERMINATOR = 0xFE
_NDEF_TLV_MESSAGE = 0x03
_MAX_NDEF_SIZE = 2040

# Total page count (NXP datasheets) for the Type 2 chips this driver can
# identify via GET_VERSION -- keyed on (product subtype, storage size code),
# version[3] and version[6] of the 8-byte reply. Only NXP-vendor (version[1]
# == 0x04) replies are looked up; anything else, or a tag that NAKs
# GET_VERSION entirely, is explicitly unknown -- see _type2_page_count. (This
# mirrors _CHIP_NAMES' three-part key (version[2], version[3], version[6]) in
# the tool layer, minus version[2]: Ultralight (0x03) and NTAG (0x04) product
# types that share a subtype/storage-size pair also share a memory layout.)
_TYPE2_PAGE_COUNTS = {
    (0x01, 0x0B): 20,   # NTAG210 / Ultralight EV1 MF0UL11
    (0x01, 0x0E): 41,   # NTAG212 / Ultralight EV1 MF0UL21
    (0x02, 0x0F): 45,   # NTAG213
    (0x02, 0x11): 135,  # NTAG215
    (0x02, 0x13): 231,  # NTAG216
}


def _type2_page_count(version: "bytes | None") -> "int | None":
    """Total addressable page count for a Type 2 tag's GET_VERSION reply, or
    None when the chip is not NXP, the reply is malformed, or it answers with
    a storage-size code this table does not cover. Never guessed."""
    if version is None or len(version) != 8 or version[1] != 0x04:
        return None
    return _TYPE2_PAGE_COUNTS.get((version[3], version[6]))

# ISO14443-4 (ISO-DEP): RATS + I/R/S-block framing for APDU exchange with a
# selected ISO-DEP tag (DESFire, EMV, MIFARE Plus SL3, NTAG 4xx, ...).
_CMD_RATS = 0xE0
_RATS_FSDI = 5                    # our declared max RX frame size (FSDI=5 -> FSC=64 B)
_RATS_FSDI_CID = _RATS_FSDI << 4  # CID=0 (no logical channel)
_ATS_FSCI_TABLE = {0: 16, 1: 24, 2: 32, 3: 40, 4: 48, 5: 64, 6: 96, 7: 128, 8: 256}
_PCB_TYPE_MASK  = 0xC0
_PCB_I_BLOCK    = 0x00
_PCB_R_BLOCK    = 0x80
_PCB_S_BLOCK    = 0xC0
_PCB_CHAINING   = 0x10
_MAX_APDU_LEN   = 254   # single-frame C-APDU limit; chaining a C-APDU is not implemented
# Generous wall-clock budget for the WTX/chaining exchange following one
# C-APDU: a card computing a cryptogram (GENERATE AC, some GPOs) can ask for
# many wait-time extensions in a row -- an 8-round fixed cap (this file's
# first cut) was hit on real hardware during EMV read (issue #67 follow-up,
# 2026-09-26); real terminals tolerate WTX chains well past that, so this is
# a time budget, not a round count.
_APDU_MAX_EXCHANGE_S = 20.0
_APDU_TRACE_LEN = 12    # frames kept for the error message if the budget runs out

# MIFARE Classic Crypto1 authentication + block read (issue #224). AUTH is a
# normal CRC'd frame (the chip's standard TRANSMIT_WITH_CRC path, like every
# other command in this file); the {NR,AR} reader response and every block
# read/write after a successful auth are NOT -- their parity bits are
# themselves keystream-encrypted, not the chip's automatic odd parity, so
# they go through _transceive_raw_with_parity() instead. See that method's
# docstring for the hardware caveat this issue explicitly calls for.
_CMD_MF_AUTH_KEY_A = 0x60
_CMD_MF_AUTH_KEY_B = 0x61
_CMD_MF_READ_BLOCK = 0x30
_MF_CLASSIC_AUTH_TIMEOUT_S = 0.012
_MF_CLASSIC_READ_TIMEOUT_S = 0.02

# Card emulation / Listener (issue #225), per the official ST25R3916/7
# datasheet (DS12484 Rev 8, the same document ADR-0027 cites for MIFARE
# Classic's parity bits -- Section 4.2.14 "Listen mode" and Section 4.5
# register tables), confirmed against real hardware on the first attempt
# NOT matching this (REQA/WUPA/anticollision/SELECT were hand-crafted over
# the FIFO in software and never received a single frame -- see
# docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md).
#
# The chip has HARDWARE-AUTOMATIC REQA/WUPA/anticollision/SELECT handling
# for NFC-A card emulation: the host loads the tag's NFCID1(UID)/SENS_RES
# (ATQA)/SEL_RES(SAK) into a dedicated PT_Memory block (a distinct SPI
# address space from the normal 6-bit register space -- its own SPI mode
# pattern, not a register write), configures Mode Definition for target
# role + ISO14443A passive-target technology, and issues the "Go to sense"
# direct command. The chip then answers REQA/WUPA/anticollision/SELECT
# entirely in hardware and raises I_wu_a (or I_wu_a* for the 7-byte-UID
# cascade case) once a reader has selected it -- no FIFO-level protocol
# crafting needed for that phase at all. Only what the datasheet calls
# "card application" traffic after selection (Type 2 READ/WRITE, HLTA) is
# still host-driven over the FIFO, same as any other transceive in this
# file -- "Handling of RATS and HLTA is up to the host" (DS12484 Rev 8
# Section 4.2.14).
_MODE_TARG = 0x80                    # bit7 of Mode definition register (0x03); 0=Initiator, 1=Target
_MODE_OM_ISO14443A_TARGET = 0x08     # om<3:0>=0001 at bits 6:3 -> "ISO14443A passive target mode" (Table 24)
_AUX_NFCID1_7BYTE = 0x10             # Auxiliary definition register (0x0A) bits 5:4 (nfc_id<1:0>): 00=4-byte UID, 01=7-byte UID
_REG_PASSIVE_TARGET_DISPLAY = 0x21   # RO, pta_state<3:0> at bits 3:0 (Table 69)
_PT_MEMORY_LOAD_A_OP = 0xA0          # SPI mode byte: PT_memory load, A-config (locations 0 on) -- Table 11
_PT_MEMORY_READ_OP = 0xBF            # SPI mode byte: PT_memory read (locations 0 on) -- Table 11
_CMD_GOTO_SENSE = 0xCD               # puts the passive-target logic into Sense (Idle) state; needs en, rx_en
_CMD_GOTO_SLEEP = 0xCE               # puts the passive-target logic into Sleep (Halt) state; needs en, rx_en
_PTA_STATE_NAMES = {                 # pta_state<3:0> (Table 69) -- diagnostic only
    0x0: "POWER_OFF", 0x1: "IDLE", 0x2: "READY_L1", 0x3: "READY_L2",
    0x5: "ACTIVE", 0x9: "HALT", 0xA: "READY_L1*", 0xB: "READY_L2*", 0xD: "ACTIVE*",
}
_IRQ_WU_A = 0x00000001               # Passive target interrupt register (0x1D) bit0: Active state reached (selected, single-cascade UID)
_IRQ_WU_A_STAR = 0x00000002          # same register bit1: Active* state reached (selected, two-cascade/7-byte UID)
_HLTA = 0x50
_SHORT_FRAME_REQA = 0x26   # ISO14443-3 7-bit short frame: wake from IDLE/READY only
_SHORT_FRAME_WUPA = 0x52   # ISO14443-3 7-bit short frame: wakes from ANY state, HALT included

# -- Round 31 (2026-12-02): opt-in listen-mode tweaks ------------------------
# Each name below is one documented DIFFERENCE between flint's listen-mode
# configuration and M5Stack's own working NFC-A emulation on this exact board
# (https://github.com/m5stack/M5Unit-NFC, src/nfc/layer/a/
# emulation_layer_a_ST25R3916.cpp, start_emulation()). All OFF unless named in
# FLINT_NFC_LISTEN_TWEAKS (comma separated; "m5" = all of them), so default
# behavior is unchanged. Each restores what it found when listen mode exits.
# This is a bisection harness, not a feature: keep only what measures better
# (docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md, round 31).
_CMD_UNMASK_RECEIVE_DATA = 0xD1      # DS12484 Rev 8 Table 12: "enables processing of received data"; resets a running MRT
_REG_MASK_RECEIVER_TIMER = 0x0F
_TIMER_MRT_STEP = 0x08               # TIMER_EMV_CONTROL (0x12) mrt_step: 1 -> 512/fc steps
_TIMER_GPT_TRIGGER_MASK = 0xE0       # TIMER_EMV_CONTROL gptc<2:0>: 000 = GPT trigger source off
_MRT_100US_AT_512FC = 0x04           # M5 calculate_mrt(100us, step512) = ceil(2.65) clamped to the register's minimum of 4 (~151us)
_PT_DEF_D_106_AC_A = 0x01            # NFCIP-1 Passive Target Definition (0x08) bit0: 1 = disable automatic NFC-A anticollision
_PT_DEF_D_212_424_1R = 0x04          # bit2: 1 = disable automatic SENSF_RES
_PT_DEF_D_AC_AP2P = 0x08             # bit3: 1 = disable AP2P frame recognition
_LISTEN_TWEAK_NAMES = ("aat", "shoot", "mrt", "fd", "ap2p", "unmask")
_LISTEN_AAT_DEFAULT = (0x00, 0xFF)   # M5 writes ANTENNA_TUNING1/2 = 0x00/0xFF for emulation (reader mode: 0x82/0x82)


def _parse_listen_tweaks(raw: str) -> "frozenset[str]":
    requested = {t.strip().lower() for t in raw.split(",") if t.strip()}
    if "m5" in requested:
        requested.discard("m5")
        requested.update(_LISTEN_TWEAK_NAMES)
    unknown = requested - set(_LISTEN_TWEAK_NAMES)
    if unknown:
        _log.warning("nfc_emulate: ignoring unknown FLINT_NFC_LISTEN_TWEAKS entries %s", sorted(unknown))
    return frozenset(requested & set(_LISTEN_TWEAK_NAMES))


def _parse_listen_aat(raw: "str | None") -> "tuple[int, int]":
    if raw is None or not raw.strip():
        return _LISTEN_AAT_DEFAULT
    try:
        first, second = (int(part, 0) for part in raw.split(","))
        if not (0 <= first <= 0xFF and 0 <= second <= 0xFF):
            raise ValueError("out of byte range")
        return first, second
    except ValueError:
        _log.warning("nfc_emulate: unparseable FLINT_NFC_LISTEN_AAT=%r (want 'T1,T2', e.g. '0x00,0xFF'), using %s",
                     raw, _LISTEN_AAT_DEFAULT)
        return _LISTEN_AAT_DEFAULT


_LISTEN_IDLE_TIMEOUT_S = 0.05
# ROOT CAUSE of "our reply never reaches the reader" (round 31, 2026-12-02).
# A reader gives a Type 2 tag about 5 ms to answer. emulate() runs in a worker
# thread next to the UI thread, which re-renders every screen at 30 FPS on a
# Pi Zero-class CPU (flint/main.py has no idle/dirty logic; the Emulating
# screen also animates). Every SPI ioctl releases the GIL, and taking it back
# costs up to the interpreter's switch interval -- 5 ms by default -- while
# the UI thread is busy. About ten transactions sit between RX_END and
# TRANSMIT, so the reply slipped to tens of milliseconds and the reader had
# already given up, even though TX_END fired and the chip "sent" it. Measured
# on the device with a saturating Python thread standing in for the UI:
#   switch interval 5 ms   -> rx_end->TRANSMIT ~77 ms, Proxmark saw 0/30
#   switch interval 0.2 ms -> rx_end->TRANSMIT ~4.5 ms, Proxmark saw 29/30
# Scoped to the emulation session (restored in emulate()'s finally), because
# it is an interpreter-wide setting.
_LISTEN_SWITCH_INTERVAL_S = 0.0002
# 0.2s observed too short on real hardware (2026-12-01): a Flipper Zero read
# page 0, tried RATS twice (correctly ignored -- RATS is ISO-DEP only, this
# tag's SAK doesn't support it), then the session timed out and re-armed
# before the reader could follow up with GET_VERSION, which never arrived.
# UNVALIDATED whether a larger budget is the actual fix or just gives more
# margin to the same underlying race.
_LISTEN_COMMAND_TIMEOUT_S = 0.5

_POWER_SETTLE_S = 0.1   # confirmed on device: ~100ms between power-configured and SPI-open log lines
_SPI_SETTLE_S   = 0.05  # vendor St25r3916Driver::initialize() sleeps 50ms before probing identity
_PROBE_ATTEMPTS = 5
_PROBE_INTERVAL_S = 0.02

_MISO_PULL_WHEN_DESELECTED = True  # matches M5's Cap driver / confirmed IO_CONF2=0x3C on device
_MISO_PULL_WHEN_SELECTED = True


def _select_command(level: int) -> int:
    return 0x91 + level * 2  # SEL_CASCADE_LEVEL_{1,2,3} = 0x93/0x95/0x97


def _no_response_timer_value(timeout_s: float, slow_step: bool) -> int:
    carrier_hz = 13_560_000
    step = 4096 if slow_step else 64
    ms = max(1, round(timeout_s * 1000))
    numerator = ms * carrier_hz
    denominator = step * 1000
    value = (numerator + denominator - 1) // denominator
    return max(1, min(value, 0xFFFF))


class RealNfcHAL(NfcPort):
    def __init__(
        self,
        pins: Any,
        exec_fn: "Callable[[list[str]], tuple[int, str]] | None" = None,
        gpio: Any = None,
        ext5v: Any = None,
        spi_factory: "Callable[[], Any] | None" = None,
        device_exists: "Callable[[str], bool] | None" = None,
        apdu_max_exchange_s: float = _APDU_MAX_EXCHANGE_S,
        cc1101_sleep: "Callable[[], None] | None" = None,
        cc1101_wake: "Callable[[], None] | None" = None,
    ) -> None:
        self._pins = pins
        self._exec = exec_fn
        self._gpio = gpio
        self._ext5v = ext5v
        self._spi_factory = spi_factory
        self._apdu_max_exchange_s = apdu_max_exchange_s
        self._device_exists = device_exists
        # ADR-0028: the CC1101 shares the Cap's power/SPI bus with this chip;
        # its always-running oscillator is linked to listen-mode short-frame
        # (ACK/NAK) reception failures. Both optional -- a board profile with
        # no CC1101 wires neither and emulate() runs exactly as before.
        self._cc1101_sleep = cc1101_sleep
        self._cc1101_wake = cc1101_wake
        # Round 31: active FLINT_NFC_LISTEN_TWEAKS, what each one overwrote
        # (space_b, reg, mask, saved bits) so _exit_listen_mode() can put it
        # back, and when the last reader frame finished arriving (for the
        # RX_END -> TRANSMIT latency log).
        self._listen_tweaks: "frozenset[str]" = frozenset()
        self._listen_restore: "list[tuple[bool, int, int, int]]" = []
        self._listen_rx_end_t: float = 0.0
        self._listen_raw_tx_end_t: float = 0.0
        self._spi: Any = None
        self._stored_interrupts: int = 0
        # Mirrors vendor _discovery_enabled: True while the NFC-A field is
        # configured and radiating, False after _stop_nfc_a().
        self._discovery_enabled: bool = False
        # ISO-DEP session opened by apdu_select(), consumed by
        # apdu_transceive() and released by apdu_close().
        self._apdu_active: bool = False
        self._apdu_block_num: int = 0
        # MIFARE Classic session opened by mifare_classic_auth(),
        # consumed by mifare_classic_read_block() and released by
        # mifare_classic_close(). _classic_cipher is the running
        # Crypto1 keystream state for this sector (flint/hal/_mifare_classic.py).
        self._classic_auth_active: bool = False
        self._classic_cipher: "Any" = None
        self._classic_sector: "int | None" = None
        self._classic_block_count: "int | None" = None

    def _default_spi(self) -> Any:
        import spidev
        return spidev.SpiDev()

    # -- bring-up ------------------------------------------------------- #

    def _ensure_hw(self) -> None:
        if self._spi is not None:
            return

        if self._gpio is None:
            self._gpio = LinuxGpio()
        if self._ext5v is None:
            self._ext5v = Ext5vPower()

        power = make_power_strategy(self._pins.power_strategy, gpio=self._gpio, ext5v=self._ext5v)
        power.enable()
        self._gpio.request_input(self._pins.irq_pin, edge="rising")
        time.sleep(_POWER_SETTLE_S)

        descriptor = CapSpiDescriptor(
            expected_dev=f"/dev/spidev{self._pins.spi_bus}.{self._pins.spi_dev}",
            overlay=self._pins.overlay,
        )
        CapSpiResolver(descriptor, exec_fn=self._exec, device_exists=self._device_exists).resolve()

        spi = (self._spi_factory or self._default_spi)()
        spi.open(self._pins.spi_bus, self._pins.spi_dev)
        spi.mode = self._pins.spi_mode
        spi.max_speed_hz = self._pins.spi_speed_hz
        spi.bits_per_word = 8

        self._spi = spi
        try:
            time.sleep(_SPI_SETTLE_S)
            self._probe_identity()
            self._initialize_chip()
            self._configure_nfc_a()
            self._discovery_enabled = True
        except Exception:
            self._spi = None
            self._discovery_enabled = False
            raise

    def _probe_identity(self) -> int:
        identity = 0
        for _ in range(_PROBE_ATTEMPTS):
            identity = self._read_reg(_REG_IC_IDENTITY)
            if (identity & _IDENTITY_TYPE_MASK) == _ST25R3916_IDENTITY_TYPE:
                return identity
            time.sleep(_PROBE_INTERVAL_S)
        raise RuntimeError(f"ST25R3916 probe failed: unexpected identity 0x{identity:02X} (expected type bits 0x28)")

    def _initialize_chip(self) -> None:
        """Full chip bring-up: errata, IO config, field detector calibration.

        Ported from St25r3916Driver::initialize() (post-identity-probe half).
        """
        self._direct_command(_CMD_STOP_ALL)
        self._modify_reg(_REG_OP_CONTROL, 0, _OP_TRANSMITTER | _OP_RECEIVER)
        time.sleep(0.002)

        self._direct_command(_CMD_SET_DEFAULT)
        self._direct_command(_CMD_TEST_ACCESS, [0x04, 0x10])  # overheat-protection errata, required post-SetDefault

        miso_pulls = (0x08 if _MISO_PULL_WHEN_DESELECTED else 0) | (0x10 if _MISO_PULL_WHEN_SELECTED else 0)
        self._write_regs(_REG_IO_CONF1, [0x07, 0x24 | miso_pulls])
        self._write_reg(_REG_TX_DRIVER, 0xD0)

        self._write_reg_b(_REG_B_RESISTIVE_AM_MOD, 0x80)
        self._write_reg_b(_REG_B_RESISTIVE_AM_MOD, 0x00)
        self._write_reg(_REG_EXTERNAL_FIELD_ON, 0x13)
        self._write_reg(_REG_EXTERNAL_FIELD_OFF, 0x02)
        self._modify_reg(_REG_NFCIP_PASSIVE_TARGET, 0x50, 0xF0)
        self._write_reg(_REG_PASSIVE_TARGET_MOD, 0x5F)
        self._write_reg_b(_REG_B_EMD_SUPPRESSION, 0x40)
        self._write_reg(_REG_ANTENNA_TUNING1, 0x82)
        self._write_reg(_REG_ANTENNA_TUNING2, 0x82)
        self._direct_command(_CMD_CLEAR_FIFO)

        self._write_reg32(_REG_MASK_MAIN_INTERRUPT, 0xFFFFFFFF)
        self._clear_interrupts()
        self._enable_oscillator()
        self._write_reg32(_REG_MASK_MAIN_INTERRUPT, 0)

        self._direct_command(_CMD_MEASURE_POWER_SUPPLY)
        time.sleep(0.001)
        self._read_reg(_REG_AD_CONVERTER_OUTPUT)  # logged upstream on the vendor side only

        self._direct_command(_CMD_ADJUST_REGULATORS)
        time.sleep(0.005)
        self._read_reg_b(_REG_B_REGULATOR_DISPLAY)

    def _configure_nfc_a(self) -> None:
        self._direct_command(_CMD_STOP_ALL)
        self._modify_reg(_REG_OP_CONTROL, 0, _OP_WAKEUP)

        self._write_reg(_REG_MODE_DEFINITION, 0x08)
        self._write_reg(_REG_BITRATE_DEFINITION, 0x00)
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
        self._modify_reg(_REG_TIMER_EMV_CONTROL, 0, _TIMER_NRT_EMV)
        self._modify_reg(_REG_AUX_DEFINITION, 0, _AUX_DISABLE_CORRELATOR)
        self._write_reg_b(_REG_B_OVERSHOOT1, 0x40)
        self._write_reg_b(_REG_B_OVERSHOOT2, 0x03)
        self._write_reg_b(_REG_B_UNDERSHOOT1, 0x40)
        self._write_reg_b(_REG_B_UNDERSHOOT2, 0x03)
        self._write_reg_b(_REG_B_CORRELATOR_CONF1, 0x47)
        self._write_reg_b(_REG_B_CORRELATOR_CONF2, 0x00)
        self._write_reg(_REG_RX_CONF1, 0x08)
        self._write_reg(_REG_RX_CONF2, 0x2D)
        self._write_reg(_REG_RX_CONF3, 0xD8)
        self._write_reg(_REG_RX_CONF4, 0x22)
        self._direct_command(_CMD_RESET_RX_GAIN)
        self._write_reg32(_REG_MASK_MAIN_INTERRUPT, 0)
        self._clear_interrupts()
        self._enable_field()

    def _enable_oscillator(self) -> None:
        self._modify_reg(_REG_MASK_MAIN_INTERRUPT, 0, 0x80)
        self._clear_interrupts()
        self._modify_reg(_REG_OP_CONTROL, _OP_OSCILLATOR, 0)
        self._wait_for_interrupt(_IRQ_OSCILLATOR, 0.05)
        for _ in range(10):
            if self._read_reg(_REG_AUXILIARY_DISPLAY) & _AUX_DISPLAY_OSC_OK:
                return
            time.sleep(0.001)
        raise RuntimeError("ST25R3916 oscillator did not report stable within 60 ms")

    def _enable_field(self) -> None:
        self._direct_command(_CMD_STOP_ALL)
        self._modify_reg(_REG_OP_CONTROL, 0, _OP_TRANSMITTER | _OP_RECEIVER | _OP_WAKEUP | _OP_FIELD_DETECTOR)
        self._modify_reg(_REG_OP_CONTROL, _OP_FIELD_DETECTOR_CA, _OP_FIELD_DETECTOR)
        self._write_reg_b(_REG_NFC_FIELD_ON_GUARD, 33)  # 75us + 33*151us ~= 5.06ms
        self._clear_interrupts()
        self._direct_command(_CMD_INITIAL_FIELD_ON)

        flags = self._wait_for_interrupt(_IRQ_FIELD_GUARD_DONE | _IRQ_FIELD_COLLISION, 0.015)
        if flags & _IRQ_FIELD_COLLISION:
            raise RuntimeError("external RF field detected during collision avoidance")
        if not (flags & _IRQ_FIELD_GUARD_DONE):
            raise RuntimeError("NFC field-on guard timer did not complete")

        self._modify_reg(_REG_OP_CONTROL, _OP_RECEIVER, _OP_WAKEUP)
        operation = self._read_reg(_REG_OP_CONTROL)
        if not (operation & _OP_TRANSMITTER):
            raise RuntimeError("RF transmitter enable was not retained after field-on guard time")

    # -- low-level register / FIFO / interrupt I/O ---------------------- #

    def _xfer(self, data: list[int]) -> list[int]:
        return self._spi.xfer2(data)

    def _read_reg(self, reg: int) -> int:
        return self._read_regs(reg, 1)[0]

    def _read_regs(self, reg: int, size: int) -> list[int]:
        rx = self._xfer([_READ_REGISTER_OP | (reg & 0x3F)] + [0x00] * size)
        return rx[1:1 + size]

    def _write_reg(self, reg: int, value: int) -> None:
        self._write_regs(reg, [value])

    def _write_regs(self, reg: int, values: list[int]) -> None:
        self._xfer([reg & 0x3F] + list(values))

    def _write_reg16(self, reg: int, value: int) -> None:
        self._write_regs(reg, [(value >> 8) & 0xFF, value & 0xFF])

    def _write_reg32(self, reg: int, value: int) -> None:
        self._write_regs(reg, [(value >> 24) & 0xFF, (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF])

    def _read_reg16(self, reg: int) -> int:
        b = self._read_regs(reg, 2)
        return (b[0] << 8) | b[1]

    def _read_reg_b(self, reg: int) -> int:
        rx = self._xfer([_CMD_SPACE_B_ACCESS, _READ_REGISTER_OP | (reg & 0x3F), 0x00])
        return rx[2]

    def _write_reg_b(self, reg: int, value: int) -> None:
        self._xfer([_CMD_SPACE_B_ACCESS, reg & 0x3F, value])

    def _modify_reg(self, reg: int, set_mask: int, clear_mask: int) -> None:
        current = self._read_reg(reg)
        updated = (current & ~clear_mask) | set_mask
        if updated != current:
            self._write_reg(reg, updated)

    def _direct_command(self, cmd: int, data: "list[int] | None" = None) -> None:
        self._xfer([cmd] + (list(data) if data else []))

    def _fifo_size(self) -> int:
        status = self._read_reg16(_REG_FIFO_STATUS1)
        return (status >> 8) | ((status & 0x00C0) << 2)

    def _write_fifo(self, values: list[int]) -> None:
        self._xfer([_LOAD_FIFO_OP] + list(values))

    def _pt_memory_load(self, values: list[int]) -> None:
        """Loads PT_Memory (A-config: NFCID1/SENS_RES/SEL_RES for NFC-A card
        emulation, locations 0 on) -- a distinct SPI address space from the
        normal register map, not a register write (DS12484 Rev 8 Table 11)."""
        self._xfer([_PT_MEMORY_LOAD_A_OP] + list(values))

    def _pt_memory_read(self, count: int) -> list[int]:
        """Reads back PT_Memory from location 0 -- diagnostic only, to
        confirm a _pt_memory_load() write actually landed. DS12484 Rev 8
        Table 11: "A 0 byte is presented to the passive target memory to
        support reading at all SPI speeds" -- one extra latency byte beyond
        the usual command-echo byte this file's _xfer() convention already
        accounts for (confirmed on real hardware 2026-12-01: an unshifted
        read came back as the written payload shifted right by one, with a
        leading 0)."""
        rx = self._xfer([_PT_MEMORY_READ_OP] + [0x00] * (count + 1))
        return rx[2:2 + count]

    def _read_fifo_bytes(self, capacity: int, available: "int | None" = None) -> list[int]:
        if available is None:
            available = self._fifo_size()
        if available == 0:
            return []
        n = min(available, capacity)
        rx = self._xfer([_READ_FIFO_OP] + [0x00] * n)
        return rx[1:1 + n]

    def _set_transmit_length(self, num_bytes: int, trailing_bits: int = 0) -> None:
        self._write_reg16(_REG_TRANSMIT_BYTES1, (num_bytes << 3) | trailing_bits)

    def _irq_asserted(self) -> bool:
        return self._gpio.get_value(self._pins.irq_pin)

    def _read_interrupts(self) -> int:
        # 0x1A main, 0x1B timer/NFC, 0x1C error/wake-up, 0x1D passive target are
        # contiguous and auto-increment: one SPI transaction instead of three.
        # Every transaction releases the GIL and has to win it back from the UI
        # thread, so this also shortens the reply path (round 31). MOSI stays 0
        # after the address byte, as ES0513 section 1.2.3 requires.
        main, timer_nfc, error, passive = self._read_regs(_REG_MAIN_INTERRUPT, 4)
        return (main << 24) | (timer_nfc << 16) | (error << 8) | passive

    def _clear_interrupts(self) -> None:
        self._stored_interrupts = 0
        for _ in range(4):
            self._read_interrupts()
            if not self._irq_asserted():
                break

    def _wait_for_interrupt(self, flags: int, timeout_s: float) -> int:
        deadline = time.monotonic() + max(timeout_s, 0.0)
        while True:
            if self._irq_asserted():
                for _ in range(4):
                    self._stored_interrupts |= self._read_interrupts()
                    if not self._irq_asserted():
                        break

            matched = self._stored_interrupts & flags
            if matched:
                self._stored_interrupts &= ~matched
                return matched

            now = time.monotonic()
            if now >= deadline:
                return 0
            remaining = deadline - now
            slice_s = max(min(remaining, 0.002), 0.001)
            if self._gpio.wait_edge(self._pins.irq_pin, slice_s):
                self._stored_interrupts |= self._read_interrupts()
            else:
                self._stored_interrupts |= self._read_interrupts()

    # -- NFC-A discovery / anticollision / select ------------------------ #

    def _prepare_transceive(self) -> None:
        self._direct_command(_CMD_STOP_ALL)
        self._direct_command(_CMD_RESET_RX_GAIN)

    def _set_no_response_timeout(self, timeout_s: float) -> None:
        slow_step = (self._read_reg(_REG_TIMER_EMV_CONTROL) & 0x01) != 0
        self._write_reg16(_REG_NO_RESPONSE_TIMER1, _no_response_timer_value(timeout_s, slow_step))

    def _request_wakeup(self) -> "list[int] | None":
        """Sends WUPA and reads ATQA. Returns the 2-byte ATQA, or None if no tag answered."""
        self._prepare_transceive()
        self._set_no_response_timeout(0.004)
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
        self._modify_reg(_REG_AUX_DEFINITION, _AUX_NO_CRC_RECEIVE, 0)
        self._clear_interrupts()
        self._direct_command(_CMD_CLEAR_FIFO)
        self._set_transmit_length(0)
        self._direct_command(_CMD_TRANSMIT_WUPA)

        flags = self._wait_for_interrupt(_IRQ_RX_END | _IRQ_COLLISION | _IRQ_NO_RESPONSE | _IRQ_RX_ERRORS, 0.006)
        if (flags & _IRQ_RX_ERRORS) or not (flags & (_IRQ_RX_END | _IRQ_COLLISION)):
            return None

        for _ in range(3):
            if self._fifo_size() >= 2:
                break
            time.sleep(0.001)
        atqa = self._read_fifo_bytes(2)
        return atqa if len(atqa) == 2 else None

    def _anticollision_level(self, level: int) -> "list[int] | None":
        """Cascade-level anticollision with bit-level collision resolution.

        Returns the 5-byte response (4 UID/cascade bytes + BCC), or None on failure.
        """
        self._set_no_response_timeout(0.008)
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x01)
        self._modify_reg(_REG_AUX_DEFINITION, 0, _AUX_NO_CRC_RECEIVE)

        frame = [_select_command(level), 0x20, 0, 0, 0, 0, 0]
        sent_bytes = 2
        sent_bits = 0
        response = [0, 0, 0, 0, 0]
        response_offset = 0
        collision_byte = 1

        for _attempt in range(32):
            self._prepare_transceive()
            self._clear_interrupts()
            self._direct_command(_CMD_CLEAR_FIFO)
            frame_len = sent_bytes + (1 if sent_bits else 0)
            self._write_fifo(frame[:frame_len])
            self._set_transmit_length(sent_bytes, sent_bits)
            self._direct_command(_CMD_TRANSMIT_WITHOUT_CRC)

            flags = self._wait_for_interrupt(_IRQ_RX_END | _IRQ_COLLISION | _IRQ_NO_RESPONSE | _IRQ_RX_ERRORS, 0.01)
            collision = bool(flags & _IRQ_COLLISION)
            if not collision and not (flags & _IRQ_RX_END):
                return None

            if response_offset >= len(response):
                return None
            chunk = self._read_fifo_bytes(len(response) - response_offset)
            actual = len(chunk)
            if actual == 0:
                return None
            response[response_offset:response_offset + actual] = chunk

            if not collision:
                return response

            collision_display = self._read_reg(_REG_COLLISION_DISPLAY)
            collision_bytes = (collision_display >> 4) & 0x0F
            collision_bits = (collision_display >> 1) & 0x07
            if response_offset + actual > len(response) or collision_bytes < 2 or collision_bytes > 6:
                return None

            collision_byte = response[response_offset + actual - 1]
            collision_byte = collision_byte | (1 << collision_bits)
            sent_bytes = collision_bytes + (1 if collision_bits == 7 else 0)
            sent_bits = (collision_bits + 1) & 0x07
            if sent_bytes >= len(frame):
                return None
            frame[1] = (sent_bytes << 4) | sent_bits
            frame[2 + response_offset:2 + response_offset + actual] = response[response_offset:response_offset + actual]
            frame[sent_bytes] = collision_byte
            response_offset = actual - 1

            if sent_bits:
                response[response_offset] = (response[response_offset] >> sent_bits) << sent_bits
                response[response_offset] = response[response_offset] | collision_byte

        return None

    def _transceive_with_crc_upto(
        self, frame: list[int], max_len: int, timeout_s: float = 0.008, *, crc_receive: bool = True,
    ) -> "list[int] | None":
        """Sends `frame` (CRC appended by the chip on transmit) and reads back
        whatever the tag answered, up to `max_len` bytes. Use this over
        _transceive_with_crc() when the reply length is not fixed in advance
        (RATS, ISO-DEP I/R/S-blocks); returns None on timeout/error/empty
        response.

        `crc_receive=False` for a reply that carries no CRC of its own --
        Type 2 WRITE's 4-bit ACK, like WUPA/anticollision above. Left True
        (the default) requesting CRC on the reply makes the chip flag a
        spurious CRC error on a CRC-less frame and drop it exactly like a
        timeout -- the root cause of WRITE always failing regardless of
        message size on real hardware (issue #73 follow-up, 2026-09-26).

        `_AUX_NO_CRC_RECEIVE` only changes whether the chip *expects* a
        trailing CRC to strip/validate -- confirmed on a real CardputerZero
        + MIFARE Classic card (issue #224 follow-up, 2026-11-30) that the
        chip still raises `_IRQ_CRC_ERROR` for a reply long enough to look
        like it should carry one (e.g. a 4-byte NT), even with
        `crc_receive=False` and the real bytes sitting in the FIFO exactly
        as sent. Type 2 WRITE's ACK never surfaced this because that call
        site already treats a failed ACK read as informational only (same
        issue #73 follow-up) -- it never depended on this return value.
        `crc_receive=False` therefore also drops `_IRQ_CRC_ERROR` from the
        failure gate below; parity/hard errors still fail the exchange.
        """
        self._prepare_transceive()
        self._set_no_response_timeout(timeout_s)
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
        if crc_receive:
            self._modify_reg(_REG_AUX_DEFINITION, 0, _AUX_NO_CRC_RECEIVE)
        else:
            self._modify_reg(_REG_AUX_DEFINITION, _AUX_NO_CRC_RECEIVE, 0)
        self._clear_interrupts()
        self._direct_command(_CMD_CLEAR_FIFO)
        self._write_fifo(frame)
        self._set_transmit_length(len(frame))
        self._direct_command(_CMD_TRANSMIT_WITH_CRC)

        # Wait on the full error mask regardless of crc_receive: confirmed on
        # real hardware (issue #224 follow-up, 2026-11-30) that narrowing the
        # _wait_for_interrupt() mask itself to drop _IRQ_CRC_ERROR made RX_END
        # stop being reported as matched at all, not just CRC_ERROR -- only
        # the pass/fail *decision* below should ignore CRC_ERROR.
        flags = self._wait_for_interrupt(_IRQ_RX_END | _IRQ_NO_RESPONSE | _IRQ_RX_ERRORS, timeout_s + 0.002)
        error_mask = _IRQ_RX_ERRORS if crc_receive else (_IRQ_RX_ERRORS & ~_IRQ_CRC_ERROR)
        if (flags & (_IRQ_NO_RESPONSE | error_mask)) or not (flags & _IRQ_RX_END):
            return None

        for _ in range(3):
            if self._fifo_size() > 0:
                break
            time.sleep(0.001)
        response = self._read_fifo_bytes(max_len)
        return response if response else None

    def _transceive_with_crc(self, frame: list[int], expected_len: int, timeout_s: float = 0.008) -> "list[int] | None":
        """Sends `frame` (CRC appended by the chip) and reads back exactly
        `expected_len` bytes, or None on timeout/error/short response."""
        response = self._transceive_with_crc_upto(frame, expected_len, timeout_s)
        return response if response is not None and len(response) == expected_len else None

    def _select_level(self, level: int, anticollision: list[int]) -> "int | None":
        """Sends SELECT for the given cascade level. Returns SAK, or None on failure."""
        frame = [_select_command(level), 0x70] + list(anticollision)
        response = self._transceive_with_crc(frame, 3, timeout_s=0.008)
        return response[0] if response is not None else None

    def _transceive_raw_with_parity(
        self, data: bytes, parity: "list[bool]", response_data_bytes: int, timeout_s: float,
    ) -> "list[int] | None":
        """Sends `data` with one custom parity bit after each byte (MIFARE
        Classic's {NR,AR} auth response and every post-auth block command
        need this -- their parity is itself keystream-encrypted, not the
        chip's automatic odd parity) and returns up to `response_data_bytes`
        decoded data bytes from the reply, discarding the tag's own
        per-byte parity bits the same way (flint never needs to check
        them -- see mifare_classic_auth()'s docstring).

        HARDWARE STATUS: validated on a real Cap CC1101+NFC + a MIFARE
        Classic 1K card (issue #224, 2026-11-30): a correct key reads back
        real block data on every sector tried, a wrong key fails cleanly,
        no corruption either way. The register value is no_tx_par (0x80)
        | no_rx_par (0x40) on ISO14443A_SETTINGS -- the datasheet (DS12484
        Rev 8, Table 27) bits for host-defined parity through the FIFO, as
        confirmed by an ST support engineer. An earlier revision reused
        antcl (0x01, anticollision's own bit, proven on hardware for
        anticollision only) and got _IRQ_NO_RESPONSE every time against
        the same card -- antcl is anticollision-phase-only (pre-SELECT),
        not a general raw-bits-to-a-selected-tag bypass; it is not the
        undocumented, SPI-bit-banging-unfriendly "Transparent mode" ST
        mentions elsewhere either. See docs/superpowers/specs/2026-11-30-
        mifare-classic-hw-findings.md for the full diagnostic trail
        (both the antcl dead end and the no_tx_par/no_rx_par fix).
        """
        fifo, full_bytes, trailing_bits = _mifare_classic.pack_bits_with_parity(data, parity)
        self._prepare_transceive()
        self._set_no_response_timeout(timeout_s)
        self._write_reg(_REG_ISO14443A_SETTINGS, _ISO14443A_NO_TX_PAR | _ISO14443A_NO_RX_PAR)
        self._modify_reg(_REG_AUX_DEFINITION, 0, _AUX_NO_CRC_RECEIVE)
        self._clear_interrupts()
        self._direct_command(_CMD_CLEAR_FIFO)
        self._write_fifo(fifo)
        self._set_transmit_length(full_bytes, trailing_bits)
        self._direct_command(_CMD_TRANSMIT_WITHOUT_CRC)

        flags = self._wait_for_interrupt(_IRQ_RX_END | _IRQ_NO_RESPONSE | _IRQ_RX_ERRORS, timeout_s + 0.002)
        if (flags & (_IRQ_NO_RESPONSE | _IRQ_RX_ERRORS)) or not (flags & _IRQ_RX_END):
            return None

        needed_fifo_bytes = (response_data_bytes * 9 + 7) // 8
        for _ in range(3):
            if self._fifo_size() >= needed_fifo_bytes:
                break
            time.sleep(0.001)
        raw = self._read_fifo_bytes(needed_fifo_bytes)
        if len(raw) < needed_fifo_bytes:
            return None
        out = _mifare_classic.unpack_data_bytes(raw, response_data_bytes)
        return out if len(out) == response_data_bytes else None

    def mifare_classic_auth(
        self, block: int, key: bytes, key_type: str, timeout_s: float = 3.0,
    ) -> bool:
        if len(key) != 6:
            raise ValueError("key must be exactly 6 bytes")
        if key_type not in ("A", "B"):
            raise ValueError("key_type must be 'A' or 'B'")
        self._apdu_active = False
        self._classic_auth_active = False
        self._ensure_hw()
        try:
            self._start_nfc_a()
            found = self._select_any_tag()
            if found is None:
                return False
            block_count = _mifare_classic.block_count_for_sak(found["sak"])
            if block_count is None:
                self._halt_selected_tag()
                return False
            uid_bytes = bytes(int(b, 16) for b in found["uid"].split(":"))
            cuid = int.from_bytes(uid_bytes[-4:], "big")
            cmd = _CMD_MF_AUTH_KEY_A if key_type == "A" else _CMD_MF_AUTH_KEY_B
            nt_list = self._transceive_with_crc_upto(
                [cmd, block], 4, _MF_CLASSIC_AUTH_TIMEOUT_S, crc_receive=False)
            if nt_list is None or len(nt_list) != 4:
                self._halt_selected_tag()
                return False
            nt = bytes(nt_list)
            nr = os.urandom(4)
            enc8, parity8, cipher = _mifare_classic.encrypt_reader_nonce(key, cuid, nt, nr)
            at = self._transceive_raw_with_parity(enc8, parity8, 4, _MF_CLASSIC_AUTH_TIMEOUT_S)
            if at is None:
                self._halt_selected_tag()
                return False
            # AT's content is never checked (flint never decrypts it, same
            # as Momentum's poller -- a wrong key is already caught by the
            # tag going silent at the auth-response exchange above); this
            # mirrors Momentum's own extra crypto1_word(crypto, 0, 0) call
            # right after that exchange, advancing the keystream by the 32
            # bits AT occupied on the wire before any block read reuses it.
            _mifare_classic.crypto1_word(cipher, 0, False)
            self._classic_cipher = cipher
            self._classic_block_count = block_count
            self._classic_sector = _mifare_classic.sector_for_block(block, block_count)
            self._classic_auth_active = True
            return True
        finally:
            if not self._classic_auth_active:
                self._stop_nfc_a()

    def mifare_classic_read_block(self, block: int) -> "bytes | None":
        if not self._classic_auth_active or self._classic_cipher is None or self._classic_block_count is None:
            raise RuntimeError("no sector authenticated -- call mifare_classic_auth() first")
        if _mifare_classic.sector_for_block(block, self._classic_block_count) != self._classic_sector:
            raise RuntimeError("block is outside the currently authenticated sector")
        plain_cmd = bytes([_CMD_MF_READ_BLOCK, block])
        plain = plain_cmd + _mifare_classic.crc_a(plain_cmd)
        enc, parity = _mifare_classic.encrypt_plain_frame(self._classic_cipher, plain)
        resp = self._transceive_raw_with_parity(enc, parity, 18, _MF_CLASSIC_READ_TIMEOUT_S)
        if resp is None:
            return None
        decrypted = _mifare_classic.decrypt_bytes(self._classic_cipher, bytes(resp))
        data, crc = decrypted[:16], decrypted[16:]
        if _mifare_classic.crc_a(data) != crc:
            return None
        return data

    def mifare_classic_close(self) -> None:
        if not self._classic_auth_active:
            return
        try:
            self._halt_selected_tag()
        finally:
            self._classic_auth_active = False
            self._classic_cipher = None
            self._classic_sector = None
            self._classic_block_count = None
            self._stop_nfc_a()

    def _read_type2_block(self, page: int) -> "list[int] | None":
        """Type 2 READ command: returns 16 bytes (4 pages) starting at `page`."""
        return self._transceive_with_crc([_CMD_TYPE2_READ, page], 16, timeout_s=0.012)

    def _dump_type2_pages(self, page_count: int) -> "list[bytes] | None":
        """Reads every page from 0 to page_count-1 via the already-validated
        Type 2 READ (4 pages per call). Returns as many pages as it managed
        to read -- a failed read mid-dump (tag lifted, timing glitch) stops
        the loop and returns what came back so far, never raises and never
        pads with invented data. None only if not even page 0 answered."""
        pages: list[bytes] = []
        page = 0
        while page < page_count:
            block = self._read_type2_block(page)
            if block is None:
                break
            take = min(4, page_count - page)
            pages.extend(bytes(block[i * 4:(i + 1) * 4]) for i in range(take))
            page += 4
        return pages or None

    def _read_type2_version(self) -> "bytes | None":
        """Type 2 GET_VERSION (NXP NTAG21x / MIFARE Ultralight EV1): 8 bytes
        identifying the exact chip and its memory size. None if the tag does not
        answer (older Ultralight/NTAG203 NAK it) or the reply is not a version
        frame (its first byte is always 0x00).

        Not in the vendor driver; validated against a physical tag on device.
        """
        response = self._transceive_with_crc([_CMD_TYPE2_GET_VERSION], 8, timeout_s=0.012)
        if response is None or response[0] != 0x00:
            return None
        return bytes(response)

    def _read_type2_ndef(self) -> "dict | None":
        """Reads and parses the NDEF TLV structure of a Type 2 tag, per the
        NFC Forum Type 2 Tag spec. Ported from vendor readType2Ndef().

        Returns None if the tag has no valid Capability Container (i.e. is
        not NDEF-formatted at all); otherwise a dict with "supported"
        (always True once returned), "readable", "capacity", and "message"
        (raw NDEF message bytes, or None if absent/unreachable).
        """
        block0 = self._read_type2_block(0)
        if block0 is None:
            return None
        cc = block0[12:16]
        capacity = cc[2] * 8
        if cc[0] != _NDEF_CC_MAGIC or (cc[1] >> 4) < 1 or capacity == 0 or capacity > _MAX_NDEF_SIZE:
            return None

        readable = (cc[3] >> 4) == 0
        result: dict = {"supported": True, "readable": readable, "capacity": capacity, "message": None}
        if not readable:
            return result

        memory: list[int] = []

        def ensure_bytes(required: int) -> bool:
            if required > capacity:
                return False
            while len(memory) < required:
                page_index = 4 + len(memory) // 4
                if page_index > 0xFF:
                    return False
                block = self._read_type2_block(page_index)
                if block is None:
                    return False
                append = min(len(block), capacity - len(memory))
                memory.extend(block[:append])
            return True

        if not ensure_bytes(min(16, capacity)):
            return result

        offset = 0
        while offset < capacity:
            if not ensure_bytes(offset + 1):
                return result
            tlv_type = memory[offset]
            offset += 1
            if tlv_type == _NDEF_TLV_NULL:
                continue
            if tlv_type == _NDEF_TLV_TERMINATOR:
                return result
            if not ensure_bytes(offset + 1):
                return result
            length = memory[offset]
            offset += 1
            if length == 0xFF:
                if not ensure_bytes(offset + 2):
                    return result
                length = (memory[offset] << 8) | memory[offset + 1]
                offset += 2
            if length > capacity - offset or not ensure_bytes(offset + length):
                return result
            if tlv_type == _NDEF_TLV_MESSAGE:
                result["message"] = bytes(memory[offset:offset + length])
                return result
            offset += length
        return result

    def _write_type2_block(self, page: int, data: "list[int]") -> None:
        """Sends the Type 2 WRITE command for one 4-byte page.

        The tag's ACK is a 4-bit 0xA frame, not a full byte, per the NFC
        Forum Type 2 Tag spec -- like WUPA/anticollision's replies, it
        carries no CRC of its own, so the read uses crc_receive=False (an
        earlier version of this method left CRC receive-checking on, which
        made every real WRITE fail regardless of message size -- issue #73
        follow-up, 2026-09-26, first fix). Even after that fix, real
        hardware reported no reply at all to the ACK read (not a wrong
        nibble -- no RX_END, "reply=None") -- the exact framing of this
        4-bit response on this chip/driver combination is still unresolved
        without a datasheet or a live register trace, so this method
        no longer decides success on its own. _write_type2_ndef() below
        reads the page back through the already-hardware-proven Type 2
        READ path instead and treats that as the ground truth (issue #73
        follow-up, 2026-09-26, second fix).
        """
        response = self._transceive_with_crc_upto(
            [_CMD_TYPE2_WRITE, page] + list(data), 3, timeout_s=0.02, crc_receive=False,
        )
        if not (response is not None and len(response) > 0 and (response[0] & 0x0F) == 0x0A):
            _log.warning("nfc_write_ndef: WRITE to page %d ACK not captured (reply=%s); verifying by read-back",
                         page, response)

    def _write_type2_ndef(
        self, message: bytes, capacity: int,
        on_progress: "Callable[[int, int], None] | None" = None,
    ) -> "str | None":
        """Builds the NDEF TLV for `message` and writes it page by page
        starting at page 4 (the first data page on every Type 2 tag),
        verifying each one by reading it back. Returns None on success, or
        a specific human-readable reason on failure -- callers must not
        collapse "too big" and "a page didn't verify" into one message;
        they are different problems with different fixes. `on_progress`,
        when given, is called after each page verifies."""
        if len(message) < 0xFF:
            header = bytes([_NDEF_TLV_MESSAGE, len(message)])
        else:
            header = bytes([_NDEF_TLV_MESSAGE, 0xFF]) + len(message).to_bytes(2, "big")
        tlv = header + message + bytes([_NDEF_TLV_TERMINATOR])
        if len(tlv) > capacity:
            return f"message ({len(message)} B, {len(tlv)} B as NDEF TLV) exceeds tag capacity ({capacity} B)"
        padded = tlv + bytes(-len(tlv) % 4)  # pad to a whole number of 4-byte pages
        total_pages = len(padded) // 4
        for i, offset in enumerate(range(0, len(padded), 4), start=1):
            page = 4 + offset // 4
            if page > 0xFF:
                return "message needs more pages than this tag's addressing supports"
            expected = list(padded[offset:offset + 4])
            self._write_type2_block(page, expected)
            readback = self._read_type2_block(page)
            if readback is None or list(readback[:4]) != expected:
                return f"WRITE to page {page} could not be verified by reading it back"
            if on_progress:
                on_progress(i, total_pages)
        return None

    def _send_rats(self) -> "dict | None":
        """ISO14443-4 RATS (Request for Answer To Select), CID=0, our
        FSDI=5 (we can receive up to 64 B per frame). Returns
        {"ats": bytes, "fsc": int} (ats includes its own TL byte; fsc is the
        tag's declared max frame size, used to size chained reads) or None
        if the tag does not answer -- some SAK 0x20-ish tags don't actually
        implement ISO-DEP.

        Not ported from the vendor driver (it never implements ISO-DEP).
        Not validated against a physical ISO-DEP tag in this environment --
        logic follows ISO14443-4 Section 5.6 but, unlike the WUPA/
        anticollision path above, should be treated as unproven on real
        silicon until confirmed on device.
        """
        response = self._transceive_with_crc_upto([_CMD_RATS, _RATS_FSDI_CID], 66, timeout_s=0.03)
        if not response or len(response) < 3:  # TL + >=0 ATS payload + 2 CRC bytes
            return None
        tl = response[0]
        if tl < 1 or tl + 2 > len(response):
            return None
        ats = bytes(response[:tl])
        t0 = ats[1] if tl >= 2 else 0x02
        fsc = _ATS_FSCI_TABLE.get(t0 & 0x0F, 32)
        return {"ats": ats, "fsc": fsc}

    def _halt_selected_tag(self) -> bool:
        halt = [0x50, 0x00]
        self._prepare_transceive()
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
        self._modify_reg(_REG_AUX_DEFINITION, 0, _AUX_NO_CRC_RECEIVE)
        self._clear_interrupts()
        self._direct_command(_CMD_CLEAR_FIFO)
        self._write_fifo(halt)
        self._set_transmit_length(len(halt))
        self._direct_command(_CMD_TRANSMIT_WITH_CRC)
        flags = self._wait_for_interrupt(_IRQ_TX_END, 0.003)
        time.sleep(0.001)
        return bool(flags & _IRQ_TX_END)

    def _select_any_tag(self) -> "dict | None":
        """One full WUPA + cascade-level anticollision/select pass, leaving
        the tag selected (not halted).

        Returns {"uid","atqa","sak"} or None if no tag answered / the
        exchange failed at any step.
        """
        atqa = self._request_wakeup()
        if atqa is None:
            return None

        uid_bytes: list[int] = []
        sak = 0
        for level in (1, 2, 3):
            anticollision = self._anticollision_level(level)
            if anticollision is None:
                return None

            bcc = 0
            for b in anticollision:
                bcc ^= b
            if bcc != 0:
                return None

            cascade_tag = anticollision[0] == 0x88
            uid_chunk = anticollision[1 if cascade_tag else 0:4]
            uid_bytes.extend(uid_chunk)

            level_sak = self._select_level(level, anticollision)
            if level_sak is None:
                return None
            sak = level_sak

            more_levels = bool(sak & 0x04)
            if cascade_tag != more_levels:
                return None
            if not more_levels:
                break

        uid = ":".join(f"{b:02X}" for b in uid_bytes)
        atqa_str = ":".join(f"{b:02X}" for b in atqa)
        return {"uid": uid, "atqa": atqa_str, "sak": sak}

    def _poll_nfc_a(
        self, on_detected: "Callable[[dict], None] | None" = None,
    ) -> "dict | None":
        """_select_any_tag() plus the passive, read-only follow-ups a plain
        scan offers for the tag family found (Type 2 NDEF/GET_VERSION, or an
        opportunistic RATS for an ISO-DEP tag) before halting it.

        Returns a tag dict ({"uid","type","atqa","sak"}, plus whichever of
        "ndef"/"version"/"ats" applied) or None if no tag answered.
        """
        found = self._select_any_tag()
        if found is None:
            return None
        sak = found["sak"]
        if on_detected is not None:
            on_detected({"uid": found["uid"], "type": "NFC-A", "atqa": found["atqa"], "sak": sak})

        # SAK bit 0x00 (exactly) = Type 2 / Ultralight-compatible; NDEF read
        # is only meaningful for that family. Done while still selected,
        # before HALT, matching vendor pollNfcA()'s ordering.
        ndef = self._read_type2_ndef() if sak == 0x00 else None
        # GET_VERSION goes after the NDEF read: a tag that does not support it
        # NAKs and may leave the active state, which would lose a later READ.
        version = self._read_type2_version() if sak == 0x00 else None
        # Full page dump (subproject A: .nfc file format / Saved library):
        # a known chip (from GET_VERSION) gets its whole addressable memory;
        # otherwise fall back to only the pages already reachable through
        # the NDEF area above, explicitly marked incomplete. Never invented.
        pages = None
        pages_complete = False
        if sak == 0x00:
            page_count = _type2_page_count(version)
            if page_count:
                dumped = self._dump_type2_pages(page_count)
                if dumped is not None:
                    pages, pages_complete = dumped, len(dumped) == page_count
            elif ndef is not None and ndef.get("capacity"):
                ndef_page_count = 4 + ndef["capacity"] // 4
                dumped = self._dump_type2_pages(ndef_page_count)
                if dumped is not None:
                    pages, pages_complete = dumped, False
        # ISO-DEP tags (DESFire, EMV, MIFARE Plus SL3, NTAG 4xx, ...) answer
        # RATS instead; opportunistic here so a plain scan already surfaces
        # the ATS, same read-only spirit as the Type 2 branch above.
        ats_info = self._send_rats() if (sak & 0x20) else None

        self._halt_selected_tag()

        tag = {"uid": found["uid"], "type": "NFC-A", "atqa": found["atqa"], "sak": sak}
        if ndef is not None:
            tag["ndef"] = ndef
        if version is not None:
            tag["version"] = version
        if pages is not None:
            tag["pages"] = pages
            tag["pages_complete"] = pages_complete
        if ats_info is not None:
            tag["ats"] = ats_info["ats"]
        return tag

    # -- NfcPort ---------------------------------------------------------- #

    def capabilities(self) -> dict:
        try:
            self._ensure_hw()
            return {"has_nfc": True, "protocols": ["NFC-A"]}
        except Exception as exc:
            _log.warning("NFC hardware unavailable: %s", exc)
            return {"has_nfc": False, "protocols": [], "error": str(exc) or type(exc).__name__}

    def _stop_nfc_a(self) -> None:
        """Vendor stopNfcA(): STOP_ALL + clear TX/RX in OP_CONTROL.

        GPIO26/EXT5V stay powered continuously across scans (shared bus,
        retained by design — see Cc1101NfcPower), and the chip is never
        power-cycled between scan() calls, so the field must be explicitly
        disabled here or it stays radiating indefinitely after a found tag.
        """
        self._direct_command(_CMD_STOP_ALL)
        self._modify_reg(_REG_OP_CONTROL, 0, _OP_TRANSMITTER | _OP_RECEIVER)
        self._discovery_enabled = False

    def _start_nfc_a(self) -> None:
        """Vendor startNfcA(): re-run configureNfcA() (which re-enables the
        field) if discovery was stopped. _ensure_hw() only configures the chip
        once, so every scan after the first would otherwise poll with the
        transmitter off."""
        if self._discovery_enabled:
            return
        self._configure_nfc_a()
        self._discovery_enabled = True

    def scan(self, timeout_s: float = 3.0,
             on_detected: "Callable[[dict], None] | None" = None) -> list[dict]:
        # A stale ISO-DEP or MIFARE Classic session (a caller that skipped
        # apdu_close()/mifare_classic_close()) must not leak into a
        # plain scan; the fresh WUPA below re-arbitrates the field
        # regardless, so dropping the flags is enough.
        self._apdu_active = False
        self._classic_auth_active = False
        self._ensure_hw()

        try:
            self._start_nfc_a()
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                tag = self._poll_nfc_a(on_detected=on_detected)
                if tag is not None:
                    return [tag]
                time.sleep(0.05)
            return []
        finally:
            self._stop_nfc_a()

    # -- ISO-DEP / APDU session -------------------------------------------- #

    def apdu_select(self, timeout_s: float = 5.0) -> "dict | None":
        self._apdu_active = False
        self._classic_auth_active = False
        self._ensure_hw()
        try:
            self._start_nfc_a()
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                found = self._select_any_tag()
                if found is None:
                    time.sleep(0.05)
                    continue
                if not (found["sak"] & 0x20):
                    self._halt_selected_tag()   # not ISO-DEP: release it, keep looking
                    time.sleep(0.05)
                    continue
                ats_info = self._send_rats()
                if ats_info is None:
                    self._halt_selected_tag()
                    time.sleep(0.05)
                    continue
                self._apdu_block_num = 0
                self._apdu_active = True
                return {"uid": found["uid"], "type": "NFC-A", "atqa": found["atqa"],
                        "sak": found["sak"], "ats": ats_info["ats"]}
            return None
        finally:
            if not self._apdu_active:
                self._stop_nfc_a()

    def apdu_transceive(self, apdu: bytes, timeout_s: float = 3.0) -> "bytes | None":
        if not self._apdu_active:
            raise RuntimeError("no ISO-DEP tag selected -- call apdu_select() first")
        if len(apdu) > _MAX_APDU_LEN:
            raise ValueError(f"command exceeds the single-frame limit ({_MAX_APDU_LEN} bytes); "
                              "C-APDU chaining is not implemented")

        pcb = 0x02 | (self._apdu_block_num & 1)
        response = self._transceive_with_crc_upto([pcb] + list(apdu), 256, timeout_s)
        if response is None or len(response) < 3:
            # This one exchange failed (a dropped/garbled frame, or the tag
            # simply had nothing to say to this particular command) -- the
            # ISO-DEP session itself is not necessarily broken (the tag is
            # presumably still selected), so it's left open for the caller
            # to try another command rather than forcing an immediate
            # re-select. A multi-command flow like EMV's read_emv() depends
            # on this: one failed GET DATA call must not poison every other
            # command that follows in the same session (issue #67 follow-up,
            # 2026-09-26 -- a single mid-flow failure was surfacing as
            # "no ISO-DEP tag selected" on the very next command).
            return None
        self._apdu_block_num ^= 1
        resp_pcb, body = response[0], bytes(response[1:-2])
        trace = [f"{resp_pcb:02X}:{body.hex()}"]

        payload = bytearray()
        deadline = time.monotonic() + self._apdu_max_exchange_s
        while time.monotonic() < deadline:
            block_type = resp_pcb & _PCB_TYPE_MASK
            if block_type == _PCB_S_BLOCK:
                # S(WTX) request: ack it with the same INF (power) byte and retry.
                # A card computing a cryptogram can send several of these in a
                # row -- see _APDU_MAX_EXCHANGE_S.
                response = self._transceive_with_crc_upto([0xF2] + list(body), 256, timeout_s)
            elif block_type == _PCB_R_BLOCK:
                # We never NAK, so an R-block here means the tag desynced.
                self._apdu_active = False
                _log.warning("nfc_apdu_transceive: unexpected R-block, trace=%s", trace)
                return None
            else:
                payload.extend(body)
                if not (resp_pcb & _PCB_CHAINING):
                    return bytes(payload)
                # ISO 14443-4: the R(ACK) carries the PCD's *current* block
                # number -- already toggled when this fragment arrived -- not
                # the received I-block's own number. Echoing the latter reads
                # as "retransmit" to a real card, which then resends the same
                # fragment until the exchange times out. The number toggles
                # again once the next block is received.
                response = self._transceive_with_crc_upto(
                    [0xA2 | (self._apdu_block_num & 1)], 256, timeout_s)
                if response is not None and len(response) >= 3:
                    self._apdu_block_num ^= 1

            if response is None or len(response) < 3:
                # Same reasoning as the initial send above: this command's
                # exchange failed (mid-chaining or mid-WTX), but the session
                # is left open for the next command.
                return None
            resp_pcb, body = response[0], bytes(response[1:-2])
            trace.append(f"{resp_pcb:02X}:{body.hex()}")
            del trace[:-_APDU_TRACE_LEN]

        self._apdu_active = False
        raise RuntimeError(
            f"ISO-DEP exchange did not complete within {self._apdu_max_exchange_s:.0f}s; "
            f"last frames (pcb:data): {trace}"
        )

    def apdu_close(self) -> None:
        if not self._apdu_active:
            return
        try:
            self._halt_selected_tag()
        finally:
            self._apdu_active = False
            self._stop_nfc_a()

    # -- NDEF write --------------------------------------------------------- #

    def write_ndef(self, message: bytes, timeout_s: float = 5.0,
                    on_progress: "Callable[[int, int], None] | None" = None,
                    stop: "Callable[[], bool] | None" = None) -> "dict | None":
        self._apdu_active = False
        self._classic_auth_active = False
        self._ensure_hw()
        # Remembers the last non-Type-2 tag seen, so a timeout with nothing
        # writable in range still reports *why* instead of a bare "no tag":
        # a wallet/phone can easily present a bank card or transit tag ahead
        # of the target one on a given tap (issue #73 follow-up, 2026-09-26 --
        # this used to give up on the very first tag found, of any family).
        last_mismatch: "dict | None" = None
        try:
            self._start_nfc_a()
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                if stop is not None and stop():
                    # A caller BACKing out of the wait (tools/nfc/nfc.py's
                    # Write screen, issue found 2026-12-02: BACK was
                    # previously ignored outright for up to the full 15s
                    # timeout_s) -- same outcome as a plain timeout with no
                    # mismatch seen, since there is nothing more useful to
                    # report for a wait the caller itself gave up on.
                    return None
                found = self._select_any_tag()
                if found is None:
                    time.sleep(0.05)
                    continue
                if found["sak"] != 0x00:
                    last_mismatch = found
                    self._halt_selected_tag()   # not Type 2: release it, keep looking
                    time.sleep(0.05)
                    continue
                return self._write_ndef_to_selected(found, bytes(message), on_progress)
            if last_mismatch is not None:
                return {"uid": last_mismatch["uid"], "written": False,
                        "reason": f"not a Type 2/Ultralight-compatible tag (SAK 0x{last_mismatch['sak']:02X})"}
            return None
        finally:
            self._stop_nfc_a()

    def _write_ndef_to_selected(self, found: dict, message: bytes,
                                 on_progress: "Callable[[int, int], None] | None" = None) -> dict:
        """Runs the write flow against an already-selected tag and always
        halts it before returning."""
        try:
            sak = found["sak"]
            if sak != 0x00:
                return {"uid": found["uid"], "written": False,
                        "reason": f"not a Type 2/Ultralight-compatible tag (SAK 0x{sak:02X})"}
            block0 = self._read_type2_block(0)
            if block0 is None:
                return {"uid": found["uid"], "written": False, "reason": "could not read the Capability Container"}
            cc = block0[12:16]
            if cc[0] != _NDEF_CC_MAGIC or (cc[1] >> 4) < 1:
                return {"uid": found["uid"], "written": False, "reason": "tag is not NDEF-formatted"}
            capacity = cc[2] * 8
            if capacity == 0 or capacity > _MAX_NDEF_SIZE:
                return {"uid": found["uid"], "written": False, "reason": "unsupported capacity"}
            if (cc[3] >> 4) != 0:
                return {"uid": found["uid"], "written": False, "reason": "tag is read-only"}
            failure = self._write_type2_ndef(message, capacity, on_progress)
            if failure is not None:
                return {"uid": found["uid"], "written": False, "reason": failure}
            return {"uid": found["uid"], "written": True, "reason": None}
        finally:
            self._halt_selected_tag()

    # -- Card emulation (Listener, issue #225) ----------------------------- #
    #
    # UNVALIDATED ON REAL HARDWARE -- see this module's docstring and
    # docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md. The
    # register-level design below follows DS12484 Rev 8 Section 4.2.14
    # directly (not a guess, unlike the first cut of this code, which
    # hand-crafted REQA/anticollision/SELECT over the FIFO and never saw a
    # single reader frame on a real device -- the chip does all of that in
    # hardware once PT_Memory is loaded and "Go to sense" is issued). What
    # remains genuinely unvalidated: whether this register sequence actually
    # arms the automatic responder on real silicon, SENS_RES's exact byte
    # order inside PT_Memory (the datasheet's own table formatting was
    # ambiguous on this one point -- see _build_pt_memory()), and whether a
    # real reader's timing budget tolerates this driver's latency.

    def _build_pt_memory(self, uid_bytes: bytes, atqa_bytes: bytes, sak: int) -> list[int]:
        """PT_Memory A-config payload (DS12484 Rev 8 Table 7): NFCID1 at
        locations 0-9 (4 or 7 bytes, the rest unused), SENS_RES (ATQA) at
        10-11, SEL_RES Level 1 at 12, SEL_RES Level 2 at 13.

        For a 7-byte UID, level 1's SEL_RES must be the cascade-continue
        value (0x04, "more cascade levels follow" -- the same value a real
        anticollision loop treats as such) and the real SAK goes at level 2;
        for a 4-byte UID there is only one level and the real SAK goes
        there, level 2 is unused (RFU).

        SENS_RES byte order in PT_Memory (locations 10/11) could not be
        confirmed from the datasheet's extracted table formatting ("SENS_
        RES2:1") -- stored here in the same order `atqa_bytes` already uses
        everywhere else in this file (the order a real tag's own ATQA reads
        back as over the air). If a real reader reports a reversed ATQA,
        swap this order.
        """
        payload = [0] * 14
        payload[0:len(uid_bytes)] = list(uid_bytes)
        payload[10:12] = list(atqa_bytes)
        if len(uid_bytes) == 7:
            payload[12] = 0x04
            payload[13] = sak
        else:
            payload[12] = sak
        return payload

    def _enter_listen_mode(self, uid_bytes: bytes, atqa_bytes: bytes, sak: int) -> None:
        if len(uid_bytes) not in (4, 7):
            raise ValueError(f"unsupported UID length for emulation: {len(uid_bytes)} bytes")
        self._direct_command(_CMD_STOP_ALL)
        # rx_en on, tx_en explicitly OFF -- a leftover tx_en=1 from an
        # earlier initiator operation (Write, an interrupted APDU session,
        # ...) means we are still radiating our own field like an initiator
        # while also trying to act as a passive target, confusing both our
        # own field detector and the reader's. scan() always clears tx_en on
        # its way out (_stop_nfc_a()), so this only ever bit Saved -> Emulate
        # (no scan() precedes it) -- confirmed on real hardware 2026-12-01:
        # the one session stuck at pta_state=POWER_OFF for its whole run had
        # OP_CONTROL=0xC9 (tx_en=1); every session that reached ACTIVE had
        # OP_CONTROL=0xC1 (tx_en=0).
        self._modify_reg(_REG_OP_CONTROL, _OP_RECEIVER, _OP_TRANSMITTER)
        # no_tx_par/no_rx_par (ISO14443A_SETTINGS bits 7:6, set by the
        # MIFARE Classic Crypto1 custom-parity path, ADR-0027) are
        # documented (DS12484 Rev 8 Table 27, footnote 1) as "Supported in
        # reader modes only, not supported in card emulation modes" -- the
        # same class of leftover-initiator-state bug as tx_en/no_crc_rx
        # above: a Read -> Mimic flow that ran a Classic dictionary attack
        # earlier in the same process would otherwise enter listen mode
        # with these bits still set, which the datasheet says is simply
        # invalid here. Reset to the chip's own default (0x00) every time,
        # regardless of what ran before.
        self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
        # nfc_id<1:0> (Auxiliary definition register bits 5:4) tells the
        # automatic anticollision logic how many NFCID1 bytes to use.
        # no_crc_rx (bit 7) is also reset here for the same leftover-state
        # reason as tx_en above -- observed flickering between emulate()
        # sessions (0x00 vs 0x80) depending on what ran immediately before.
        nfc_id_bits = _AUX_NFCID1_7BYTE if len(uid_bytes) == 7 else 0
        self._modify_reg(_REG_AUX_DEFINITION, nfc_id_bits, 0x30 | _AUX_NO_CRC_RECEIVE)
        # Mode definition: targ=1 (bit7, target role) | om<3:0>=0001 (bits
        # 6:3, "ISO14443A passive target mode" -- Table 24).
        self._write_reg(_REG_MODE_DEFINITION, _MODE_TARG | _MODE_OM_ISO14443A_TARGET)
        # fdel<3:0> (NFCIP-1 Passive Target Definition register bits 7:4,
        # Table 32) is PCD-to-PICC FDT compensation, explicitly "Valid for
        # NFC-A CE mode" -- the datasheet recommends fdel=2 as a starting
        # point ("best value also dependent on filter and antenna").
        # _initialize_chip()'s bring-up write (clear=0xF0, set=0x50) leaves
        # this at fdel=5, for reasons predating card emulation and unrelated
        # to it; override to the datasheet's suggestion here. UNVALIDATED:
        # first real-hardware symptom this targets (2026-12-01) was the
        # first byte of the automatic NFCID1/SAK response reading back
        # corrupted on a real reader after selection otherwise succeeded --
        # consistent with, but not proven to be caused by, FDT timing. May
        # need sweeping (0-15) for this specific antenna if 2 doesn't fix it.
        self._modify_reg(_REG_NFCIP_PASSIVE_TARGET, 0x20, 0xF0)
        self._listen_tweaks = _parse_listen_tweaks(os.environ.get("FLINT_NFC_LISTEN_TWEAKS", ""))
        self._listen_restore = []
        self._apply_listen_tweaks()
        # REVERTED (2026-12-01, round 26): ptm_res<3:0> (Passive Target
        # Modulation register bits 7:4, Table 80/81) was overridden here to
        # the strongest setting (0) as round 25's hypothesis that the 4-bit
        # short-frame ACK/NAK's silence (confirmed round 24, both bit
        # patterns) was a modulation-*depth* problem. Real-hardware testing
        # (`hf 14a raw -sc 30 F0` + trace list) found no change at all --
        # flint's log still confirmed the NAK was sent, Proxmark's trace
        # still showed total silence after the command, identical to the
        # default ptm_res=5. This rules out depth as the limiting factor
        # (burst *duration* remains the leading candidate -- a 4-bit frame
        # may simply be too brief for this reader/antenna's receiver chain
        # to register regardless of strength) and the override was removed
        # since it provided no benefit while applying a more aggressive
        # drive strength to every listen-mode reply, not just the 4-bit
        # ones, with no on-device confirmation that doing so is safe for the
        # already-working full-byte replies (GET_VERSION, READ). See
        # docs/superpowers/specs/2026-12-01-nfc-card-emulation-design.md.
        payload = self._build_pt_memory(uid_bytes, atqa_bytes, sak)
        self._pt_memory_load(payload)
        # TEMPORARY diagnostic (see emulate()): confirms the write actually
        # landed, independent of whether the automatic responder then works.
        readback = self._pt_memory_read(len(payload))
        if readback != payload:
            _log.warning("nfc_emulate: PT_Memory readback MISMATCH wrote=%s read=%s", payload, readback)
        else:
            _log.warning("nfc_emulate: PT_Memory readback confirmed: %s", readback)
        mode_readback = self._read_reg(_REG_MODE_DEFINITION)
        aux_readback = self._read_reg(_REG_AUX_DEFINITION)
        op_readback = self._read_reg(_REG_OP_CONTROL)
        _log.warning("nfc_emulate: MODE_DEFINITION=0x%02X AUX_DEFINITION=0x%02X OP_CONTROL=0x%02X",
                     mode_readback, aux_readback, op_readback)
        self._log_listen_profile()
        self._arm_sense()
        self._discovery_enabled = False

    def _listen_set(self, reg: int, value: int, *, mask: int = 0xFF, space_b: bool = False) -> None:
        """Writes `value` into the `mask` bits of `reg` and remembers what
        was there so _restore_listen_tweaks() can put exactly that back."""
        current = self._read_reg_b(reg) if space_b else self._read_reg(reg)
        self._listen_restore.append((space_b, reg, mask, current & mask))
        updated = (current & ~mask) | (value & mask)
        if updated != current:
            self._write_reg_b(reg, updated) if space_b else self._write_reg(reg, updated)

    def _apply_listen_tweaks(self) -> None:
        tweaks = self._listen_tweaks
        if "aat" in tweaks:
            first, second = _parse_listen_aat(os.environ.get("FLINT_NFC_LISTEN_AAT"))
            self._listen_set(_REG_ANTENNA_TUNING1, first)
            self._listen_set(_REG_ANTENNA_TUNING2, second)
        if "shoot" in tweaks:
            for reg in (_REG_B_OVERSHOOT1, _REG_B_OVERSHOOT2, _REG_B_UNDERSHOOT1, _REG_B_UNDERSHOOT2):
                self._listen_set(reg, 0x00, space_b=True)
        if "mrt" in tweaks:
            self._listen_set(_REG_TIMER_EMV_CONTROL, _TIMER_MRT_STEP, mask=_TIMER_GPT_TRIGGER_MASK | _TIMER_MRT_STEP)
            self._listen_set(_REG_MASK_RECEIVER_TIMER, _MRT_100US_AT_512FC)
        if "fd" in tweaks:
            self._listen_set(_REG_OP_CONTROL, _OP_FIELD_DETECTOR, mask=_OP_FIELD_DETECTOR)
        if "ap2p" in tweaks:
            self._listen_set(
                _REG_NFCIP_PASSIVE_TARGET, _PT_DEF_D_AC_AP2P | _PT_DEF_D_212_424_1R,
                mask=_PT_DEF_D_AC_AP2P | _PT_DEF_D_212_424_1R | _PT_DEF_D_106_AC_A)

    def _restore_listen_tweaks(self) -> None:
        while self._listen_restore:
            space_b, reg, mask, saved = self._listen_restore.pop()
            current = self._read_reg_b(reg) if space_b else self._read_reg(reg)
            updated = (current & ~mask) | saved
            if updated != current:
                self._write_reg_b(reg, updated) if space_b else self._write_reg(reg, updated)
        self._listen_tweaks = frozenset()

    def _log_listen_profile(self) -> None:
        """One self-describing line per listen session, so any hit rate
        measured on a device can be matched to the exact analog setup that
        produced it (round 31)."""
        shoot = [self._read_reg_b(r) for r in (_REG_B_OVERSHOOT1, _REG_B_OVERSHOOT2, _REG_B_UNDERSHOOT1, _REG_B_UNDERSHOOT2)]
        _log.warning(
            "nfc_emulate: listen profile tweaks=%s AAT=%02X/%02X MRT=%02X TIMER=%02X PTDEF=%02X OP=%02X "
            "shoot=%02X/%02X/%02X/%02X",
            ",".join(sorted(self._listen_tweaks)) or "none",
            self._read_reg(_REG_ANTENNA_TUNING1), self._read_reg(_REG_ANTENNA_TUNING2),
            self._read_reg(_REG_MASK_RECEIVER_TIMER), self._read_reg(_REG_TIMER_EMV_CONTROL),
            self._read_reg(_REG_NFCIP_PASSIVE_TARGET), self._read_reg(_REG_OP_CONTROL), *shoot)

    def _exit_listen_mode(self) -> None:
        self._direct_command(_CMD_STOP_ALL)
        self._restore_listen_tweaks()
        self._write_reg(_REG_MODE_DEFINITION, 0x08)
        self._modify_reg(_REG_AUX_DEFINITION, 0, 0x30)
        self._modify_reg(_REG_OP_CONTROL, 0, _OP_TRANSMITTER | _OP_RECEIVER)
        # Restores _initialize_chip()'s original fdel=5 (set=0x50, clear=0xF0
        # -- same bring-up write, not just a bare default), since this field
        # is only meaningful in NFC-A CE mode and _enter_listen_mode()
        # overrides it for that purpose.
        self._modify_reg(_REG_NFCIP_PASSIVE_TARGET, 0x50, 0xF0)
        self._discovery_enabled = False

    def _arm_sense(self) -> None:
        """Clears interrupts, then issues "Go to sense" to (re-)arm the
        passive-target automatics. The clear MUST happen immediately before
        the command, not inside _listen_wait_selected() below -- selection
        can happen asynchronously right after arming (the reader's field
        may already be present), and clearing right before waiting instead
        of right before arming would discard that interrupt as if it were
        stale."""
        self._clear_interrupts()
        # Drop anything left in the FIFO by the previous session. Safe here:
        # no reader is selected yet, so no frame can be arriving.
        self._direct_command(_CMD_CLEAR_FIFO)
        if "unmask" in self._listen_tweaks:
            # M5 sends this after CLEAR_FIFO every time it (re-)arms sense
            # (goto_idle / start_emulation); DS12484: in passive target mode it
            # re-enables the RX decoders and resets the internal FDT timer.
            self._direct_command(_CMD_UNMASK_RECEIVE_DATA)
        self._direct_command(_CMD_GOTO_SENSE)

    def _listen_wait_selected(self, timeout_s: float) -> bool:
        """Waits for the chip's automatic anticollision/SELECT to complete
        in hardware. True once Active or Active* state is reached
        (I_wu_a / I_wu_a*, DS12484 Rev 8 Table 65) -- the host never sees
        or answers REQA/WUPA/anticollision/SELECT itself."""
        flags = self._wait_for_interrupt(_IRQ_WU_A | _IRQ_WU_A_STAR, timeout_s)
        return bool(flags & (_IRQ_WU_A | _IRQ_WU_A_STAR))

    def _listen_wait_rx(self, timeout_s: float) -> "list[int] | None":
        """Waits for one inbound application-layer frame from a reader that
        has already been automatically selected (Type 2 READ/WRITE, HLTA --
        "handling of RATS and HLTA is up to the host", DS12484 Rev 8
        Section 4.2.14). CLEAR_FIFO is the sole trigger point distinguishing
        an RX wait from a reply send below (the fake chip test harness
        relies on this split).

        Never clears anything on entry. A reader transmits its command right
        after the chip's automatic SELECT, so by the time this thread gets to
        run -- the UI thread can hold the GIL for tens of milliseconds -- the
        frame may be complete (RX_END pending), or still arriving. Both of the
        earlier "clear on entry" versions lost data on real hardware
        (2026-12-01/02, `hf 14a raw -sc 30 F0` / `30 00` against a Proxmark3):
          * an unconditional clear discarded a frame that had already landed
            (round 12);
          * a clear guarded by "RX_END not seen yet" still wiped a frame that
            was mid-reception: CLEAR_FIFO erased the first bytes and only the
            CRC tail arrived -- 17 of 30 selections gave exactly `[141, 95]`
            (tail of `30 F0 8D 5F`), and the same re-read of the clear-on-read
            interrupt registers could swallow RX_END itself.
        The FIFO is kept clean at the two points where that is safe instead:
        in _arm_sense() (before any reader can be selected) and in
        _listen_send() right before the reply is loaded (the reader is
        waiting for us, so nothing is arriving) -- the same placement M5Stack,
        RFAL and Flipper use.
        """
        flags = self._wait_for_interrupt(_IRQ_RX_END | _IRQ_RX_ERRORS, timeout_s)
        if not (flags & _IRQ_RX_END):
            # TEMPORARY diagnostic instrumentation (2026-12-02), same pattern
            # as _listen_send()'s TX_END logging: a real-hardware session was
            # observed selected (I_wu_a fired) then ending with no command
            # ever logged at all -- this distinguishes "reader genuinely
            # never transmitted" from "reader transmitted but the frame was
            # corrupted" (RX error) for the next on-device repro.
            if flags & _IRQ_RX_ERRORS:
                _log.warning(
                    "nfc_emulate: RX error while waiting for a command (flags=0x%X) -- "
                    "reader transmitted but the frame was corrupted", flags)
            else:
                _log.warning(
                    "nfc_emulate: no command arrived within %.2fs of selection (timed out)",
                    timeout_s)
            return None
        self._listen_rx_end_t = time.perf_counter()
        available = 0
        for _ in range(3):
            available = self._fifo_size()
            if available > 0:
                break
            time.sleep(0.001)
        data = self._read_fifo_bytes(32, available)
        return data if data else None

    def _listen_send(self, frame: bytes, *, with_crc: bool) -> None:
        """Sends our own reply as a listener. Empties the FIFO first, like
        every initiator-side send in this file (the old "skip CLEAR_FIFO"
        rule only existed to serve a test-harness trigger, and it left stale
        bytes sitting in the FIFO).

        Always sends a full byte, even for the single-byte Type 2 ACK
        (0x0A) / NAK (0x00) that per ISO14443-3 is really a 4-bit short
        frame. Two attempts at the true 4-bit frame were tried and reverted
        (2026-12-01, rounds 13-18, see docs/superpowers/specs/2026-12-01-
        nfc-card-emulation-design.md): the first (`_set_transmit_length(0,
        4)`, matching the trailing-bits encoding already proven for
        INITIATOR-mode partial-byte sends elsewhere in this file) made the
        chip transmit continuously for ~65535 ticks instead of 4 bits. The
        second reordered the register writes to match Flipper Zero's own
        Momentum firmware driver for this exact chip (write transmit-length
        before loading FIFO, confirmed identical register values to
        Flipper's) -- this stopped the runaway, but a clean isolated
        real-hardware test (`hf 14a raw -sc`, with TX_END confirmed firing
        on our side via added diagnostic logging) showed literally nothing
        reaching the reader at all: the chip believed it transmitted, but no
        RF activity appeared in the reader's own trace. That rules out a
        software/timing explanation (if it were an FDT/guard-time issue, the
        chip would more likely refuse or delay the TRANSMIT, not silently
        report success while emitting nothing) and points to something at
        the RF/analog layer (modulation depth, PT_RES, or a 4-bit frame
        simply being too brief for a reader's receiver to lock onto) that
        register-level reasoning alone can't resolve further. Empirically,
        the full-byte reply -- while not ISO14443-3-correct framing --
        is accepted by at least one real reader (Proxmark) roughly half the
        time with no adverse side effects, strictly better than either 4-bit
        attempt (one actively harmful, one totally silent). Not revisited
        without new RF-level evidence (e.g. a logic analyzer / spectrum
        capture on the antenna itself) that neither Proxmark's trace nor
        this driver's own register state can provide."""
        # Software-only: forget a TX_END left over from an earlier reply. The old
        # _clear_interrupts() here cost up to a dozen SPI transactions (each one a
        # GIL hand-off) on the RX_END -> TRANSMIT path, where the reader allows
        # only a few milliseconds.
        self._stored_interrupts &= ~_IRQ_TX_END
        # Safe point to empty the FIFO: the reader is waiting for this very
        # reply, so no frame can be arriving (see _listen_wait_rx()).
        self._direct_command(_CMD_CLEAR_FIFO)
        self._write_fifo(list(frame))
        self._set_transmit_length(len(frame))
        self._direct_command(_CMD_TRANSMIT_WITH_CRC if with_crc else _CMD_TRANSMIT_WITHOUT_CRC)
        t_transmit = time.perf_counter()
        sent = bool(self._wait_for_interrupt(_IRQ_TX_END, 0.01) & _IRQ_TX_END)
        t_tx_end = time.perf_counter()
        # Round 31: never measured before. The reader's window for a Type 2
        # reply is bounded (NFC Forum T2T ~5 ms) and this path is ~10 SPI
        # transactions plus Python between RX_END and TRANSMIT.
        rx_to_tx_ms = (t_transmit - self._listen_rx_end_t) * 1000 if self._listen_rx_end_t else float("nan")
        _log.warning("nfc_emulate: reply timing len=%d with_crc=%s rx_end->TRANSMIT=%.2fms TRANSMIT->TX_END=%.2fms",
                     len(frame), with_crc, rx_to_tx_ms, (t_tx_end - t_transmit) * 1000)
        if not sent:
            _log.warning("nfc_emulate: TX_END never fired for a %d-byte reply (with_crc=%s)",
                         len(frame), with_crc)

    def _listen_wait_rx_raw(self, response_data_bytes: int, timeout_s: float) -> "list[int] | None":
        """Raw/custom-parity counterpart of _listen_wait_rx(), for MIFARE
        Classic's AUTH response ({NR,AR}) and every command after a Classic
        session is authenticated -- that parity is keystream-encrypted
        data, not the chip's automatic odd parity (same no_tx_par/
        no_rx_par bits _transceive_raw_with_parity() already proved on
        real hardware for reader mode, issue #224). Never clears the FIFO
        on entry, for the same reason _listen_wait_rx() doesn't (see that
        method's docstring on the two real-hardware data-loss rounds that
        taught this). Does NOT set ISO14443A_SETTINGS itself -- the caller
        (_listen_serve_classic_auth) enters raw mode once, before NT is
        even sent, and stays there for the rest of the session; see that
        method's docstring for the real-hardware race a per-call register
        switch here used to lose."""
        t_wait_start = time.perf_counter()
        flags = self._wait_for_interrupt(_IRQ_RX_END | _IRQ_RX_ERRORS, timeout_s)
        tx_to_rx_ms = (
            (t_wait_start - self._listen_raw_tx_end_t) * 1000
            if self._listen_raw_tx_end_t else float("nan")
        )
        _log.warning(
            "nfc_emulate: raw RX flags=0x%06x (RX_END=%s RX_ERRORS=%s) "
            "since_last_raw_tx_end=%.2fms",
            flags, bool(flags & _IRQ_RX_END), bool(flags & _IRQ_RX_ERRORS), tx_to_rx_ms,
        )
        if not (flags & _IRQ_RX_END):
            return None
        self._listen_rx_end_t = time.perf_counter()
        needed_fifo_bytes = (response_data_bytes * 9 + 7) // 8
        for _ in range(3):
            if self._fifo_size() >= needed_fifo_bytes:
                break
            time.sleep(0.001)
        actual_fifo = self._fifo_size()
        raw = self._read_fifo_bytes(needed_fifo_bytes)
        _log.warning(
            "nfc_emulate: raw RX diag response_data_bytes=%d needed_fifo_bytes=%d "
            "actual_fifo_size=%d raw=%s",
            response_data_bytes, needed_fifo_bytes, actual_fifo, raw,
        )
        if len(raw) < needed_fifo_bytes:
            return None
        out = _mifare_classic.unpack_data_bytes(raw, response_data_bytes)
        return out if len(out) == response_data_bytes else None

    def _listen_send_raw(self, data: bytes, parity: "list[bool]") -> None:
        """Raw/custom-parity counterpart of _listen_send(), for MIFARE
        Classic's NT, AT and every encrypted reply after auth. Mirrors
        _transceive_raw_with_parity()'s TX half (same register bits,
        proven on real hardware for reader mode) instead of
        _listen_send()'s standard-parity TRANSMIT_WITH(OUT)_CRC path.
        Does NOT set ISO14443A_SETTINGS itself -- see
        _listen_wait_rx_raw()'s docstring."""
        fifo, full_bytes, trailing_bits = _mifare_classic.pack_bits_with_parity(data, parity)
        self._stored_interrupts &= ~_IRQ_TX_END
        self._direct_command(_CMD_CLEAR_FIFO)
        self._write_fifo(fifo)
        self._set_transmit_length(full_bytes, trailing_bits)
        self._direct_command(_CMD_TRANSMIT_WITHOUT_CRC)
        sent = bool(self._wait_for_interrupt(_IRQ_TX_END, 0.01) & _IRQ_TX_END)
        self._listen_raw_tx_end_t = time.perf_counter()
        if not sent:
            _log.warning("nfc_emulate: TX_END never fired for a %d-byte raw reply", len(data))

    def _listen_serve_classic_commands(
        self, block_count: int, blocks: "dict[int, bytes]", cuid: int,
        stop: "Callable[[], bool]", fire: "Callable[[dict], None]",
    ) -> None:
        """Serves MIFARE Classic AUTH + READ (issue #225) against `blocks`
        -- the sector data a dictionary attack already recovered and saved
        into the .nfc file (tools/nfc/_classic.run_dictionary_attack(),
        tools/nfc/_nfcfile.build_mifare_classic()). A sector trailer's key
        A/B fields are the real, authentic key bytes a dictionary attack
        proved against the real card (or, for key B, whatever the card's
        own access bits let that same read expose) -- replaying them is
        the same "replay the tag's own responses" philosophy as Type 2
        emulation, just extended with the Crypto1 handshake Classic
        actually needs (the original design spec's assumption that
        emulation "never needs Crypto1" turned out wrong once mutual auth
        itself is part of what a real reader checks).

        WRITE is not served (every reply is the dictionary attack's own
        recorded block, so a write has nothing meaningful to persist to);
        an unknown key (sector never cracked) or an unknown block (never
        read) is answered with silence, same as Type 2's out-of-range
        NAK-via-silence philosophy where the reply would otherwise have to
        be invented.

        HARDWARE STATUS: unvalidated (issue #225 follow-up) -- Classic
        emulation has only ever been confirmed up to automatic SELECT
        (anticollision), never through an AUTH/READ exchange."""
        while not stop():
            frame = self._listen_wait_rx(_LISTEN_COMMAND_TIMEOUT_S)
            if frame is None:
                return
            if len(frame) >= 2 and frame[0] == _HLTA and frame[1] == 0x00:
                # HLTA is valid at any point after SELECT, with or without
                # a Classic AUTH session (DS12484 Rev 8 Section 4.2.14:
                # "Handling of RATS and HLTA is up to the host", the same
                # fact _listen_serve_commands() relies on for Type 2).
                _log.warning("nfc_emulate: Classic HLTA received (no AUTH session)")
                self._direct_command(_CMD_GOTO_SLEEP)
                fire({"kind": "halted"})
                return
            if len(frame) >= 2 and frame[0] in (_CMD_MF_AUTH_KEY_A, _CMD_MF_AUTH_KEY_B):
                try:
                    self._listen_serve_classic_auth(frame, block_count, blocks, cuid, fire)
                finally:
                    # Every raw-parity helper above (NT's standard-parity
                    # reply aside) switches ISO14443A_SETTINGS to
                    # no_tx_par|no_rx_par; a Type 2 reader selected next in
                    # this same emulate() call (_listen_wait_rx/_listen_send,
                    # standard parity) needs it back at 0x00 -- the same
                    # explicit reset every other raw-parity caller in this
                    # file already does (e.g. _transceive_with_crc_upto()).
                    self._write_reg(_REG_ISO14443A_SETTINGS, 0x00)
                return
            if len(frame) == 1 and frame[0] in (_SHORT_FRAME_REQA, _SHORT_FRAME_WUPA):
                _log.warning(
                    "nfc_emulate: reader re-issued %s before Classic AUTH, ending so sense re-arms now",
                    "WUPA" if frame[0] == _SHORT_FRAME_WUPA else "REQA")
                return
            _log.warning("nfc_emulate: ignored pre-auth command %s (Classic, no session yet)", frame)

    def _listen_serve_classic_auth(
        self, auth_frame: "list[int]", block_count: int, blocks: "dict[int, bytes]",
        cuid: int, fire: "Callable[[dict], None]",
    ) -> None:
        """One AUTH attempt (0x60/0x61 + block) through to either an
        authenticated READ-serving session or giving up on this selection
        entirely -- the caller (_listen_serve_classic_commands) always
        ends the session after this call either way, same as
        _listen_serve_commands() ending on HLTA/timeout/REQA. A real card
        does not distinguish "wrong key" from "no reply" at this protocol
        layer -- going silent is the correct behavior for both an unknown
        key (sector never cracked) and an AR that fails to verify.

        Real hardware (2026-12-03, a real Flipper Zero's MF Classic System
        Dictionary attack against this emulation): almost every key in its
        dictionary -- including the real one -- logged "RX error ... frame
        was corrupted" right after NT, with the rare attempt that did get
        through failing AR instead. First hypothesis -- NT racing a late
        ISO14443A_SETTINGS switch against the real reader's FDT (frame
        delay time, ~86us for MIFARE Classic) -- led to sending NT itself
        through the raw/manual-parity path (_listen_send_raw()); that made
        it *worse* on the next real-hardware round (a Flipper that used to
        at least recognize the card as MIFARE Classic went back to
        "unknown"), meaning NT's own transmission needs the chip's
        automatic per-byte parity, not a hand-packed one -- it is the one
        frame in this whole exchange that is not Crypto1-encrypted.

        The actual fix: ISO14443A_SETTINGS's no_tx_par (bit 7) and
        no_rx_par (bit 6) are independent (DS12484 Rev 8, Table 27). Only
        no_rx_par needs to be armed before NT goes out -- it affects
        receiving, not our own transmission, so it cannot corrupt NT's
        standard-parity framing, and arming it early (well before the
        reader could possibly have begun its {NR,AR} reply) is exactly
        what removes the race for that reply's reception. no_tx_par is
        then safe to add right after NT's TX_END, before AT -- that write
        only affects frames *we* send next, not a race against the reader."""
        key_type = "A" if auth_frame[0] == _CMD_MF_AUTH_KEY_A else "B"
        block = auth_frame[1] if len(auth_frame) >= 2 else 0
        sector = _mifare_classic.sector_for_block(block, block_count)
        trailer = _mifare_classic.sector_trailer_block(sector, block_count)
        trailer_data = blocks.get(trailer)
        if trailer_data is None or len(trailer_data) != 16:
            _log.warning("nfc_emulate: AUTH for sector %d with no cracked key, ignoring", sector)
            return
        key = trailer_data[0:6] if key_type == "A" else trailer_data[10:16]

        self._write_reg(_REG_ISO14443A_SETTINGS, _ISO14443A_NO_RX_PAR)
        nt = os.urandom(4)
        self._listen_send(nt, with_crc=False)
        self._write_reg(_REG_ISO14443A_SETTINGS, _ISO14443A_NO_TX_PAR | _ISO14443A_NO_RX_PAR)

        cipher8 = self._listen_wait_rx_raw(8, _MF_CLASSIC_AUTH_TIMEOUT_S)
        if cipher8 is None or len(cipher8) != 8:
            _log.warning("nfc_emulate: no {NR,AR} from reader after NT (sector %d)", sector)
            return
        ar_ok, _nr, cipher = _mifare_classic.decrypt_reader_response(
            key, cuid, nt, bytes(cipher8))
        _log.warning(
            "nfc_emulate: AUTH diag sector=%d key=%s cuid=%08x nt=%s cipher8=%s ar_ok=%s",
            sector, key.hex(), cuid, nt.hex(), bytes(cipher8).hex(), ar_ok,
        )
        if not ar_ok:
            _log.warning("nfc_emulate: AR mismatch for sector %d (wrong key on the reader's side)", sector)
            return

        at_bytes, at_parity = _mifare_classic.tag_auth_response(cipher, nt)
        self._listen_send_raw(at_bytes, at_parity)
        _log.warning("nfc_emulate: Classic AUTH %s ok for sector %d, serving reads", key_type, sector)
        self._listen_serve_classic_reads(cipher, block_count, blocks, fire)

    def _listen_serve_classic_reads(
        self, cipher: "_mifare_classic.Crypto1", block_count: int, blocks: "dict[int, bytes]",
        fire: "Callable[[dict], None]",
    ) -> None:
        """The authenticated-session loop: every command from here on is
        Crypto1-encrypted, custom parity included. Ends on HALT, a
        REQA/WUPA (the reader starting a fresh session, same early-return
        reasoning as _listen_serve_commands()'s own REQA/WUPA branch), an
        unrecognised/undecryptable frame, or this command timeout."""
        while True:
            cipher_frame = self._listen_wait_rx_raw(4, _LISTEN_COMMAND_TIMEOUT_S)
            if cipher_frame is None:
                return
            plain = _mifare_classic.decrypt_bytes(cipher, bytes(cipher_frame))
            if len(plain) < 2:
                return
            if plain[0] == _HLTA and plain[1] == 0x00:
                _log.warning("nfc_emulate: Classic HLTA received")
                self._direct_command(_CMD_GOTO_SLEEP)
                fire({"kind": "halted"})
                return
            if plain[0] != _CMD_MF_READ_BLOCK:
                _log.warning("nfc_emulate: ignored encrypted Classic command %s", list(plain))
                return
            block = plain[1]
            data = blocks.get(block)
            if data is None or len(data) != 16:
                _log.warning("nfc_emulate: Classic READ for unrecorded block=%d, ending session", block)
                return
            reply_plain = data + _mifare_classic.crc_a(data)
            reply_cipher, reply_parity = _mifare_classic.encrypt_plain_frame(cipher, reply_plain)
            self._listen_send_raw(reply_cipher, reply_parity)
            _log.warning("nfc_emulate: served Classic READ block=%d", block)
            fire({"kind": "read", "page": block})

    def _listen_serve_commands(
        self, pages: "list[bytes]", version: "bytes | None", stop: "Callable[[], bool]",
        fire: "Callable[[dict], None]",
    ) -> None:
        """Serves Type 2 READ/WRITE/GET_VERSION (and HLTA) against `pages`
        -- an in-memory copy owned by the caller, mutated here, never
        written back anywhere -- until the reader HALTs, goes silent, or
        `stop()` fires. Returns to the caller's idle loop either way.

        GET_VERSION support was added after real-hardware testing
        (2026-12-01) found a real reader (Flipper Zero) correctly completing
        anticollision/SELECT against an emulated NTAG213 (right UID/ATQA/SAK
        confirmed on the reader's own raw-bytes display) but still showing
        "ISO14443-3A (unknown)" instead of identifying it as NTAG/
        Ultralight -- consistent with the reader sending GET_VERSION right
        after SELECT to pin down the exact chip, getting no answer (this
        command was unhandled here), and falling back to a generic label.
        Only served when `version` is available (today: a freshly `scan()`ed
        tag always carries it; a `.nfc` file does not yet persist it, so
        Saved -> Mimic for NTAG files still answers READ/WRITE but not this
        -- see the design spec for why)."""
        while not stop():
            frame = self._listen_wait_rx(_LISTEN_COMMAND_TIMEOUT_S)
            if frame is None:
                return
            if len(frame) >= 2 and frame[0] == _HLTA and frame[1] == 0x00:
                _log.warning("nfc_emulate: HLTA received")
                # GOTO_SLEEP was defined but never actually issued anywhere
                # in this file -- an ST support engineer on the community
                # forum, debugging the same "reader eventually gives up on
                # a Type 2 emulation" symptom class on this exact chip,
                # confirmed the host must issue it on HLTA so the chip's
                # internal state correctly reflects ISO14443-3 HALT (silent
                # to a plain REQA, only wakes on WUPA) before the outer
                # loop's _arm_sense() re-arms the automatic responder.
                self._direct_command(_CMD_GOTO_SLEEP)
                fire({"kind": "halted"})
                return
            if frame[0] == _CMD_TYPE2_GET_VERSION and version:
                self._listen_send(version, with_crc=True)
                _log.warning("nfc_emulate: served GET_VERSION -> %s", list(version))
                fire({"kind": "get_version"})
                continue
            if version and frame[0] == _CMD_TYPE2_READ_SIG and len(frame) >= 2 and frame[1] == 0x00:
                # A real NTAG21x answers this; silence made a Flipper Zero give up on the
                # whole session (its timeout), then misread the tag as NTAG203. The
                # signature is not captured by scan()/.nfc, so it is all zeros -- the
                # same stand-in M5Stack's own emulation uses.
                self._listen_send(bytes(32), with_crc=True)
                _log.warning("nfc_emulate: served READ_SIG (zeros)")
                continue
            if version and frame[0] == _CMD_TYPE2_READ_CNT and len(frame) >= 2 and frame[1] <= 0x02:
                self._listen_send(bytes(3), with_crc=True)
                _log.warning("nfc_emulate: served READ_CNT %d (zero)", frame[1])
                continue
            if version and frame[0] == _CMD_TYPE2_CHECK_TEARING and len(frame) >= 2:
                # A real NTAG21x answers this with the counter's tearing flag;
                # silence here is harmless by itself (the Flipper just moves on
                # to PWD_AUTH after its own timeout) but still costs a timeout
                # window during the session for nothing.
                self._listen_send(bytes([_NTAG_TEARING_FLAG_DEFAULT]), with_crc=True)
                _log.warning("nfc_emulate: served CHECK_TEARING %d -> never torn", frame[1])
                continue
            if version and frame[0] == _CMD_TYPE2_PWD_AUTH and len(frame) >= 5:
                # Real hardware (2026-12-02, user report): a Flipper read all
                # 135 pages but still showed "password-protected pages!" and
                # docked 2 pages to 133/135 -- its basic read flow always ends
                # with this command, tried with the factory default password,
                # and treats silence as a failed/protected authentication. An
                # unprotected NTAG21x (the only kind scan() can ever capture a
                # usable page dump from) always accepts that default password,
                # so answering it the same way matches the real card; any
                # other password -- which we have no way to have learned from
                # a read-only scan -- gets the same NAK stand-in as an
                # out-of-range READ/WRITE.
                password = bytes(frame[1:5])
                if password == _NTAG_DEFAULT_PASSWORD:
                    self._listen_send(_NTAG_DEFAULT_PACK, with_crc=True)
                    _log.warning("nfc_emulate: served PWD_AUTH -> default PACK")
                else:
                    self._listen_send(bytes([0x00]), with_crc=False)
                    _log.warning("nfc_emulate: NAKed PWD_AUTH with a non-default password")
                continue
            if frame[0] == _CMD_TYPE2_READ and len(frame) >= 2 and pages:
                page = frame[1]
                if page >= len(pages):
                    # A real Type 2 tag NAKs a start address past its own
                    # memory instead of wrapping -- confirmed needed on real
                    # hardware (2026-12-01): a Proxmark3 probe read page 240
                    # against an emulated 135-page NTAG215, and the old
                    # modulo-wrapped reply led it to flag "Magic
                    # capabilities" and under-classify the tag as generic
                    # "MIFARE Ultralight" instead of "NTAG 2xx".
                    self._listen_send(bytes([0x00]), with_crc=False)
                    _log.warning("nfc_emulate: NAKed out-of-range READ page=%d (pages=%d)",
                                 page, len(pages))
                    continue
                reply = b"".join(pages[(page + i) % len(pages)] for i in range(4))
                self._listen_send(reply, with_crc=True)
                _log.warning("nfc_emulate: served READ page=%d -> %s", page, list(reply))
                fire({"kind": "read", "page": page})
                continue
            if frame[0] == _CMD_TYPE2_WRITE and len(frame) >= 6 and pages:
                page = frame[1]
                if page >= len(pages):
                    self._listen_send(bytes([0x00]), with_crc=False)
                    _log.warning("nfc_emulate: NAKed out-of-range WRITE page=%d (pages=%d)",
                                 page, len(pages))
                    continue
                pages[page] = bytes(frame[2:6])
                self._listen_send(bytes([0x0A]), with_crc=False)
                _log.warning("nfc_emulate: served WRITE page=%d <- %s", page, frame[2:6])
                fire({"kind": "write", "page": page})
                continue
            if len(frame) == 1 and frame[0] in (_SHORT_FRAME_REQA, _SHORT_FRAME_WUPA):
                # ISO14443-3: WUPA always re-wakes a tag regardless of its
                # current state, even already SELECTED -- a reader may send
                # it instead of HLTA to start a fresh read phase; REQA does
                # the same outside HALT, which this chip never reaches
                # mid-session (only _arm_sense()'s own GOTO_SLEEP does).
                # Real hardware (2026-12-02): a Proxmark3's `hf mfu info`
                # stalled on every one of three tries, always right here,
                # right after READ_CNT, never reaching Signature/Version/
                # Configuration/Password the way the same read against a
                # Flipper Zero did. Falling through to the generic
                # "too short, keep waiting" branch below left the chip's
                # automatic responder unarmed for the rest of this
                # function's 0.5s command timeout -- long after Proxmark's
                # own much shorter retry window had already passed, so it
                # gave up. Returning here instead lets the OUTER loop's
                # _arm_sense() run right away, same as it does on HLTA.
                _log.warning(
                    "nfc_emulate: reader re-issued %s mid-session, ending it so sense re-arms now",
                    "WUPA" if frame[0] == _SHORT_FRAME_WUPA else "REQA")
                return
            # TEMPORARY diagnostic (2026-12-02): every real ISO14443-3/Type 2
            # full-byte command carries at least a 1-byte command plus its
            # own 2-byte CRC (3 bytes total) -- confirmed on real hardware
            # across every command this file recognizes (RATS, HLTA,
            # GET_VERSION, READ, WRITE). A shorter frame that still passed
            # RX_END/CRC checking is not a real, complete command; one
            # on-device round produced exactly this (`[0x5F]`, matching only
            # the trailing CRC byte of the expected 4-byte out-of-range READ)
            # -- evidence the reader's command itself arrived truncated, a
            # receive-side counterpart to the long-tracked "our reply never
            # reaches the reader" symptom. Logged distinctly from an
            # ordinary unrecognized-but-complete command so the two can be
            # counted separately on the next real-hardware round.
            if len(frame) < 3:
                _log.warning(
                    "nfc_emulate: likely corrupted/truncated frame %s (len=%d, pages=%d "
                    "version=%s) -- too short to be a complete command",
                    frame, len(frame), len(pages), bool(version))
                continue
            # A command we don't recognize, or a Type 2 command with no page
            # memory/version to serve it from. Ignored and kept listening --
            # a real reader retries or moves on on its own -- but logged so
            # an unidentified reader probe is visible instead of silent.
            _log.warning("nfc_emulate: ignored command %s (pages=%d version=%s)",
                         frame, len(pages), bool(version))

    def emulate(
        self, tag: dict, stop: "Callable[[], bool]",
        on_event: "Callable[[dict], None] | None" = None,
    ) -> None:
        def fire(event: dict) -> None:
            if on_event is None:
                return
            try:
                on_event(event)
            except Exception:
                _log.exception("nfc_emulate on_event callback raised")

        uid_bytes = bytes(int(b, 16) for b in tag["uid"].split(":"))
        atqa_bytes = bytes(int(b, 16) for b in tag["atqa"].split(":"))
        sak = tag["sak"]
        classic_block_count = _mifare_classic.block_count_for_sak(sak)
        if classic_block_count is not None:
            # ADR-0029: the ST25R3916 cannot send custom-parity frames in
            # listener mode, so a real reader always rejects the AT reply
            # and restarts with WUPA — there is no code path that makes
            # this work on current hardware. Guarded here, at the HAL
            # boundary, in addition to the UI never offering "Mimic" for a
            # SAK=0x08 tag (tools/nfc/nfc.py), so a caller that reaches
            # emulate() directly (flint-cli, a future tool) gets the same
            # refusal instead of a doomed listen-mode session.
            raise FlintHWLimitationError(
                "MIFARE Classic card emulation is not supported on this "
                "hardware (ADR-0029) — reading/cloning is unaffected."
            )
        pages = copy.deepcopy(tag.get("pages")) or []
        version = tag.get("version")

        # TEMPORARY diagnostic instrumentation for issue #225's on-device
        # bring-up -- _log.warning() so it shows up with no logging setup
        # (Python's default lastResort handler prints WARNING+ to stderr).
        # Remove once this register sequence is confirmed working.
        _log.warning("nfc_emulate: starting uid=%s atqa=%s sak=0x%02X pages=%d",
                     tag["uid"], tag["atqa"], sak, len(pages))
        self._apdu_active = False
        self._classic_auth_active = False
        self._ensure_hw()
        if self._cc1101_sleep is not None:
            self._cc1101_sleep()
        previous_switch_interval = sys.getswitchinterval()
        sys.setswitchinterval(_LISTEN_SWITCH_INTERVAL_S)
        try:
            self._enter_listen_mode(uid_bytes, atqa_bytes, sak)
            _log.warning("nfc_emulate: PT_Memory loaded, Go-to-sense issued, waiting for a reader")
            last_heartbeat = time.monotonic()
            while not stop():
                if not self._listen_wait_selected(_LISTEN_IDLE_TIMEOUT_S):
                    now = time.monotonic()
                    if now - last_heartbeat > 2.0:
                        state = self._read_reg(_REG_PASSIVE_TARGET_DISPLAY) & 0x0F
                        _log.warning(
                            "nfc_emulate: still idle (pta_state=0x%X %s), no I_wu_a/I_wu_a* seen in the last 2s",
                            state, _PTA_STATE_NAMES.get(state, "?"))
                        last_heartbeat = now
                    continue
                _log.warning("nfc_emulate: selected (I_wu_a/I_wu_a*), serving commands")
                fire({"kind": "selected"})
                # classic_block_count is always None here — the MIFARE
                # Classic branch returned FlintHWLimitationError above.
                self._listen_serve_commands(pages, version, stop, fire)
                _log.warning("nfc_emulate: command session ended, re-arming")
                self._arm_sense()
                last_heartbeat = time.monotonic()
        finally:
            _log.warning("nfc_emulate: stopping, exiting listen mode")
            sys.setswitchinterval(previous_switch_interval)
            self._exit_listen_mode()
            if self._cc1101_wake is not None:
                self._cc1101_wake()
