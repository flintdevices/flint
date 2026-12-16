"""CCTV / IP Camera Scanner

Scans the local network for IP cameras via TCP port probing, HTTP fingerprinting,
brand detection, default-credential testing, and RTSP/MJPEG stream detection.
"""
from __future__ import annotations

import base64
import json
import re
import socket
import ssl
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from flint.config import DISPLAY_HEIGHT, DISPLAY_WIDTH
from flint.display.image_utils import jpeg_to_rgb
from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.config import _default_font
from flint.display.theme import (
    WARNING, SUCCESS,
)
from flint.ui.theme import Theme
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints, HINT_H
from pixie.keys import KEY1, KEY2
from flint.ui.primitives import HEADER_H
from pixie.screens.param_screen import ParamDef
from pixie.widgets import StatCard, StatsGrid, ROW_H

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


_MODES = [N_("LAN"), N_("Single")]

_VIEW_STATS   = 0
_VIEW_CAMERAS = 1
_VIEW_DETAIL  = 2
_VIEW_STREAM  = 3

# Live stream: target frame interval (~10 FPS)
_STREAM_FRAME_INTERVAL = 0.1
# Live stream: drop the read buffer if it grows past this (runaway guard)
_STREAM_BUF_LIMIT = 4_000_000

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 4
_ROW_H = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height

# Camera list: max visible data rows (after column-header row)
_CAMERA_LIST_MAX_ROWS = 7
# Detail view: max visible label/value lines
_DETAIL_MAX_ROWS = 9
# Detail view: label column width in px
_DETAIL_LABEL_W = 44


