"""Tests for RealSoundHAL using a fake exec_fn (no hardware/aplay required)."""
import wave
from io import BytesIO

from flint.hal.real.sound import (
    _LEAD_IN_MS,
    _NOTIFY_SEGMENTS,
    RealSoundHAL,
    _find_es8389_device,
    _notify_wav_bytes,
    _tone_wav_bytes,
)


def test_tone_wav_bytes_is_a_valid_mono_16bit_wav():
    wav_bytes = _tone_wav_bytes(freq_hz=880, duration_ms=100)
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getnframes() > 0


def test_tone_wav_bytes_has_a_silent_lead_in_before_the_tone():
    """Regression for a real-hardware bug: the AW8737A speaker amp mutes or
    heavily attenuates its output during a soft-start ramp-up right after
    ALSA playback begins. A tone placed at the very start of the WAV played
    mostly or entirely inside that window -- practically inaudible --
    regardless of ALSA buffer settings (both an explicit --buffer-time and
    trailing silence padding were tried and ruled out). Confirmed on real
    hardware, 2026-12-01 through 2026-12-03. A silent lead-in before the
    tone lets the amp finish ramping up before anything audible plays."""
    wav_bytes = _tone_wav_bytes(freq_hz=880, duration_ms=100)
    lead_in_frames = int(_LEAD_IN_MS * 22050 / 1000)
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        lead_in = wav.readframes(lead_in_frames)
    assert lead_in == b"\x00" * len(lead_in)


def test_tone_wav_bytes_total_length_includes_lead_in_plus_tone():
    wav_bytes = _tone_wav_bytes(freq_hz=880, duration_ms=200)
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        duration_s = wav.getnframes() / wav.getframerate()
    assert abs(duration_s - (_LEAD_IN_MS + 200) / 1000) < 0.01


def test_beep_calls_aplay_with_a_wav_path_argv_only():
    calls = []

    def fake_exec(argv):
        calls.append(argv)
        return (0, "")

    RealSoundHAL(exec_fn=fake_exec).beep(freq_hz=880, duration_ms=100)

    assert len(calls) == 1
    argv = calls[0]
    assert argv[0] == "aplay"
    assert argv[-1].endswith(".wav")
    assert all(isinstance(arg, str) for arg in argv)


def test_beep_does_not_request_an_explicit_buffer_time():
    """An explicit --buffer-time was tried and removed on 2026-12-01 as a
    (wrong) fix attempt for a quiet/truncated beep; the real cause (the
    speaker amp's soft-start ramp-up) is instead handled by a silent lead-in
    in the WAV itself -- see test_tone_wav_bytes_has_a_silent_lead_in_before_the_tone.
    Do not re-add --buffer-time without re-testing on device."""
    calls = []
    RealSoundHAL(exec_fn=lambda argv: calls.append(argv) or (0, "")).beep(duration_ms=300)
    assert "--buffer-time" not in calls[0]


def test_beep_targets_the_resolved_device_explicitly():
    """Regression for a real-hardware bug: `aplay` with no -D plays to
    ALSA's default card, which on a real CardputerZero was the SoC's
    unconnected HDMI output (card 0), not the ES8389 speaker path (card 1)
    -- silent with no error. The device must always be passed explicitly."""
    calls = []
    RealSoundHAL(exec_fn=lambda argv: calls.append(argv) or (0, "")).beep()
    argv = calls[0]
    assert "-D" in argv
    assert argv[argv.index("-D") + 1] != ""


def test_notify_wav_bytes_is_a_valid_mono_16bit_wav():
    wav_bytes = _notify_wav_bytes()
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getnframes() > 0


def test_notify_wav_bytes_has_a_silent_lead_in_before_the_sound():
    """Same amp soft-start issue as beep() -- see
    test_tone_wav_bytes_has_a_silent_lead_in_before_the_tone."""
    wav_bytes = _notify_wav_bytes()
    lead_in_frames = int(_LEAD_IN_MS * 22050 / 1000)
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        lead_in = wav.readframes(lead_in_frames)
    assert lead_in == b"\x00" * len(lead_in)


def test_notify_wav_bytes_total_length_includes_lead_in_plus_all_segments():
    wav_bytes = _notify_wav_bytes()
    total_segments_ms = sum(duration_ms for _, _, duration_ms in _NOTIFY_SEGMENTS)
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        duration_s = wav.getnframes() / wav.getframerate()
    assert abs(duration_s - (_LEAD_IN_MS + total_segments_ms) / 1000) < 0.01


def test_notify_calls_aplay_with_a_wav_path_argv_only():
    calls = []

    def fake_exec(argv):
        calls.append(argv)
        return (0, "")

    RealSoundHAL(exec_fn=fake_exec).notify()

    assert len(calls) == 1
    argv = calls[0]
    assert argv[0] == "aplay"
    assert argv[-1].endswith(".wav")
    assert all(isinstance(arg, str) for arg in argv)


def test_notify_targets_the_resolved_device_explicitly():
    calls = []
    RealSoundHAL(exec_fn=lambda argv: calls.append(argv) or (0, "")).notify()
    argv = calls[0]
    assert "-D" in argv
    assert argv[argv.index("-D") + 1] != ""


_CARDS_WITH_ES8389 = """\
 0 [vc4hdmi        ]: vc4-hdmi - vc4-hdmi
                      vc4-hdmi
 1 [ES8389Audio    ]: ES8389-Audio - ES8389-Audio
                      ES8389-Audio
"""

_CARDS_WITHOUT_ES8389 = """\
 0 [vc4hdmi        ]: vc4-hdmi - vc4-hdmi
                      vc4-hdmi
"""


def test_find_es8389_device_picks_its_card_index(tmp_path, monkeypatch):
    cards_file = tmp_path / "cards"
    cards_file.write_text(_CARDS_WITH_ES8389)
    monkeypatch.setattr("flint.hal.real.sound._CARDS_PATH", str(cards_file))
    assert _find_es8389_device(fallback="plughw:9,0") == "plughw:1,0"


def test_find_es8389_device_falls_back_when_card_absent(tmp_path, monkeypatch):
    cards_file = tmp_path / "cards"
    cards_file.write_text(_CARDS_WITHOUT_ES8389)
    monkeypatch.setattr("flint.hal.real.sound._CARDS_PATH", str(cards_file))
    assert _find_es8389_device(fallback="plughw:9,0") == "plughw:9,0"


def test_find_es8389_device_falls_back_when_proc_asound_missing(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.hal.real.sound._CARDS_PATH", str(tmp_path / "missing"))
    assert _find_es8389_device(fallback="plughw:9,0") == "plughw:9,0"


def test_pulse_streams_one_process_with_a_single_lead_in():
    written = []
    spawned = []

    class FakeProc:
        killed = False

        def __init__(self):
            self.stdin = self

        def write(self, data):
            written.append(len(data))

        def flush(self):
            pass

        def close(self):
            pass

        def kill(self):
            self.killed = True

        def wait(self):
            pass

    def popen(argv, **kwargs):
        spawned.append((argv, FakeProc()))
        return spawned[-1][1]

    hal = RealSoundHAL(exec_fn=lambda argv: (0, ""), popen_fn=popen)
    pulses = []

    def next_pulse():
        pulses.append(1)
        return 0.1, 1000

    hal.pulse(next_pulse, 80, lambda: len(pulses) >= 3)

    assert len(spawned) == 1
    assert spawned[0][0][0] == "aplay"
    assert spawned[0][1].killed
    assert len(written) == 4  # one lead-in plus three pulses
    assert written[1] < written[0]
