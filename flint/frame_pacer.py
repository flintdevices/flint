"""When is the next UI frame due?

The main loop used to render every screen every 1/30 s. On the CardputerZero's
CM0 one frame costs ~40 ms of CPU (76% of it FreeType glyph rasterization, C
code that holds the GIL), so that loop kept one core at ~95% on every screen,
menus included, and starved worker threads of the GIL -- NFC card emulation must
answer a reader within a few milliseconds, and a Flipper Zero abandons a
135-page read at the first reply that arrives late.

FramePacer decides *when* to draw; the caller polls input on its own (~10 ms)
cadence so input latency does not depend on the frame rate:

* while consecutive frames are identical the rate drops to ``idle_fps``;
* a changed frame (animation, new data) restores ``target_fps``;
* ``cap`` (``ctx.ui_fps_cap``, set by a tool running a hard-deadline worker)
  only ever lowers the rate;
* a key press forces the next frame and ends idle mode.
"""
from __future__ import annotations

import math
import time
from typing import Callable


class FramePacer:
    def __init__(
        self,
        target_fps: float,
        idle_fps: float = 4.0,
        idle_after: int = 3,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._target = float(target_fps)
        self._idle_fps = float(idle_fps)
        self._idle_after = idle_after
        self._clock = clock
        self._last: "float | None" = None
        self._idle_frames = 0
        self._forced = False

    def frame_time(self, cap: object = None) -> float:
        fps = self._target
        if isinstance(cap, (int, float)) and not isinstance(cap, bool) and math.isfinite(cap) and cap > 0:
            fps = min(fps, float(cap))
        if self._idle_frames >= self._idle_after:
            fps = min(fps, self._idle_fps)
        return 1.0 / fps

    def due(self, cap: object = None) -> bool:
        if self._forced or self._last is None:
            return True
        return self._clock() - self._last >= self.frame_time(cap)

    def frame_rendered(self, changed: bool) -> None:
        self._last = self._clock()
        self._forced = False
        self._idle_frames = 0 if changed else self._idle_frames + 1

    def key_seen(self) -> None:
        self._forced = True
        self._idle_frames = 0
