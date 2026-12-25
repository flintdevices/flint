# ADR-0043

Title: Repeating beeps use one continuous audio stream
Status: Accepted
Category: Architecture
Tags: [audio, hal, device-finder]
Keywords: AW8737A, aplay, lead-in, sound_pulse, proximity beep
Summary: SoundPort gains pulse(), which keeps one aplay process open so the
amp lead-in is paid once and the beep cadence can follow a live reading.
Related: ADR-0040 (onboard channel scans)
Date: 2026-12-25

---

## Context

The speaker amp stays muted for about 1.2 to 1.3 s after playback starts, so
every `beep()` carries a 1400 ms silent lead-in. Device Finder asked for one
beep every 0.12 to 1.4 s, so each call outlasted its interval: the cadence was
fixed at about 1.5 s and only the pitch changed.

## Decision

`SoundPort.pulse(next_pulse, duration_ms, stop_flag)` streams raw PCM to a
single `aplay` process. It writes the lead-in once, then one tone plus silence
per period, keeping only 150 ms queued so a new reading is heard quickly.

## Consequences

- The beep cadence follows the signal. The first beep still takes about 1.4 s.
- The audio device is held during a hunt; other sounds fail meanwhile.
- Not yet verified on hardware: whether the amp stays unmuted through the
  silence between pulses, and whether 150 ms avoids underruns.

## Alternatives considered

1. Shorten the lead-in. Rejected: hardware measurements show it is required.
2. Pre-render several seconds of pulses per WAV. Rejected: every file pays the
   lead-in again and reacts late to the signal.
