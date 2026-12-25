"""RealSoundHAL — synthesizes a tone and plays it through the ES8389 codec.

The CardputerZero's audio path (ES8389 codec + AW8737A speaker amp) is
exposed as a standard ALSA device by the onboard device tree overlay
(cardputerzero-overlay, loaded by default — see
docs/cardputer/device-tree-overlays.md), so playback goes through the
`aplay` CLI rather than a custom I2S/ALSA binding.
"""
from __future__ import annotations

import contextlib
import io
import math
import os
import re
import struct
import subprocess
import tempfile
import threading
import time
import wave
from typing import Any, Callable

from flint.hal.ports import SoundPort

_SAMPLE_RATE_HZ = 22050
_AMPLITUDE = 20000  # of a signed 16-bit range (32767) — loud but not clipping

# The AW8737A speaker amp has a soft-start/ramp-up/mute period after ALSA
# playback begins, during which its output is inaudible (the ES8389 codec
# driver enables the amp on stream start, not before it). A tone placed at
# the very start of the WAV plays entirely inside that window -- silent or
# practically inaudible -- regardless of its own duration, sample rate, or
# ALSA buffer/start_threshold settings (an explicit --buffer-time=1s,
# trailing silence padding, and a too-short 500ms lead-in were each tried
# and ruled out). Measured directly on real hardware via a duration sweep
# of pure tones with no lead-in, 2026-12-03: 1000ms and 1200ms are fully
# silent, 1350ms and 1500ms play normally -- so the mute window is roughly
# 1.2-1.3s. The fix is a silent lead-in of _LEAD_IN_MS *before* the tone
# (see _tone_wav_bytes), with margin past that window, so the amp is
# already unmuted by the time the audible tone starts (a 1300ms lead-in +
# 300ms tone was confirmed audible the same session). Do not shorten
# _LEAD_IN_MS or move the tone back to the start of the WAV without
# re-testing on device with a duration sweep, since this window is
# determined by the amp's own hardware timing, not by this code.
_LEAD_IN_MS = 1400

# Pulse stream: how much audio is queued ahead of playback. Small, so a new
# signal reading is heard quickly; large enough to avoid ALSA underruns.
_PULSE_AHEAD_S = 0.15
_PULSE_BUFFER_US = 200_000

# The CardputerZero exposes two ALSA cards: the SoC's built-in HDMI audio
# (vc4hdmi, `dtparam=audio=on` fallback — nothing physically connected) and
# the ES8389 codec actually wired to the speaker/headphone amps. `aplay`
# with no -D plays to ALSA's default card, which is whichever one got
# card index 0 at boot (observed: vc4hdmi) -- silent, no error, no clue why.
# Card indices follow driver probe order and are not guaranteed stable
# across boots/kernels (same reasoning as _lirc.find_lirc_device for
# /dev/lircN), so the ES8389 card is looked up by name instead of assuming
# an index.
_CARDS_PATH = "/proc/asound/cards"
_CARD_LINE_RE = re.compile(r"^\s*(\d+)\s*\[([^]]*)\]")
_ES8389_NAME_HINT = "es8389"
_FALLBACK_DEVICE = "plughw:1,0"  # observed ES8389 card index; used only if the lookup fails


def _tone_frames(freq_hz: int, duration_ms: int) -> bytes:
    count = int(_SAMPLE_RATE_HZ * duration_ms / 1000)
    samples = [
        int(_AMPLITUDE * math.sin(2 * math.pi * freq_hz * i / _SAMPLE_RATE_HZ))
        for i in range(count)
    ]
    return struct.pack(f"<{count}h", *samples)


def _silence_frames(seconds: float) -> bytes:
    return bytes(2 * int(_SAMPLE_RATE_HZ * seconds))


def _tone_wav_bytes(freq_hz: int, duration_ms: int) -> bytes:
    frames = _silence_frames(_LEAD_IN_MS / 1000) + _tone_frames(freq_hz, duration_ms)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(_SAMPLE_RATE_HZ)
        wav.writeframes(frames)
    return buf.getvalue()


#  Segments approximating the real WhatsApp-style notification sound
# (see docs/superpowers trail, 2026-12-03): a short chord sweep, not a single
# tone. Each tuple is (low_freq_hz | None, high_freq_hz, duration_ms); the
# low component only exists on the later segments, matching the real sound's
# spectrogram (a bass note joins underneath the swept high tone partway
# through). Confirmed by ear against the real audio, including the need for
# a slow attack/release instead of _tone_wav_bytes's instant on/off.
_NOTIFY_SEGMENTS: list[tuple["int | None", int, int]] = [
    (None, 2400, 50),
    (None, 4100, 45),
    (2200, 4950, 45),
    (1050, 4700, 50),
]
_NOTIFY_LOW_AMPLITUDE = 12000
_NOTIFY_HIGH_AMPLITUDE = 7200
_NOTIFY_CROSSFADE_MS = 3  # between segments, to avoid audible clicks
_NOTIFY_ATTACK_MS = 40
_NOTIFY_RELEASE_MS = 25