@flint_tool
class CctvScannerTool:
    id = "cctv_scanner"
    name = N_("CCTV Scanner")
    category = N_("Network")
    icon = ""
    help_text = N_("""\
Discovers IP cameras on the local network and attempts default credentials.

# Controls
OK / 4  Scan / stop; select camera
5       Switch scan mode (LAN / Single)
▲▼      Navigate camera list
▶       Camera list view
ESC     Exit / go back
""")

    _MODES = _MODES

    cli_params: list[ParamDef] = [
        ParamDef(key="mode", label=N_("Mode"), type="enum", default=_MODES[0], choices=_MODES),
    ]

    def __init__(self) -> None:
        self._scanning = False
        self._stop = False
        self._cameras: list[dict] = []
        self._stats = {"scanned": 0, "cameras": 0, "streams": 0, "creds": 0}
        self._status = "Idle"
        self._mode_idx = 0
        self._view = _VIEW_STATS
        self._scroll = 0
        self._selected_idx = 0
        self._detail_scroll = 0
        self._streaming = False
        self._stream_stop = False
        self._stream_status = "Connecting..."
        self._frame: Any = None  # PIL Image when set; Any avoids PIL import (draw-guard)
        self._lock = threading.Lock()
        self._ctx: "FlintContext | None" = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        self._ctx = ctx
        if self._get("scanning"):
            emit({"type": "line", "text": "cctv scanner is already running"})
            return

        mode = str(args.get("mode", _MODES[0]))
        mode_idx = _MODES.index(mode) if mode in _MODES else 0

        with self._lock:
            if self._scanning:
                emit({"type": "line", "text": "cctv scanner is already running"})
                return
            self._mode_idx = mode_idx
            self._scanning = True
            self._stop = False
        threading.Thread(target=self._worker, daemon=True).start()
        emit({"type": "line", "text": f"scan starting: mode={_MODES[mode_idx]}"})

        reported = 0
        while self._get("scanning") and not should_stop():
            with self._lock:
                cameras = list(self._cameras)
            for cam in cameras[reported:]:
                emit({"type": "line",
                      "text": f"camera found: {cam['ip']} brand={cam['brand']}"})
            reported = len(cameras)
            time.sleep(0.5)

        if self._get("scanning"):
            self._set(stop=True)

        with self._lock:
            cameras = list(self._cameras)
            stats = dict(self._stats)
        emit({"type": "result", "data": {"cameras": cameras, "stats": stats}})

    def init(self, ctx: "FlintContext") -> None:
        self._ctx = ctx
        self._set(
            stop=False,
            selected_idx=0,
            detail_scroll=0,
            status=tr("Idle"),
            stream_status=tr("Connecting..."),
        )

    def deinit(self, ctx: "FlintContext") -> None:
        self._set(stop=True, stream_stop=True)

    # ------------------------------------------------------------------
    # Worker (all blocking I/O here)
    # ------------------------------------------------------------------

    def _worker(self) -> None:
        self._set(stop=False, cameras=[], scroll=0, selected_idx=0,
                  stats={"scanned": 0, "cameras": 0, "streams": 0, "creds": 0},
                  status=tr("Starting..."))
        try:
            mode = _MODES[self._mode_idx]
            if mode == "LAN":
                targets = self._arp_hosts()
                self._set(status=tr("LAN: {count} hosts").format(count=len(targets)))
            else:
                targets = self._gateway_hosts()
                self._set(status=tr("Single: {target}").format(
                    target=targets[0] if targets else tr("none")
                ))

            total = len(targets)
            cams = 0
            streams = 0
            creds_found = 0

            for idx, ip in enumerate(targets):
                if self._get("stop"):
                    break
                self._set(status=tr("{current}/{total}: {ip}").format(
                    current=idx + 1, total=total, ip=ip
                ))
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
            self._set(status=tr("Done: {cameras} cams, {streams} streams").format(
                cameras=cams, streams=streams
            ))
        except Exception as exc:
            self._set(status=tr("Error: {error}").format(error=exc))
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
    # Live MJPEG stream worker (blocking I/O, decodes frames in background)
    # ------------------------------------------------------------------

    def _stream_worker(self, url: str, creds: tuple[str, str] | None) -> None:
        self._set(frame=None, stream_status=tr("Connecting..."))
        raw: socket.socket | None = None
        try:
            m = re.match(r"(https?)://([^/:]+)(?::(\d+))?(/[^?#]*)?$", url)
            if not m:
                self._set(stream_status=tr("Bad URL"))
                return
            scheme = m.group(1)
            host   = m.group(2)
            port   = int(m.group(3)) if m.group(3) else (443 if scheme == "https" else 80)
            path   = m.group(4) or "/"

            raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            raw.settimeout(5.0)
            raw.connect((host, port))
            if scheme == "https":
                tls_ctx = ssl.create_default_context()
                tls_ctx.check_hostname = False
                tls_ctx.verify_mode = ssl.CERT_NONE
                sock: socket.socket = tls_ctx.wrap_socket(raw, server_hostname=host)  # type: ignore[assignment]
            else:
                sock = raw

            auth_hdr = ""
            if creds:
                cred = base64.b64encode(f"{creds[0]}:{creds[1]}".encode()).decode()
                auth_hdr = f"Authorization: Basic {cred}\r\n"
            req = (f"GET {path} HTTP/1.0\r\nHost: {host}\r\n"
                   f"{auth_hdr}Connection: close\r\n\r\n")
            sock.sendall(req.encode())

            # Drain the HTTP response headers; keep whatever body bytes followed.
            buf = b""
            while b"\r\n\r\n" not in buf:
                if self._get("stream_stop"):
                    return
                chunk = sock.recv(4096)
                if not chunk:
                    self._set(stream_status=tr("No data"))
                    return
                buf += chunk
            buf = buf.split(b"\r\n\r\n", 1)[1]

            # MJPEG is a multipart stream of concatenated JPEGs. Rather than
            # parse boundaries, slice on JPEG SOI (FFD8) / EOI (FFD9) markers,
            # which works across every multipart flavour cameras emit.
            last = 0.0
            while not self._get("stream_stop"):
                soi = buf.find(b"\xff\xd8")
                eoi = buf.find(b"\xff\xd9", soi + 2) if soi != -1 else -1
                if soi != -1 and eoi != -1:
                    jpg = buf[soi:eoi + 2]
                    buf = buf[eoi + 2:]
                    now = time.monotonic()
                    if now - last >= _STREAM_FRAME_INTERVAL:
                        last = now
                        self._decode_frame(jpg)
                    continue
                if len(buf) > _STREAM_BUF_LIMIT:
                    buf = b""  # garbage / no markers found; reset
                chunk = sock.recv(8192)
                if not chunk:
                    self._set(stream_status=tr("Stream ended"))
                    break
                buf += chunk
        except Exception as exc:
            self._set(stream_status=tr("Error: {error}").format(error=exc))
        finally:
            if raw is not None:
                raw.close()
            self._set(streaming=False)

    def _decode_frame(self, jpg: bytes) -> None:
        """Decode one JPEG, fit it to the display, and store it as current frame."""
        try:
            frame = jpeg_to_rgb(jpg).resize((DISPLAY_WIDTH, DISPLAY_HEIGHT))
            self._set(frame=frame, stream_status="")
        except Exception:
            pass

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
        """HTTP(S) GET via socket. Returns (status_code, headers, body[:2000])."""
        m = re.match(r"(https?)://([^/:]+)(?::(\d+))?(/[^?#]*)?$", url)
        if not m:
            return 0, {}, ""
        scheme = m.group(1)
        host   = m.group(2)
        port   = int(m.group(3)) if m.group(3) else (443 if scheme == "https" else 80)
        path   = m.group(4) or "/"

        raw: socket.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw.settimeout(timeout)
        try:
            raw.connect((host, port))
            if scheme == "https":
                tls_ctx = ssl.create_default_context()
                tls_ctx.check_hostname = False
                tls_ctx.verify_mode = ssl.CERT_NONE
                sock: socket.socket = tls_ctx.wrap_socket(raw, server_hostname=host)  # type: ignore[assignment]
            else:
                sock = raw
            auth_hdr = ""
            if auth:
                cred = base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
                auth_hdr = f"Authorization: Basic {cred}\r\n"
            req = (f"GET {path} HTTP/1.0\r\nHost: {host}\r\n"
                   f"{auth_hdr}Connection: close\r\n\r\n")
            sock.sendall(req.encode())
            data = b""
            while len(data) < 8192:
                chunk = sock.recv(4096)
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
            raw.close()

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
            self._set(status=tr("Ping sweep {subnet}.0/24…").format(subnet=subnet))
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

            # Stage 2+3: HTTP heuristics + brand fingerprint (body AND headers)
            code, hdrs, body = self._http_get(base_url)
            if code > 0:
                combined = (
                    body + " " + " ".join(f"{k}: {v}" for k, v in hdrs.items())
                ).lower()
                for brand, sigs in _BRAND_SIGS.items():
                    if any(sig.lower() in combined for sig in sigs):
                        cam["brand"] = brand
                        break

                # Stage 4: login discovery — save unauthenticated body for cred check
                lcode = 0
                unauth_body = ""
                for lpath in ["/", "/login", "/admin", "/cgi-bin/"]:
                    if self._get("stop"):
                        return None
                    lcode, _, lbody = self._http_get(f"{base_url}{lpath}", timeout=2)
                    if lcode in (200, 401, 403):
                        cam["login_url"] = f"{base_url}{lpath}"
                        unauth_body = lbody
                        break

                # Stage 5: default credentials.
                # For 401/403: accept if authenticated response is 200.
                # For 200: accept only if body changed AND loses login keywords
                # (avoids false-positives on JS SPAs that serve 200 regardless).
                if cam["login_url"] and lcode in (200, 401, 403):
                    for user, passwd in _DEFAULT_CREDS:
                        if self._get("stop"):
                            return None
                        auth = (user, passwd)
                        ccode, _, cbody = self._http_get(
                            cam["login_url"], timeout=2, auth=auth)
                        if ccode == 200 and lcode in (401, 403):
                            cam["creds"] = (user, passwd)
                            break
                        if ccode == 200 and lcode == 200 and cbody != unauth_body:
                            low = cbody.lower()
                            if not any(k in low for k in
                                       ("login", "password", "senha", "sign in")):
                                cam["creds"] = (user, passwd)
                                break

                # Stage 6a: MJPEG detection
                for mjpath in _MJPEG_PATHS:
                    if self._get("stop"):
                        return None
                    mjpeg_auth: tuple[str, str] | None = cam["creds"]
                    mcode, mhdrs, mbody = self._http_get(
                        f"{base_url}{mjpath}", timeout=2, auth=mjpeg_auth)
                    if mcode == 200:
                        ct = mhdrs.get("Content-Type", "").lower()
                        body_sig = mbody[:64].lower()
                        if (any(x in ct for x in ("image", "multipart", "jpeg", "mjpeg"))
                                or "boundary=" in body_sig):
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
    # Detail view helper
    # ------------------------------------------------------------------

    def _build_detail_lines(self, cam: dict) -> list[tuple[str, str]]:
        """Return (label, value) pairs for the per-camera detail screen."""
        lines: list[tuple[str, str]] = []
        lines.append(("Brand", cam["brand"]))
        if cam["open_ports"]:
            lines.append(("Ports", ", ".join(str(p) for p in cam["open_ports"])))
        if cam["login_url"]:
            lines.append(("Login", cam["login_url"]))
        if cam["creds"]:
            user, passwd = cam["creds"]
            lines.append(("User", user))
            lines.append(("Pass", passwd))
        else:
            lines.append(("Creds", tr("none")))
        if cam["streams"]:
            for i, s in enumerate(cam["streams"]):
                lines.append((f"RTSP{i + 1}", s))
        if cam["mjpeg_urls"]:
            for i, s in enumerate(cam["mjpeg_urls"]):
                lines.append((f"MJPG{i + 1}", s))
        if not cam["streams"] and not cam["mjpeg_urls"]:
            lines.append(("Streams", tr("none")))
        return lines

    # ------------------------------------------------------------------
    # Key handling
    # ------------------------------------------------------------------

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        view = self._get("view")
        # Stats view slots (ADR-0022): 4 mirrors OK (Scan/Stop), 5 = Mode.
        if view == _VIEW_STATS and key == KEY1:
            key = "OK"
        elif view == _VIEW_STATS and key == KEY2:
            key = "MODE"

        if key == "LEFT":
            if view == _VIEW_CAMERAS:
                self._set(view=_VIEW_STATS, scroll=0)
            elif view == _VIEW_DETAIL:
                self._set(view=_VIEW_CAMERAS)
        elif key == "RIGHT":
            if view == _VIEW_STATS:
                self._set(view=_VIEW_CAMERAS, scroll=0)
        elif key == "OK":
            if view == _VIEW_STATS:
                if self._get("scanning"):
                    self._set(stop=True)
                else:
                    # Set scanning=True synchronously to prevent double-start on rapid OK
                    with self._lock:
                        if self._scanning:
                            return None
                        self._scanning = True
                        self._stop = False
                    threading.Thread(target=self._worker, daemon=True).start()
            elif view == _VIEW_CAMERAS:
                with self._lock:
                    cameras = self._cameras
                    sel = self._selected_idx
                if cameras and sel < len(cameras):
                    self._set(view=_VIEW_DETAIL, detail_scroll=0)
            elif view == _VIEW_DETAIL:
                with self._lock:
                    cameras = self._cameras
                    sel = self._selected_idx
                cam = cameras[sel] if cameras and sel < len(cameras) else None
                if cam and cam["mjpeg_urls"]:
                    url = cam["mjpeg_urls"][0]
                    creds = cam["creds"]
                    with self._lock:
                        if self._streaming:
                            return None
                        self._streaming = True
                        self._stream_stop = False
                        self._frame = None
                        self._view = _VIEW_STREAM
                    threading.Thread(
                        target=self._stream_worker,
                        args=(url, creds), daemon=True,
                    ).start()
        elif key == "MODE":
            if view == _VIEW_STATS:
                with self._lock:
                    self._mode_idx = (self._mode_idx + 1) % len(_MODES)
        elif key == "UP":
            if view == _VIEW_CAMERAS:
                with self._lock:
                    sel = max(0, self._selected_idx - 1)
                    self._selected_idx = sel
                    if sel < self._scroll:
                        self._scroll = sel
            elif view == _VIEW_DETAIL:
                with self._lock:
                    self._detail_scroll = max(0, self._detail_scroll - 1)
            else:
                with self._lock:
                    self._scroll = max(0, self._scroll - 1)
        elif key == "DOWN":
            if view == _VIEW_CAMERAS:
                with self._lock:
                    cams = len(self._cameras)
                    sel = min(max(0, cams - 1), self._selected_idx + 1)
                    self._selected_idx = sel
                    if sel >= self._scroll + _CAMERA_LIST_MAX_ROWS:
                        self._scroll = sel - _CAMERA_LIST_MAX_ROWS + 1
            elif view == _VIEW_DETAIL:
                with self._lock:
                    self._detail_scroll += 1
            else:
                with self._lock:
                    cams = len(self._cameras)
                    self._scroll = min(max(0, cams - 1), self._scroll + 1)
        elif key == "BACK":
            if view == _VIEW_STREAM:
                self._set(stream_stop=True, view=_VIEW_DETAIL)
                return None
            if view == _VIEW_DETAIL:
                self._set(view=_VIEW_CAMERAS)
                return None
            self._set(stop=True, stream_stop=True)
            return "BACK"
        return None

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        with self._lock:
            mode       = _MODES[self._mode_idx]
            scanning   = self._scanning
            status     = self._status
            stats      = dict(self._stats)
            cameras    = list(self._cameras)
            scroll     = self._scroll
            view       = self._view
            sel_idx    = self._selected_idx
            det_scroll = self._detail_scroll
            frame      = self._frame
            stream_st  = self._stream_status

        c.rectangle([(0, 0), (img.width, img.height)], fill=_t.bg)

        if view == _VIEW_STATS:
            self._render_stats(c, img, _t, mode, scanning, status, stats, cameras)
        elif view == _VIEW_CAMERAS:
            self._render_cameras(c, img, _t, cameras, scroll, sel_idx)
        elif view == _VIEW_STREAM:
            self._render_stream(c, img, _t, frame, stream_st)
        else:  # _VIEW_DETAIL
            cam = cameras[sel_idx] if cameras and sel_idx < len(cameras) else None
            if cam:
                self._render_detail(c, img, _t, cam, det_scroll)
            else:
                self._render_cameras(c, img, _t, cameras, scroll, sel_idx)

    def _render_stats(
        self,
        c: ScaledDraw,
        img,
        _t: Theme,
        mode: str,
        scanning: bool,
        status: str,
        stats: dict,
        cameras: list[dict],
    ) -> None:
        w, h = img.width, img.height
        font_xs = _default_font(_t.font_size_xs)

        content_top = _HEADER_H + _PAD_Y
        footer_y    = h - ACTION_BAR_H - 1  # ADR-0023: this view always draws the action bar

        # Mode badge + scanning dot
        dot_color = WARNING if scanning else _t.muted
        dot_x = w - _PAD_X - 7
        c.ellipse(
            [(dot_x, content_top + 1), (dot_x + 7, content_top + 8)],
            fill=dot_color,
        )
        c.text((_PAD_X, content_top), f"[{tr(mode)}]", font=font_xs, fill=_t.muted)
        content_top += _ROW_H

        # Stats grid
        _GRID_H = 80
        grid = StatsGrid(cards=[
            StatCard(label=tr("SCN"),  value=str(stats["scanned"]),
                     color=_t.accent if stats["scanned"] > 0 else _t.muted),
            StatCard(label=tr("CAM"),  value=str(stats["cameras"]),
                     color=_t.accent if stats["cameras"] > 0 else _t.muted),
            StatCard(label=tr("STR"),  value=str(stats["streams"]),
                     color=_t.accent if stats["streams"] > 0 else _t.muted),
            StatCard(label=tr("CRED"), value=str(stats["creds"]),
                     color=SUCCESS  if stats["creds"]   > 0 else _t.muted),
        ])
        grid.render(c, img, (_PAD_X, content_top, w - _PAD_X * 2, _GRID_H))

        divider_y = content_top + _GRID_H + 4
        c.line([(0, divider_y), (w, divider_y)], fill=_t.muted)

        # Mini camera list (preview, 3 rows max)
        list_top    = divider_y + _PAD_Y
        status_y    = footer_y - _ROW_H
        list_bottom = status_y - _PAD_Y
        max_preview = max(0, (list_bottom - list_top) // _ROW_H)

        # max_preview can be 0 at this display size (ADR-0020: the 12px floor
        # left much less slack here than the old 9px font had) — skip the
        # preview entirely rather than draw it into the status line below;
        # the CAM stat card above and the status line still convey state.
        if max_preview > 0:
            if cameras:
                for i, cam in enumerate(cameras[:max_preview]):
                    cred_mark = "*" if cam["creds"] else ""
                    label = f"{cam['ip']}  {cam['brand'][:8]}{cred_mark}"
                    c.text((_PAD_X, list_top + i * _ROW_H), label,
                              font=font_xs, fill=_t.muted)
                if len(cameras) > max_preview:
                    c.text(
                        (_PAD_X, list_top + max_preview * _ROW_H),
                        f"+{len(cameras) - max_preview} more  ▶",
                        font=font_xs, fill=_t.muted,
                    )
            else:
                c.text((_PAD_X, list_top), tr("No cameras found yet"),
                          font=font_xs, fill=_t.muted)

        c.text((_PAD_X, status_y), status[:42], font=font_xs, fill=_t.muted)

        assert self._ctx is not None
        render_action_bar(
            c, img, [tr("Stop") if scanning else tr("Scan"), tr("Mode")],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )  # keys 4, 5

    def _render_cameras(
        self,
        c: ScaledDraw,
        img,
        _t: Theme,
        cameras: list[dict],
        scroll: int,
        selected_idx: int,
    ) -> None:
        w, h = img.width, img.height
        font_xs = _default_font(_t.font_size_xs)

        content_top = _HEADER_H + _PAD_Y
        footer_y    = h - HINT_H

        # Page title
        c.text((_PAD_X, content_top), tr("Cameras ({count})").format(count=len(cameras)),
                  font=font_xs, fill=_t.fg)
        content_top += _ROW_H
        c.line([(0, content_top), (w, content_top)], fill=_t.muted)
        content_top += _PAD_Y

        if cameras:
            # Column header row
            c.rectangle([(0, content_top), (w, content_top + _ROW_H - 1)],
                           fill=_t.status_bg)
            c.text((_PAD_X,       content_top + 2), tr("IP"),    font=font_xs, fill=_t.muted)
            c.text((_PAD_X + 100, content_top + 2), tr("BRAND"), font=font_xs, fill=_t.muted)
            c.text((_PAD_X + 210, content_top + 2), tr("INFO"),  font=font_xs, fill=_t.muted)
            content_top += _ROW_H

            max_rows = (footer_y - content_top) // _ROW_H
            visible  = cameras[scroll: scroll + max_rows]

            for i, cam in enumerate(visible):
                abs_idx     = scroll + i
                ry          = content_top + i * _ROW_H
                is_selected = abs_idx == selected_idx
                bg = _t.accent if is_selected else (_t.status_bg if i % 2 == 0 else _t.bg)
                c.rectangle([(0, ry), (w - 1, ry + _ROW_H - 1)], fill=bg)
                tc = _t.accent if is_selected else _t.muted
                cred_mark = "*" if cam["creds"] else ""
                info = (f"p:{len(cam['open_ports'])} "
                        f"s:{len(cam['streams']) + len(cam['mjpeg_urls'])}")
                c.text((_PAD_X,       ry + 2), cam["ip"][:15],              font=font_xs, fill=tc)
                c.text((_PAD_X + 100, ry + 2), cam["brand"][:8] + cred_mark, font=font_xs, fill=tc)
                c.text((_PAD_X + 210, ry + 2), info,                         font=font_xs, fill=tc)
        else:
            c.text((_PAD_X, content_top), tr("No cameras found yet"),
                      font=font_xs, fill=_t.muted)

        render_key_hints(
            c, img,
            hints=[
                ("OK", tr("Detail")),
                ("▲▼", tr("Move")),
                ("◀", tr("Stats")),
                ("ESC", tr("Exit")),
            ],
            text_color=_t.muted,
        )

    def _render_detail(
        self,
        c: ScaledDraw,
        img,
        _t: Theme,
        cam: dict,
        scroll: int,
    ) -> None:
        w, h = img.width, img.height
        font_xs = _default_font(_t.font_size_xs)
        font_sm = _default_font(_t.font_size_sm)

        content_top = _HEADER_H + _PAD_Y
        footer_y    = h - HINT_H

        # Header bar: IP on left, brand on right
        c.rectangle([(0, 0), (w, _HEADER_H - 1)], fill=_t.status_bg)
        c.text((_PAD_X, 4), cam["ip"], font=font_sm, fill=_t.accent)
        brand_str = cam["brand"].upper()[:10]
        try:
            brand_w = int(c.textlength(brand_str, font=font_sm))
        except Exception:
            brand_w = len(brand_str) * 6
        brand_x = w - _PAD_X - brand_w
        c.text((brand_x, 4), brand_str, font=font_sm, fill=_t.muted)
        c.line([(0, _HEADER_H), (w, _HEADER_H)], fill=_t.muted)

        lines      = self._build_detail_lines(cam)
        max_visible = (footer_y - content_top) // _ROW_H
        max_scroll  = max(0, len(lines) - max_visible)
        scroll      = min(scroll, max_scroll)
        visible     = lines[scroll: scroll + max_visible]

        try:
            char_w = c.textlength("M", font=font_xs) or 6
        except Exception:
            char_w = 6
        avail_chars = int((w - _DETAIL_LABEL_W - _PAD_X) // char_w)

        for i, (label, value) in enumerate(visible):
            ry = content_top + i * _ROW_H
            bg = _t.status_bg if i % 2 == 0 else _t.bg
            c.rectangle([(0, ry), (w, ry + _ROW_H - 1)], fill=bg)

            # Highlight credential rows
            is_cred = label in ("User", "Pass")
            val_color = SUCCESS if is_cred else _t.fg

            c.text((_PAD_X,         ry + 2), tr(label).upper()[:5], font=font_xs, fill=_t.muted)
            c.text((_DETAIL_LABEL_W, ry + 2), value[:avail_chars], font=font_xs, fill=val_color)

        # Scrollbar
        if len(lines) > max_visible:
            total_h = footer_y - content_top
            bar_h   = max(8, total_h * max_visible // max(1, len(lines)))
            bar_y   = content_top + (total_h - bar_h) * scroll // max(1, max_scroll)
            c.rectangle([(w - 3, bar_y), (w - 1, bar_y + bar_h)], fill=_t.fg)

        hints = [("▲▼", tr("Scroll"))]
        if cam["mjpeg_urls"]:
            hints.append(("OK", tr("Live")))
        hints.append(("ESC", tr("List")))
        render_key_hints(c, img, hints=hints, text_color=_t.muted)

    def _render_stream(
        self,
        c: ScaledDraw,
        img,
        _t: Theme,
        frame: Any,
        status: str,
    ) -> None:
        if frame is not None:
            rgba = frame.convert("RGBA")
            img.paste(rgba, (0, 0), rgba)
        else:
            w, h = img.width, img.height
            font_sm = _default_font(_t.font_size_sm)
            msg = status or tr("Connecting...")
            try:
                tw = int(c.textlength(msg, font=font_sm))
            except Exception:
                tw = len(msg) * 6
            c.text(((w - tw) // 2, h // 2 - 6), msg,
                      font=font_sm, fill=_t.muted)

        render_key_hints(c, img, hints=[("ESC", tr("Detail"))], text_color=_t.muted)
