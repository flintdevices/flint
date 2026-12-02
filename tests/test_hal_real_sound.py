"""Tests for RealSoundHAL using a fake exec_fn (no hardware/aplay required)."""
import wave
from io import BytesIO

from flint.hal.real.sound import _MIN_WAV_MS, RealSoundHAL, _find_es8389_device, _tone_wav_bytes


def test_tone_wav_bytes_is_a_valid_mono_16bit_wav():
    wav_bytes = _tone_wav_bytes(freq_hz=880, duration_ms=100)
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getnframes() > 0


def test_tone_wav_bytes_is_padded_to_the_minimum_playable_length():
    """Regression for a real-hardware bug: `aplay` negotiates a ~1s buffer
    by default on this card, and ALSA's start_threshold equals that buffer
    size -- any WAV shorter than it is dumped as a quiet, rushed fragment at
    close()/drain instead of playing normally. Confirmed on real hardware,
    2026-12-02, that this happens regardless of an explicit --buffer-time.
    A short beep must be padded with trailing silence to reach _MIN_WAV_MS
    so the buffer threshold is met during normal playback."""
    wav_bytes = _tone_wav_bytes(freq_hz=880, duration_ms=100)
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        duration_s = wav.getnframes() / wav.getframerate()
    assert duration_s >= _MIN_WAV_MS / 1000


def test_tone_wav_bytes_does_not_truncate_a_tone_longer_than_the_minimum():
    wav_bytes = _tone_wav_bytes(freq_hz=880, duration_ms=_MIN_WAV_MS + 200)
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        duration_s = wav.getnframes() / wav.getframerate()
    assert duration_s >= (_MIN_WAV_MS + 200) / 1000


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
    (wrong) fix attempt for a quiet/truncated beep; the real cause (ALSA's
    own ~1s default buffer threshold) is instead handled by padding the WAV
    itself -- see test_tone_wav_bytes_is_padded_to_the_minimum_playable_length.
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
