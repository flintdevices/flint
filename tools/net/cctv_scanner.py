"""CCTV / IP Camera Scanner

Scans the local network for IP cameras via TCP port probing, HTTP fingerprinting,
brand detection, default-credential testing, and RTSP/MJPEG stream detection.
"""
from __future__ import annotations

import base64
import json
import re
import socket
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    VOID, STONE_700,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    CYAN_500, WARNING, SUCCESS,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import HEADER_H
from flint.ui.widgets import StatCard, StatsGrid, ScrollableTable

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

_CAMERA_PORTS = [80, 443, 554, 8080, 8081, 8082, 8083, 8088, 8090, 8443, 8554]


def _skip_ip(ip: str) -> bool:
    """Return True for IPs that should never be scanned (broadcast, link-local)."""
    return (ip.endswith(".255") or ip.endswith(".0")
            or ip.startswith("169.254."))
_MODES = ["LAN", "Single"]

_VIEW_STATS   = 0
_VIEW_CAMERAS = 1

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 4
_ROW_H = 14


@flint_tool
class CctvScannerTool:
    id = "cctv_scanner"
    name = "CCTV Scanner"
    category = "Network"
    icon = ""

    _MODES = _MODES

    def __init__(self) -> None:
        self._scanning = False
        self._stop = False
        self._cameras: list[dict] = []
        self._stats = {"scanned": 0, "cameras": 0, "streams": 0, "creds": 0}
        self._status = "Idle"
        self._mode_idx = 0
        self._view = _VIEW_STATS
        self._scroll = 0
        self._lock = threading.Lock()
        self._ctx: "FlintContext | None" = None

    def init(self, ctx: "FlintContext") -> None:
        self._ctx = ctx
        self._set(stop=False)

    def deinit(self, ctx: "FlintContext") -> None:
        self._set(stop=True)

    # ------------------------------------------------------------------
    # Worker (all blocking I/O here)
    # ------------------------------------------------------------------

    def _worker(self) -> None:
        self._set(scanning=True, stop=False, cameras=[], scroll=0,
                  stats={"scanned": 0, "cameras": 0, "streams": 0, "creds": 0},
                  status="Starting...")
        try:
            mode = _MODES[self._mode_idx]
            if mode == "LAN":
                targets = self._arp_hosts()
                self._set(status=f"LAN: {len(targets)} hosts")
            else:
                targets = self._gateway_hosts()
                self._set(status=f"Single: {targets[0] if targets else 'none'}")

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
            self._set(status=f"Done: {cams} cams, {streams} streams")
        except Exception as exc:
            self._set(status=f"Error: {exc}")
        finally:
            self._set(scanning=False)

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
            headers: dict[str, str] = {}
            if "\r\n\r\n" in text:
                header_block = text.split("\r\n\r\n", 1)[0]
                for line in header_block.splitlines()[1:]:
                    if ":" in line:
                        k, _, v = line.partition(":")
                        headers[k.strip()] = v.strip()
            body = text[text.find("\r\n\r\n") + 4:] if "\r\n\r\n" in text else text
            return code, headers, body[:2000]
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

    def _gateway_hosts(self) -> list[str]:
        """Return the default gateway IP as a single-element list, falling back to 192.168.1.1."""
        if self._ctx is None:
            return ["192.168.1.1"]
        try:
            _, out = self._ctx.hal.sys_exec(["ip", "route", "show", "default"])
            m = re.search(r"via\s+(\d+\.\d+\.\d+\.\d+)", out)
            if m:
                return [m.group(1)]
        except Exception:
            pass
        return ["192.168.1.1"]

    def _ping_sweep(self, subnet: str) -> None:
        """Send ICMP echo to all .1–.254 hosts in subnet to populate ARP cache."""
        parts = subnet.rsplit(".", 1)
        if len(parts) != 2:
            return
        prefix = parts[0]

        def _ping(ip: str) -> None:
            if self._ctx is None or self._get("stop"):
                return
            try:
                self._ctx.hal.sys_exec(["ping", "-c", "1", "-W", "1", "-q", ip])
            except Exception:
                pass

        # Cap at 48 threads to avoid exhausting FDs/processes (important on WSL2).
        # Batch sequentially so the overall deadline stays bounded and the stop
        # flag is checked between batches.
        _BATCH = 48
        ips = [f"{prefix}.{i}" for i in range(1, 255)]
        deadline = time.monotonic() + 8.0
        for batch_start in range(0, len(ips), _BATCH):
            if self._get("stop") or time.monotonic() > deadline:
                break
            batch = ips[batch_start:batch_start + _BATCH]
            threads = [threading.Thread(target=_ping, args=(ip,), daemon=True)
                       for ip in batch]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=2.0)

    def _local_subnet(self) -> str | None:
        """Return the local subnet prefix (e.g. '192.168.68') from the default route interface."""
        if self._ctx is None:
            return None
        try:
            _, out = self._ctx.hal.sys_exec(["ip", "route", "show", "default"])
            m = re.search(r"dev\s+(\S+)", out)
            if not m:
                return None
            iface = m.group(1)
            _, addr_out = self._ctx.hal.sys_exec(["ip", "-4", "addr", "show", iface])
            m2 = re.search(r"inet\s+(\d+\.\d+\.\d+)\.\d+/", addr_out)
            if m2:
                return m2.group(1)
        except Exception:
            pass
        return None

    def _arp_hosts(self) -> list[str]:
        hosts: set[str] = set()
        if self._ctx is None:
            return []

        subnet = self._local_subnet()
        if subnet:
            self._set(status=f"Ping sweep {subnet}.0/24…")
            self._ping_sweep(subnet)

        try:
            _, out = self._ctx.hal.sys_exec(["ip", "neigh", "show"])
            for line in out.splitlines():
                parts = line.split()
                if parts and re.match(r"\d+\.\d+\.\d+\.\d+", parts[0]):
                    ip = parts[0]
                    if not _skip_ip(ip):
                        hosts.add(ip)
        except Exception:
            pass
        try:
            _, out = self._ctx.hal.sys_exec(["arp", "-an"])
            for line in out.splitlines():
                m = re.search(r"\((\d+\.\d+\.\d+\.\d+)\)", line)
                if m:
                    ip = m.group(1)
                    if not _skip_ip(ip):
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
                lcode = 0
                for lpath in ["/", "/login", "/admin", "/cgi-bin/"]:
                    if self._get("stop"):
                        return None
                    lcode, _, _ = self._http_get(f"{base_url}{lpath}", timeout=2)
                    if lcode in (200, 401, 403):
                        cam["login_url"] = f"{base_url}{lpath}"
                        break

                # Stage 5: default credentials.
                # Test Basic-Auth creds on 401/403; for 200 responses also try,
                # because form-based auth (Hikvision, Dahua) serves a 200 login
                # page but still honours Authorization headers on API endpoints.
                if cam["login_url"] and lcode in (200, 401, 403):
                    for user, passwd in _DEFAULT_CREDS:
                        if self._get("stop"):
                            return None
                        auth = (user, passwd)
                        ccode, _, cbody = self._http_get(
                            cam["login_url"], timeout=2, auth=auth)
                        # Accept auth if server responded 200 with non-login body,
                        # or if it accepted Basic-Auth (401→200 transition).
                        if ccode == 200 and lcode in (401, 403):
                            cam["creds"] = (user, passwd)
                            break
                        if ccode == 200 and lcode == 200:
                            # Heuristic: login page body shrinks or loses "login"
                            # keywords when authenticated — not reliable enough to
                            # auto-confirm, so record as candidate only.
                            low = cbody.lower()
                            if not any(k in low for k in ("login", "password", "senha", "sign in")):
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
                        ct = mhdrs.get("Content-Type", "").lower()
                        body_sig = mbody[:64].lower()
                        if (any(x in ct for x in ("image", "multipart", "jpeg"))
                                or any(x in body_sig for x in (b"\xff\xd8".decode("latin-1"), "boundary="))):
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
        try:
            self._ctx.hal.storage_set(
                self._ctx, self.id, "last_scan",
                json.dumps(cameras, default=str),
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Key handling
    # ------------------------------------------------------------------

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        if key == "LEFT":
            self._set(view=_VIEW_STATS, scroll=0)
        elif key == "RIGHT":
            self._set(view=_VIEW_CAMERAS, scroll=0)
        elif key == "OK":
            if not self._get("scanning"):
                self._set(stop=False)
                threading.Thread(target=self._worker, daemon=True).start()
        elif key in ("KEY1", "TAB"):
            if self._get("view") == _VIEW_STATS:
                with self._lock:
                    self._mode_idx = (self._mode_idx + 1) % len(_MODES)
        elif key == "UP":
            with self._lock:
                self._scroll = max(0, self._scroll - 1)
        elif key == "DOWN":
            with self._lock:
                if self._view == _VIEW_CAMERAS:
                    cams = len(self._cameras)
                    self._scroll = min(max(0, cams - 1), self._scroll + 1)
        elif key == "BACK":
            self._set(stop=True)
            return "BACK"
        return None

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        with self._lock:
            mode     = _MODES[self._mode_idx]
            scanning = self._scanning
            status   = self._status
            stats    = dict(self._stats)
            cameras  = list(self._cameras)
            scroll   = self._scroll
            view     = self._view

        draw.rectangle([(0, 0), (img.width, img.height)], fill=VOID)

        if view == _VIEW_STATS:
            self._render_stats(draw, img, mode, scanning, status, stats, cameras)
        else:
            self._render_cameras(draw, img, cameras, scroll)

    def _render_stats(
        self,
        draw: ScaledDraw,
        img: Image.Image,
        mode: str,
        scanning: bool,
        status: str,
        stats: dict,
        cameras: list[dict],
    ) -> None:
        w, h = img.width, img.height
        font_xs = load_font("xs")

        content_top = _HEADER_H + _PAD_Y
        footer_y    = h - HINT_H

        # Mode badge + scanning dot
        dot_color = WARNING if scanning else TEXT_MUTED
        dot_x = w - _PAD_X - 7
        draw.ellipse(
            [(dot_x, content_top + 1), (dot_x + 7, content_top + 8)],
            fill=dot_color,
        )
        draw.text((_PAD_X, content_top), f"[{mode}]", font=font_xs, fill=TEXT_SECONDARY)
        content_top += _ROW_H

        # Stats grid
        _GRID_H = 80
        grid = StatsGrid(cards=[
            StatCard(label="SCN",  value=str(stats["scanned"]),
                     color=CYAN_500 if stats["scanned"] > 0 else TEXT_MUTED),
            StatCard(label="CAM",  value=str(stats["cameras"]),
                     color=CYAN_500 if stats["cameras"] > 0 else TEXT_MUTED),
            StatCard(label="STR",  value=str(stats["streams"]),
                     color=CYAN_500 if stats["streams"] > 0 else TEXT_MUTED),
            StatCard(label="CRED", value=str(stats["creds"]),
                     color=SUCCESS  if stats["creds"]   > 0 else TEXT_MUTED),
        ])
        grid.render(draw, img, (_PAD_X, content_top, w - _PAD_X * 2, _GRID_H))

        divider_y = content_top + _GRID_H + 4
        draw.line([(0, divider_y), (w, divider_y)], fill=STONE_700)

        # Mini camera list (3 rows max) as a preview
        list_top   = divider_y + _PAD_Y
        status_y   = footer_y - _ROW_H
        list_bottom = status_y - _PAD_Y
        max_preview = max(0, (list_bottom - list_top) // _ROW_H)

        if cameras:
            for i, cam in enumerate(cameras[:max_preview]):
                cred_mark = "*" if cam["creds"] else ""
                label = f"{cam['ip']}  {cam['brand'][:8]}{cred_mark}"
                draw.text((_PAD_X, list_top + i * _ROW_H), label,
                          font=font_xs, fill=TEXT_SECONDARY)
            if len(cameras) > max_preview:
                draw.text(
                    (_PAD_X, list_top + max_preview * _ROW_H),
                    f"+{len(cameras) - max_preview} more  ▶",
                    font=font_xs, fill=TEXT_MUTED,
                )
        else:
            draw.text((_PAD_X, list_top), "No cameras found yet",
                      font=font_xs, fill=TEXT_MUTED)

        draw.text((_PAD_X, status_y), status[:42], font=font_xs, fill=TEXT_SECONDARY)

        render_key_hints(
            draw, img,
            hints=[("OK", "Scan"), ("TAB", "Mode"), ("▶", "List"), ("BACK", "Exit")],
        )

    def _render_cameras(
        self,
        draw: ScaledDraw,
        img: Image.Image,
        cameras: list[dict],
        scroll: int,
    ) -> None:
        w, h = img.width, img.height
        font_xs = load_font("xs")

        content_top = _HEADER_H + _PAD_Y
        footer_y    = h - HINT_H

        # Page title
        count_label = f"Cameras ({len(cameras)})"
        draw.text((_PAD_X, content_top), count_label, font=font_xs, fill=TEXT_PRIMARY)
        content_top += _ROW_H

        draw.line([(0, content_top), (w, content_top)], fill=STONE_700)
        content_top += _PAD_Y

        if cameras:
            table_rows = [
                [
                    cam["ip"],
                    cam["brand"][:8] + ("*" if cam["creds"] else ""),
                    f"p:{len(cam['open_ports'])} s:{len(cam['streams']) + len(cam['mjpeg_urls'])}",
                ]
                for cam in cameras
            ]
            table = ScrollableTable(
                columns=["IP", "BRAND", "INFO"],
                col_widths=[100, 110, 80],
                rows=table_rows,
                scroll_offset=scroll,
                highlight_last=False,
            )
            table.render(draw, img, (0, content_top, w, footer_y - content_top))
        else:
            draw.text((_PAD_X, content_top), "No cameras found yet",
                      font=font_xs, fill=TEXT_MUTED)

        render_key_hints(
            draw, img,
            hints=[("▲▼", "Scroll"), ("◀", "Stats"), ("BACK", "Exit")],
        )
