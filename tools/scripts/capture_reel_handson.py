#!/usr/bin/env python3
"""Capture a hands-on flint reel — emulator screen projected inside the
Cardputer Zero product photo, with Ken Burns + float animation.

Usage:
    .venv/bin/python tools/scripts/capture_reel_handson.py

Output:
    docs/reel/reel_handson.mp4

Pipeline:
  1. Intro: Hardware Reveal — Cardputer fades in, screen lights up with flint logo
  2. 10 live scenes captured via WebSocket, composed inside the hardware photo
  3. Outro: logo + tagline (reused from capture_reel.py)
  4. All frames at 2160×3840 (9:16 4K portrait), watermarked @marivaaldo
  5. ffmpeg assembles frames → H.264 MP4
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import signal
import string
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from flint.display.handson_compositor import (
    CANVAS_W,
    CANVAS_H,
    FrameWriter,
    make_handson_intro_frames,
    compose_handson_frame,
    make_outro_frames,
    load_hardware_photo,
)

try:
    from websockets.asyncio.client import connect as ws_connect
except ImportError:
    from websockets.client import connect as ws_connect  # type: ignore[attr-defined,no-redef]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

REPO_ROOT    = Path(__file__).resolve().parents[2]
OUT_DIR      = REPO_ROOT / "docs" / "reel"
VENV_PYTHON  = REPO_ROOT / ".venv" / "bin" / "python"
LOGO_PATH    = REPO_ROOT / "docs" / "flint_logo.png"

PORT           = 8080
FPS            = 30
SCENE_DURATION = 3.0

_AUTH_TOKEN: str | None = None


def _random_password(length: int = 24) -> str:
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(length))


def _ws_url(path: str, scale: int = 1) -> str:
    qs = f"scale={scale}"
    if _AUTH_TOKEN:
        qs += f"&token={_AUTH_TOKEN}"
    return f"ws://127.0.0.1:{PORT}{path}?{qs}"


# ---------------------------------------------------------------------------
# Scenes (same as capture_reel.py)
# ---------------------------------------------------------------------------

@dataclass
class Scene:
    slug: str
    label: str
    keys: list[str]
    settle: float
    action_key: str | None = None
    menu_mode: str = "carousel"


_TO_HOME_MENU = ["OK"]
_TO_TOOLS = _TO_HOME_MENU + ["RIGHT"] * 9  + ["OK"]
_TO_WIFI  = _TO_HOME_MENU + ["RIGHT"] * 10 + ["OK"]
_TO_NET   = _TO_HOME_MENU + ["RIGHT"] * 7  + ["OK"]
_TO_RF    = _TO_HOME_MENU + ["RIGHT"] * 8  + ["OK"]
_TO_NFC   = _TO_HOME_MENU + ["RIGHT"] * 6  + ["OK"]
_TO_SYS   = _TO_HOME_MENU + ["RIGHT"] * 11 + ["OK"]

_TO_PING_RUN = _TO_NET + ["RIGHT"] * 3 + ["OK"] + ["RIGHT"] * 11 + ["OK"] + ["DOWN"] * 3 + ["OK"]

SCENES: list[Scene] = [
    Scene("home",       "Home",           [],                                                            0.5, None,  "carousel"),
    Scene("list_menu",  "Categories",     _TO_HOME_MENU,                                                1.0, "OK",  "list"),
    Scene("wifi",       "WiFi Scan",      _TO_WIFI + ["RIGHT"] * 14 + ["OK"],                           6.0, "OK",  "carousel"),
    Scene("deauth",     "Deauth Attack",  _TO_WIFI + ["RIGHT"] * 2 + ["OK"] + ["OK"] + ["DOWN"] * 4 + ["OK"], 6.0, "OK", "carousel"),
    Scene("sysmon",     "System Monitor", _TO_SYS  + ["RIGHT"] * 2 + ["OK"],                            3.0, "OK",  "carousel"),
    Scene("codegotchi", "CodeGotchi",     _TO_TOOLS + ["OK"],                                           3.0, "OK",  "carousel"),
    Scene("ping",       "Ping",           _TO_PING_RUN,                                                 6.0, "OK",  "carousel"),
    Scene("nfc",        "NFC Scan",       _TO_NFC  + ["OK"] + ["TAB"],                                  5.0, "TAB", "carousel"),
    Scene("rf",         "RF Scan",        _TO_RF   + ["OK"] + ["TAB"],                                  6.0, "TAB", "carousel"),
    Scene("probe",      "Probe Scan",     _TO_WIFI + ["RIGHT"] * 12 + ["OK"] + ["TAB"],                 4.0, "TAB", "carousel"),
]


# ---------------------------------------------------------------------------
# WebSocket capture (unchanged from capture_reel.py)
# ---------------------------------------------------------------------------

async def _recv(ws, timeout: float = 2.0) -> bytes:
    try:
        return await asyncio.wait_for(ws.recv(), timeout=timeout)
    except asyncio.TimeoutError:
        return b""


async def _capture_scene_frames(scene: Scene) -> list[bytes]:
    collected: list[bytes] = []
    async with ws_connect(_ws_url("/ws/screen", 1), ping_interval=None) as ws:
        frame = await _recv(ws, timeout=5.0)
        if not frame:
            return collected

        if not scene.keys:
            collected.append(frame)
        else:
            for key in scene.keys:
                await ws.send(key)
                f = await _recv(ws, timeout=1.0)
                if f:
                    frame = f

            deadline = asyncio.get_event_loop().time() + scene.settle
            while asyncio.get_event_loop().time() < deadline:
                f = await _recv(ws, timeout=1.0 / FPS)
                if f:
                    frame = f
                    collected.append(frame)

            if not collected:
                collected.append(frame)

    return collected


async def _kill_port() -> None:
    for _ in range(3):
        p = await asyncio.create_subprocess_exec(
            "bash", "-c", f"lsof -ti:{PORT} | xargs kill -9 2>/dev/null; true",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await p.wait()
        await asyncio.sleep(0.3)
    for _ in range(12):
        check = await asyncio.create_subprocess_exec(
            "bash", "-c", f"lsof -ti:{PORT} 2>/dev/null | grep -q . && echo busy || echo free",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await check.communicate()
        if out.strip() == b"free":
            return
        await asyncio.sleep(0.25)
    print(f"WARNING: port {PORT} may still be in use")


async def _setup_auth() -> None:
    global _AUTH_TOKEN
    username = f"capture_{secrets.token_hex(4)}"
    password = _random_password()
    loop = asyncio.get_event_loop()
    resp = await loop.run_in_executor(
        None,
        lambda: urllib.request.urlopen(
            f"http://127.0.0.1:{PORT}/api/auth/port", timeout=2.0
        ).read(),
    )
    info = json.loads(resp)
    file_port = info["port"]
    body = json.dumps({"username": username, "password": password}).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{file_port}/api/auth/setup",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    resp = await loop.run_in_executor(
        None, lambda: urllib.request.urlopen(req, timeout=5.0).read()
    )
    result = json.loads(resp)
    _AUTH_TOKEN = result["token"]
    print(f"  auth setup complete (user={username}, token={_AUTH_TOKEN[:12]}...)")


async def _start_app() -> asyncio.subprocess.Process:
    env = os.environ.copy()
    env.update({"FLINT_TARGET": "emulator", "FLINT_MOCK_HAL": "1",
                "FLINT_HEADLESS": "1", "FLINT_WEB": "1"})
    proc = await asyncio.create_subprocess_exec(
        str(VENV_PYTHON), "-m", "flint",
        cwd=str(REPO_ROOT), env=env,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    print("Waiting for WebSocket to become available...")
    for attempt in range(80):
        await asyncio.sleep(0.25)
        try:
            loop = asyncio.get_event_loop()
            resp = await loop.run_in_executor(
                None,
                lambda: urllib.request.urlopen(
                    f"http://127.0.0.1:{PORT}/api/auth/port", timeout=0.5
                ).read()
            )
            if resp:
                print(f"  app ready after ~{attempt * 0.25:.1f}s")
                await _setup_auth()
                await asyncio.sleep(0.1)
                return proc
        except Exception:
            pass
    print("  WARNING: app did not respond in 20s, proceeding anyway")
    return proc


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

async def build_reel() -> None:
    global _AUTH_TOKEN
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_mp4 = OUT_DIR / "reel_handson.mp4"
    print(f"\n→ streaming frames to ffmpeg → {out_mp4.relative_to(REPO_ROOT)}")

    photo = load_hardware_photo()

    fw = FrameWriter(out_mp4, CANVAS_W, CANVAS_H, FPS)
    last_scene_frame: Image.Image | None = None

    try:
        # 1. Intro
        print("\n→ intro: Hardware Reveal")
        intro_frames = make_handson_intro_frames()
        for f in intro_frames:
            fw.write(f)
        fw.fade_out(intro_frames[-1])
        del intro_frames
        print(f"  {fw.idx} intro frames (incl. fade-out)")

        # 2. Scenes
        target_count = round(SCENE_DURATION * FPS)

        for scene in SCENES:
            print(f"\n→ scene: {scene.slug} ({scene.label})")
            _AUTH_TOKEN = None
            await _kill_port()
            _set_prefs(scene.menu_mode)
            proc = await _start_app()

            try:
                raw_frames = await _capture_scene_frames(scene)
            finally:
                proc.send_signal(signal.SIGTERM)
                try:
                    await asyncio.wait_for(proc.wait(), timeout=3)
                except asyncio.TimeoutError:
                    proc.kill()
                    await asyncio.sleep(0.5)
                await _kill_port()

            if not raw_frames:
                print(f"  WARNING: no frames for {scene.slug}, skipping")
                continue

            if len(raw_frames) >= target_count:
                step = len(raw_frames) / target_count
                selected = [raw_frames[round(i * step)] for i in range(target_count)]
            else:
                selected = raw_frames + [raw_frames[-1]] * (target_count - len(raw_frames))
            del raw_frames

            # Compose with Ken Burns + float — scene_t and cycle_t advance per frame
            first_composed = compose_handson_frame(
                selected[0], scene.label, photo,
                scene_t=0.0, cycle_t=0.0,
            )
            fw.transition_in(last_scene_frame, first_composed)
            fw.write(first_composed)
            last_scene_frame = first_composed

            for i, jpeg in enumerate(selected[1:], start=1):
                scene_t = i / (target_count - 1)
                cycle_t = i / target_count
                last_scene_frame = compose_handson_frame(
                    jpeg, scene.label, photo,
                    scene_t=scene_t, cycle_t=cycle_t,
                )
                fw.write(last_scene_frame)

            print(f"  {target_count} scene frames + transition")

        # 3. Outro
        print("\n→ outro")
        outro_frames = make_outro_frames(LOGO_PATH, FPS)
        if last_scene_frame is not None:
            fw.fade_out(last_scene_frame)
        fw.fade_in(outro_frames[0])
        for f in outro_frames:
            fw.write(f)
        del outro_frames

        print(f"\n  total frames piped: {fw.idx}")

    finally:
        fw.finish()

    print(f"  done: {out_mp4}")
    print(f"  size: {out_mp4.stat().st_size / 1024 / 1024:.1f} MB")


def _set_prefs(menu_mode: str = "carousel") -> dict:
    prefs_path = Path.home() / ".flint" / "prefs.json"
    original: dict = {}
    try:
        if prefs_path.exists():
            original = json.loads(prefs_path.read_text())
        prefs_path.parent.mkdir(parents=True, exist_ok=True)
        prefs_path.write_text(json.dumps({**original, "menu_mode": menu_mode}, indent=2))
    except Exception as e:
        print(f"Warning: could not set prefs: {e}")
    return original


def _restore_prefs(original: dict) -> None:
    prefs_path = Path.home() / ".flint" / "prefs.json"
    try:
        if original:
            prefs_path.write_text(json.dumps(original, indent=2))
    except Exception as e:
        print(f"Warning: could not restore prefs: {e}")


async def main() -> None:
    await _kill_port()
    original = _set_prefs()
    try:
        await build_reel()
        print("\nDone.")
    finally:
        await _kill_port()
        _restore_prefs(original)


if __name__ == "__main__":
    asyncio.run(main())
