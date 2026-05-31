"""CCTV / IP Camera Scanner

Scans the local network for IP cameras via TCP port probing, HTTP fingerprinting,
brand detection, default-credential testing, and RTSP/MJPEG stream detection.
"""
from __future__ import annotations

import json
import re
import socket
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700, STONE_800,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    CYAN_500, WARNING,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_ASSETS = Path(__file__).parent / "assets"

_DEFAULT_CREDS: list[list[str]] = json.loads(
    (_ASSETS / "cctv_default_creds.json").read_text()
)
_RTSP_PATHS: list[str] = json.loads(
    (_ASSETS / "cctv_rtsp_paths.json").read_text()
)
_MJPEG_PATHS: list[str] = json.loads(
    (_ASSETS / "cctv_mjpeg_paths.json").read_text()
)
_BRAND_SIGS: dict[str, list[str]] = json.loads(
    (_ASSETS / "cctv_brand_sigs.json").read_text()
)

_CAMERA_PORTS = [80, 443, 554, 8080, 8081, 8082, 8083, 8088, 8090, 8443, 8554, 3702]
_MODES = ["LAN", "Single"]

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 2
_ROW_H = 14


@flint_tool
class CctvScannerTool:
    id = "cctv_scanner"
    name = "CCTV Scanner"
    category = "Network"
    icon = ""

    _MODES = _MODES

    def __init__(self) -> None:
        self._scanning = False
        self._stop = False
        self._cameras: list[dict] = []
        self._stats = {"scanned": 0, "cameras": 0, "streams": 0, "creds": 0}
        self._status = "Idle"
        self._mode_idx = 0
        self._scroll = 0
        self._lock = threading.Lock()
        self._ctx: "FlintContext | None" = None

    def init(self, ctx: "FlintContext") -> None:
        self._ctx = ctx
        self._stop = False

    def deinit(self, ctx: "FlintContext") -> None:
        self._stop = True

    # ------------------------------------------------------------------
    # Worker (all blocking I/O here)
    # ------------------------------------------------------------------

    def _worker(self) -> None:
        self._set(scanning=True, stop=False, cameras=[],
                  stats={"scanned": 0, "cameras": 0, "streams": 0, "creds": 0},
                  status="Starting...")

        mode = _MODES[self._mode_idx]
        if mode == "LAN":
            targets = self._arp_hosts()
            self._set(status=f"LAN: {len(targets)} hosts")
        else:
            # Single — use gateway as placeholder; user can't type on no-keyboard device
            targets = ["192.168.1.1"]
            self._set(status="Single: 192.168.1.1")

        total = len(targets)
        cams = 0
        streams = 0
        creds_found = 0

        for idx, ip in enumerate(targets):
            if self._get("stop"):
                break
            self._set(status=f"{idx + 1}/{total}: {ip}")
            with self._lock:
                stats = dict(self._stats)
                stats["scanned"] = idx + 1
                self._stats = stats

            cam = self._scan_host(ip)
            if cam:
                cams += 1
                streams += len(cam["streams"]) + len(cam["mjpeg_urls"])
                if cam["creds"]:
                    creds_found += 1
                with self._lock:
                    self._cameras = list(self._cameras) + [cam]
                    self._stats = {
                        "scanned": idx + 1,
                        "cameras": cams,
                        "streams": streams,
                        "creds": creds_found,
                    }

        self._save_loot()
        self._set(scanning=False,
                  status=f"Done: {cams} cams, {streams} streams")

    def _set(self, **kw) -> None:
        with self._lock:
            for k, v in kw.items():
                setattr(self, f"_{k}", v)

    def _get(self, key: str):
        with self._lock:
            return getattr(self, f"_{key}")

    # ------------------------------------------------------------------
    # Network helpers
    # ------------------------------------------------------------------

    def _tcp_open(self, ip: str, port: int, timeout: float = 0.8) -> bool:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            return s.connect_ex((ip, port)) == 0
        except Exception:
            return False
        finally:
            s.close()

    def _http_get(self, url: str, timeout: int = 4,
                  auth: tuple[str, str] | None = None) -> tuple[int, dict, str]:
        """HTTP GET via socket. Returns (status_code, headers, body[:2000])."""
        m = re.match(r"https?://([^/:]+)(?::(\d+))?(/.*)$", url)
        if not m:
            return 0, {}, ""
        host = m.group(1)
        port = int(m.group(2)) if m.group(2) else 80
        path = m.group(3) or "/"
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect((host, port))
            auth_hdr = ""
            if auth:
                import base64
                cred = base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
                auth_hdr = f"Authorization: Basic {cred}\r\n"
            req = (f"GET {path} HTTP/1.0\r\nHost: {host}\r\n"
                   f"{auth_hdr}Connection: close\r\n\r\n")
            s.sendall(req.encode())
            data = b""
            while len(data) < 8192:
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
            text = data.decode("utf-8", errors="replace")
            m2 = re.match(r"HTTP/\S+\s+(\d+)", text)
            code = int(m2.group(1)) if m2 else 0
            return code, {}, text[:2000]
        except Exception:
            return 0, {}, ""
        finally:
            s.close()

    def _rtsp_describe(self, ip: str, port: int, path: str, timeout: int = 2) -> bool:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect((ip, port))
            uri = f"rtsp://{ip}:{port}{path}"
            req = (f"DESCRIBE {uri} RTSP/1.0\r\n"
                   f"CSeq: 1\r\nAccept: application/sdp\r\n\r\n")
            s.sendall(req.encode())
            resp = s.recv(512).decode("utf-8", errors="replace")
            return "200 OK" in resp
        except Exception:
            return False
        finally:
            s.close()

    def _arp_hosts(self) -> list[str]:
        hosts: set[str] = set()
        if self._ctx is None:
            return []
        try:
            _, out = self._ctx.hal.sys_exec(["ip", "neigh", "show"])
            for line in out.splitlines():
                parts = line.split()
                if parts and re.match(r"\d+\.\d+\.\d+\.\d+", parts[0]):
                    ip = parts[0]
                    if not ip.endswith(".255") and not ip.endswith(".0"):
                        hosts.add(ip)
        except Exception:
            pass
        try:
            _, out = self._ctx.hal.sys_exec(["arp", "-an"])
            for line in out.splitlines():
                m = re.search(r"\((\d+\.\d+\.\d+\.\d+)\)", line)
                if m:
                    ip = m.group(1)
                    if not ip.endswith(".255") and not ip.endswith(".0"):
                        hosts.add(ip)
        except Exception:
            pass
        return sorted(hosts)

    # ------------------------------------------------------------------
    # 8-stage scan pipeline
    # ------------------------------------------------------------------

    def _scan_host(self, ip: str) -> dict | None:
        cam: dict = {
            "ip": ip, "brand": "Unknown", "open_ports": [],
            "login_url": "", "creds": None, "streams": [], "mjpeg_urls": [],
        }

        # Stage 1: port scan
        for port in _CAMERA_PORTS:
            if self._get("stop"):
                return None
            if self._tcp_open(ip, port):
                cam["open_ports"].append(port)

        if not cam["open_ports"]:
            return None

        web_port = next(
            (p for p in [80, 8080, 8081, 8088, 443, 8443] if p in cam["open_ports"]),
            None,
        )

        if web_port:
            scheme = "https" if web_port in (443, 8443) else "http"
            base_url = f"{scheme}://{ip}:{web_port}"

            # Stage 2+3: HTTP heuristics + brand fingerprint
            code, _, body = self._http_get(base_url)
            if code > 0:
                combined = body.lower()
                for brand, sigs in _BRAND_SIGS.items():
                    if any(sig.lower() in combined for sig in sigs):
                        cam["brand"] = brand
                        break

                # Stage 4: login discovery
                for lpath in ["/", "/login", "/admin", "/cgi-bin/"]:
                    if self._get("stop"):
                        return None
                    lcode, _, _ = self._http_get(f"{base_url}{lpath}", timeout=2)
                    if lcode in (200, 401, 403):
                        cam["login_url"] = f"{base_url}{lpath}"
                        break

                # Stage 5: default credentials
                if cam["login_url"] and code in (401, 403):
                    for user, passwd in _DEFAULT_CREDS:
                        if self._get("stop"):
                            return None
                        auth = (user, passwd)
                        ccode, _, _ = self._http_get(cam["login_url"], timeout=2, auth=auth)
                        if ccode == 200:
                            cam["creds"] = (user, passwd)
                            break

                # Stage 6a: MJPEG detection
                for mjpath in _MJPEG_PATHS:
                    if self._get("stop"):
                        return None
                    mjpeg_auth: tuple[str, str] | None = cam["creds"] if cam["creds"] else None
                    mcode, mhdrs, mbody = self._http_get(
                        f"{base_url}{mjpath}", timeout=2, auth=mjpeg_auth)
                    if mcode == 200:
                        ct = str(mhdrs.get("Content-Type", "") or "")
                        if any(x in ct for x in ("image", "multipart", "jpeg")):
                            cam["mjpeg_urls"].append(f"{base_url}{mjpath}")

        # Stage 6b: RTSP detection
        rtsp_port = (554 if 554 in cam["open_ports"]
                     else 8554 if 8554 in cam["open_ports"] else None)
        if rtsp_port:
            for rpath in _RTSP_PATHS:
                if self._get("stop"):
                    return None
                if self._rtsp_describe(ip, rtsp_port, rpath):
                    cam["streams"].append(f"rtsp://{ip}:{rtsp_port}{rpath}")

        return cam

    # ------------------------------------------------------------------
    # Loot saving
    # ------------------------------------------------------------------

    def _save_loot(self) -> None:
        if self._ctx is None:
            return
        with self._lock:
            cameras = list(self._cameras)
        if not cameras:
            return
        import json as _json
        try:
            self._ctx.hal.storage_set(
                self._ctx, self.id, "last_scan",
                _json.dumps(cameras, default=str),
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Key handling
    # ------------------------------------------------------------------

    def on_key(self, ctx: "FlintContext", key: str) -> None:
        if key in ("OK", "TAB"):
            if not self._scanning:
                self._stop = False
                threading.Thread(target=self._worker, daemon=True).start()
        elif key == "KEY1":
            with self._lock:
                self._mode_idx = (self._mode_idx + 1) % len(_MODES)
        elif key == "UP":
            with self._lock:
                self._scroll = max(0, self._scroll - 1)
        elif key == "DOWN":
            with self._lock:
                cams = len(self._cameras)
                self._scroll = min(max(0, cams - 1), self._scroll + 1)
        elif key == "BACK":
            self._stop = True

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme
        theme or Theme()
        w, h = img.width, img.height

        font_sm = load_font("sm")
        font_xs = load_font("xs")

        # Background
        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        with self._lock:
            mode = _MODES[self._mode_idx]
            scanning = self._scanning
            status = self._status
            stats = dict(self._stats)
            cameras = list(self._cameras)
            scroll = self._scroll

        title = f"CCTV  [{mode}]"
        draw.text((_PAD_X, 4), title, font=font_sm, fill=TEXT_PRIMARY)

        # Scanning indicator dot
        dot_color = WARNING if scanning else TEXT_MUTED
        dot_x = w - 10
        draw.ellipse([(dot_x, 5), (dot_x + 7, 12)], fill=dot_color)

        # Separator
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        # Reserve footer
        content_bottom = h - HINT_H - _PAD_Y
        content_top = _HEADER_H + _PAD_Y

        # Stats row (4 numbers, compact single line)
        stats_y = content_top + 2
        stats_items = [
            (stats["scanned"], "scn"),
            (stats["cameras"], "cam"),
            (stats["streams"], "str"),
            (stats["creds"], "crd"),
        ]
        col_w = (w - 2 * _PAD_X) // 4
        for i, (val, label) in enumerate(stats_items):
            x = _PAD_X + i * col_w
            val_color = CYAN_500 if val > 0 else TEXT_MUTED
            draw.text((x, stats_y), str(val), font=font_sm, fill=val_color)
            draw.text((x, stats_y + 11), label, font=font_xs, fill=TEXT_MUTED)

        # Divider below stats
        divider_y = stats_y + 22
        draw.line([(0, divider_y), (w, divider_y)], fill=STONE_700)

        list_top = divider_y + 2
        list_bottom = content_bottom - 12
        visible_rows = max(1, (list_bottom - list_top) // _ROW_H)

        if not cameras:
            # Empty state
            msg = status if scanning else "OK=Scan  KEY1=Mode"
            draw.text((_PAD_X, list_top + 8), msg[:38], font=font_xs, fill=TEXT_SECONDARY)
        else:
            # Camera list rows
            for i in range(scroll, min(scroll + visible_rows, len(cameras))):
                cam = cameras[i]
                row_y = list_top + (i - scroll) * _ROW_H
                if row_y + _ROW_H > list_bottom:
                    break

                # Highlight selected row
                is_selected = (i == scroll)
                if is_selected:
                    draw.rectangle(
                        [(0, row_y), (w, row_y + _ROW_H - 1)], fill=STONE_800
                    )

                ip_short = cam["ip"]
                brand = cam["brand"][:8]
                port_count = len(cam["open_ports"])
                stream_count = len(cam["streams"]) + len(cam["mjpeg_urls"])
                cred_mark = "*" if cam["creds"] else ""

                row_text = f"{ip_short}  {brand}{cred_mark}"
                side_text = f"p:{port_count} s:{stream_count}"

                fg = CYAN_500 if is_selected else TEXT_PRIMARY
                draw.text((_PAD_X, row_y + 2), row_text[:28], font=font_xs, fill=fg)
                draw.text((w - 50, row_y + 2), side_text, font=font_xs, fill=TEXT_MUTED)

        # Status line
        status_y = list_bottom + 2
        draw.text((_PAD_X, status_y), status[:42], font=font_xs, fill=TEXT_SECONDARY)

        # Footer key hints
        render_key_hints(
            draw, img,
            hints=[("OK", "Scan"), ("KEY1", "Mode"), ("↑↓", "Scroll"), ("BACK", "Exit")],
        )