def _notify_wav_bytes() -> bytes:
    lead_in_frame_count = int(_SAMPLE_RATE_HZ * _LEAD_IN_MS / 1000)
    samples = [0.0] * lead_in_frame_count

    for low_freq_hz, high_freq_hz, duration_ms in _NOTIFY_SEGMENTS:
        n = int(_SAMPLE_RATE_HZ * duration_ms / 1000)
        segment = [
            _NOTIFY_HIGH_AMPLITUDE * math.sin(2 * math.pi * high_freq_hz * i / _SAMPLE_RATE_HZ)
            for i in range(n)
        ]
        if low_freq_hz is not None:
            for i in range(n):
                segment[i] += _NOTIFY_LOW_AMPLITUDE * math.sin(2 * math.pi * low_freq_hz * i / _SAMPLE_RATE_HZ)
        fade_n = min(int(_SAMPLE_RATE_HZ * _NOTIFY_CROSSFADE_MS / 1000), n // 4)
        for i in range(fade_n):
            segment[i] *= i / fade_n
            segment[n - 1 - i] *= i / fade_n
        samples.extend(segment)

    attack_n = int(_SAMPLE_RATE_HZ * _NOTIFY_ATTACK_MS / 1000)
    release_n = int(_SAMPLE_RATE_HZ * _NOTIFY_RELEASE_MS / 1000)
    tone_start = lead_in_frame_count
    for i in range(attack_n):
        samples[tone_start + i] *= (i / attack_n) ** 1.5
    for i in range(release_n):
        samples[-1 - i] *= (i / release_n) ** 1.5

    frames = struct.pack(f"<{len(samples)}h", *(int(max(-32767, min(32767, s))) for s in samples))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(_SAMPLE_RATE_HZ)
        wav.writeframes(frames)
    return buf.getvalue()


def _find_es8389_device(fallback: str) -> str:
    """Returns the `aplay -D` argument for the ES8389 card, by name lookup
    in /proc/asound/cards. Returns ``fallback`` when the card is not found
    (e.g. a board without this codec) instead of raising -- beep() then
    plays to a guessed device and may be silent, which matches every other
    sub-HAL's "pins not present" degradation instead of crashing the tool."""
    try:
        with open(_CARDS_PATH) as f:
            text = f.read()
    except OSError:
        return fallback
    for line in text.splitlines():
        match = _CARD_LINE_RE.match(line)
        if match and _ES8389_NAME_HINT in match.group(2).lower():
            return f"plughw:{match.group(1)},0"
    return fallback


class RealSoundHAL(SoundPort):
    """`exec_fn` matches `RealSysHAL.exec` (argv[] -> (returncode, output)),
    same injection pattern as RealWifiHAL/RealBtHAL/RealRfHAL."""

    def __init__(
        self,
        exec_fn: "Callable[[list[str]], tuple[int, str]]",
        popen_fn: "Callable[..., Any]" = subprocess.Popen,
    ) -> None:
        self._exec = exec_fn
        self._popen = popen_fn
        self._device: "str | None" = None
        self._lock = threading.Lock()

    def _resolve_device(self) -> str:
        with self._lock:
            if self._device is None:
                self._device = _find_es8389_device(_FALLBACK_DEVICE)
            return self._device

    def beep(self, freq_hz: int = 880, duration_ms: int = 300) -> None:
        self._play(_tone_wav_bytes(freq_hz, duration_ms))

    def notify(self) -> None:
        self._play(_notify_wav_bytes())

    def pulse(
        self,
        next_pulse: Callable[[], tuple[float, int]],
        duration_ms: int,
        stop_flag: Callable[[], bool],
    ) -> None:
        argv = [
            "aplay", "-q", "-t", "raw", "-f", "S16_LE", "-c", "1",
            "-r", str(_SAMPLE_RATE_HZ), f"--buffer-time={_PULSE_BUFFER_US}",
            "-D", self._resolve_device(), "-",
        ]
        proc = self._popen(argv, stdin=subprocess.PIPE)
        try:
            proc.stdin.write(_silence_frames(_LEAD_IN_MS / 1000))
            queued_until = time.monotonic() + _LEAD_IN_MS / 1000
            while not stop_flag():
                if time.monotonic() < queued_until - _PULSE_AHEAD_S:
                    time.sleep(0.02)
                    continue
                interval, freq = next_pulse()
                period = max(interval, duration_ms / 1000)
                proc.stdin.write(
                    _tone_frames(freq, duration_ms)
                    + _silence_frames(period - duration_ms / 1000)
                )
                proc.stdin.flush()
                queued_until = max(queued_until, time.monotonic()) + period
        finally:
            # Kill instead of draining, so leaving the hunt is immediate.
            proc.kill()
            proc.wait()
            # The pipe may already be broken; only the descriptor matters.
            with contextlib.suppress(OSError):
                proc.stdin.close()

    def _play(self, wav_bytes: bytes) -> None:
        fd, path = tempfile.mkstemp(suffix=".wav")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(wav_bytes)
            self._exec(["aplay", "-q", "-D", self._resolve_device(), path])
        finally:
            os.unlink(path)
