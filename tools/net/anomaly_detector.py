from __future__ import annotations

import pickle
import socket
import struct
import threading
import time
from collections import Counter, deque
from typing import TYPE_CHECKING, Any, Callable


from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    ERROR,
    INFO,
    SUCCESS,
    WARNING,
)
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.keys import KEY1, KEY2, KEY3, KEY4, KEY5
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable, StatCard, StatsGrid, ROW_H

_SLOT_KEYS = (KEY1, KEY2, KEY3, KEY4, KEY5)   # number keys 4–8 (ADR-0022)

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 2
_ROW_H = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height
_WINDOW_SEC = 10
_VIEWS = [N_("Live"), N_("Alerts"), N_("Stats")]
_MODEL_FILE = "anomaly_model.pkl"


class TrafficFeatures:
    """Extracts feature vectors from raw packet observations."""

    def __init__(self) -> None:
        self.packets: deque[dict] = deque(maxlen=5000)
        self._lock = threading.Lock()

    def add_packet(self, size: int, proto: int, src_port: int, dst_port: int, flags: int) -> None:
        with self._lock:
            self.packets.append({
                "ts": time.time(),
                "size": size,
                "proto": proto,
                "src_port": src_port,
                "dst_port": dst_port,
                "flags": flags,
            })

    def get_features(self) -> list[float] | None:
        now = time.time()
        with self._lock:
            window = [p for p in self.packets if now - p["ts"] < _WINDOW_SEC]

        if len(window) < 5:
            return None

        sizes = [p["size"] for p in window]
        protos = Counter(p["proto"] for p in window)
        ports = Counter(p["dst_port"] for p in window)

        n = len(window)
        pps = n / _WINDOW_SEC
        avg_size = sum(sizes) / n
        max_size = float(max(sizes))
        min_size = float(min(sizes))
        std_size = (sum((s - avg_size) ** 2 for s in sizes) / n) ** 0.5

        tcp_ratio = protos.get(6, 0) / n
        udp_ratio = protos.get(17, 0) / n
        icmp_ratio = protos.get(1, 0) / n

        unique_ports = float(len(ports))
        top_port_ratio = ports.most_common(1)[0][1] / n if ports else 0.0
        syn_ratio = sum(1 for p in window if p["flags"] & 0x02) / n

        return [
            pps, avg_size, max_size, min_size, std_size,
            tcp_ratio, udp_ratio, icmp_ratio,
            unique_ports, top_port_ratio, syn_ratio,
        ]


@flint_tool
class AnomalyDetectorTool:
    id = "anomaly_detector"
    name = N_("Anomaly Detector")
    category = N_("Network")
    icon = chr(0xF06E)  # fa-eye
    help_text = N_("""\
Monitors Wi-Fi traffic and flags deviations from a learned baseline.

# Controls
OK      Start / stop monitoring
4…8     The actions shown in the footer:
        Start/Stop, Train on current traffic, Clear alerts
◄ ►     Switch view (Live / Alerts / Stats)
▲▼      Scroll alerts
ESC     Exit
""")

    cli_params: list[ParamDef] = []

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._monitoring:
            emit({"type": "line", "text": "anomaly detector is already running"})
            return

        self.on_key(ctx, "OK")
        if not self._monitoring:
            emit({"type": "line", "text": "failed to start monitoring (workers busy)"})
            return
        emit({"type": "line", "text": f"monitoring started on {self._iface}"})

        while self._monitoring and not should_stop():
            with self._lock:
                stats = dict(self._stats)
            emit({"type": "line",
                  "text": f"packets={stats['packets']} anomalies={stats['anomalies']} "
                          f"score={stats['last_score']:.3f}"})
            time.sleep(0.5)

        if self._monitoring:
            self.on_key(ctx, "OK")

        with self._lock:
            stats = dict(self._stats)
            alerts = list(self._alerts)
        emit({"type": "result", "data": {"stats": stats, "alerts": alerts}})

    def __init__(self) -> None:
        self._monitoring = False
        self._stop = False
        self._sniff_running = False
        self._detect_running = False
        self._model = None
        self._trained = False
        self._training = False
        self._train_samples: int = 0
        self._train_error: str = ""
        self._features = TrafficFeatures()
        self._alerts: deque[dict] = deque(maxlen=100)
        self._stats: dict = {"packets": 0, "anomalies": 0, "last_score": 0.0}
        self._iface: str = "eth0"
        self._view_idx: int = 0
        self._scroll: int = 0
        self._lock = threading.Lock()
        self._ctx: FlintContext | None = None
        self._alert_table = ScrollableTable(
            columns=["Time", "PPS", "Ports", "SYN"],
            col_widths=[52, 44, 44, 44],
        )

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._stop = False
        ifaces = ctx.hal.sys_net_interfaces()
        self._iface = ifaces[0] if ifaces else "eth0"
        threading.Thread(target=self._load_model, args=(ctx,), daemon=True).start()

    def deinit(self, ctx: FlintContext) -> None:
        self._stop = True
        self._monitoring = False
        self._train_error = ""
        self._ctx = None

    def _load_model(self, ctx: FlintContext) -> bool:
        raw = ctx.hal.storage_get(ctx, self.id, _MODEL_FILE)
        if raw is None:
            return False
        try:
            self._model = pickle.loads(raw.encode("latin-1"))  # noqa: S301
            self._trained = True
            return True
        except Exception:
            return False

    def _save_model(self, ctx: FlintContext) -> None:
        if self._model is None:
            return
        try:
            raw = pickle.dumps(self._model).decode("latin-1")
            ctx.hal.storage_set(ctx, self.id, _MODEL_FILE, raw)
        except Exception:
            pass

    def _sniff_worker(self) -> None:
        try:
            sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(3))
            sock.bind((self._iface, 0))
            sock.settimeout(1.0)
        except Exception:
            self._monitoring = False
            self._sniff_running = False
            return

        try:
            while self._monitoring and not self._stop:
                try:
                    raw, _ = sock.recvfrom(65535)
                    if len(raw) < 34:
                        continue
                    eth_proto = struct.unpack("!H", raw[12:14])[0]
                    if eth_proto != 0x0800:
                        continue
                    ip_hdr = raw[14:34]
                    proto = ip_hdr[9]
                    total_len = struct.unpack("!H", ip_hdr[2:4])[0]
                    ihl = (ip_hdr[0] & 0x0F) * 4
                    transport = raw[14 + ihl:]
                    src_port = dst_port = 0
                    flags = 0
                    if proto == 6 and len(transport) >= 14:
                        src_port = struct.unpack("!H", transport[0:2])[0]
                        dst_port = struct.unpack("!H", transport[2:4])[0]
                        flags = transport[13]
                    elif proto == 17 and len(transport) >= 8:
                        src_port = struct.unpack("!H", transport[0:2])[0]
                        dst_port = struct.unpack("!H", transport[2:4])[0]
                    self._features.add_packet(total_len, proto, src_port, dst_port, flags)
                    with self._lock:
                        self._stats["packets"] += 1
                except socket.timeout:
                    continue
                except Exception:
                    continue
        finally:
            self._sniff_running = False
            try:
                sock.close()
            except Exception:
                pass

    def _detect_worker(self) -> None:
        try:
            while self._monitoring and not self._stop:
                time.sleep(2)
                if not self._trained or self._model is None:
                    continue
                features = self._features.get_features()
                if features is None:
                    continue
                try:
                    import numpy as np
                    X = np.array([features])
                    score = float(self._model.decision_function(X)[0])
                    pred = int(self._model.predict(X)[0])
                    with self._lock:
                        self._stats["last_score"] = score
                    if pred == -1:
                        alert = {
                            "time": time.strftime("%H:%M:%S"),
                            "score": f"{score:.3f}",
                            "pps": f"{features[0]:.0f}",
                            "avg_size": f"{features[1]:.0f}",
                            "syn_ratio": f"{features[10]:.2f}",
                            "ports": f"{int(features[8])}",
                        }
                        with self._lock:
                            self._alerts.appendleft(alert)
                            self._stats["anomalies"] += 1
                except Exception:
                    pass
        finally:
            self._detect_running = False

    def _train_worker(self) -> None:
        self._training = True
        self._train_error = ""
        try:
            import numpy as np
            from sklearn.ensemble import IsolationForest

            samples: list[list[float]] = []
            for _ in range(30):
                if self._stop:
                    break
                f = self._features.get_features()
                if f:
                    samples.append(f)
                time.sleep(0.5)

            if len(samples) < 10:
                self._train_error = tr(
                    "Not enough traffic ({samples} samples, need {required})"
                ).format(samples=len(samples), required=10)
                return

            X = np.array(samples)
            model = IsolationForest(n_estimators=100, contamination=0.05, random_state=42)
            model.fit(X)
            with self._lock:
                self._model = model
                self._trained = True
                self._train_samples = len(samples)
            if self._ctx is not None:
                self._save_model(self._ctx)
        except Exception as e:
            self._train_error = tr("Training failed: {error}").format(error=e)
        finally:
            self._training = False

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height

        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        draw_tool_header(c, img, tr("ANOMALY"), title_color=_t.accent, bg_color=_t.status_bg)
        tab_x = 60
        for i, msgid in enumerate(_VIEWS):
            label = tr(msgid)
            active = i == self._view_idx
            color = _t.accent if active else _t.muted
            c.text((tab_x + i * 68, 3), label.upper(), font=font_xs, fill=color)
            if active:
                bx = tab_x + i * 68
                # Underline width measured against the live font instead of a
                # flat "6px per char" guess (ADR-0020) — it was falling short
                # of the label it's meant to underline.
                label_w = int(c.textlength(label.upper(), font=font_xs))
                c.rectangle([(bx, _HEADER_H - 2), (bx + label_w, _HEADER_H - 1)], fill=_t.accent)

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - ACTION_BAR_H - 1  # ADR-0023: this tool always draws the action bar

        view = _VIEWS[self._view_idx]
        if view == "Live":
            self._render_live(c, img, content_top, content_bottom, font_sm, font_xs, _t)
        elif view == "Alerts":
            self._render_alerts(c, img, content_top, content_bottom, font_xs, _t)
        else:
            self._render_stats(c, img, content_top, content_bottom, font_xs)

        assert self._ctx is not None
        render_action_bar(c, img, [label for label, _ in self._slot_actions()], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)

    def _render_live(self, c, img, top, bottom, font_sm, font_xs, _t) -> None:
        with self._lock:
            pkts = self._stats["packets"]
            anom = self._stats["anomalies"]
            score = self._stats["last_score"]

        mon_color = SUCCESS if self._monitoring else _t.muted
        mon_label = tr("MONITORING") if self._monitoring else tr("STOPPED")
        if self._training:
            mon_label = tr("TRAINING...")
            mon_color = WARNING

        trained_color = SUCCESS if self._trained else WARNING
        trained_label = tr("ML READY") if self._trained else tr("NO MODEL")

        y = top + 2
        c.text((_PAD_X, y), mon_label, font=font_sm, fill=mon_color)
        c.text((180, y), trained_label, font=font_xs, fill=trained_color)
        y += _ROW_H

        if self._train_error:
            c.text((_PAD_X, y), self._train_error[:42], font=font_xs, fill=ERROR)
            y += _ROW_H

        c.line([(0, y), (img.width, y)], fill=_t.muted, width=1)
        y += 3

        c.text((_PAD_X, y), tr("PKTS"), font=font_xs, fill=_t.muted)
        c.text((40, y), str(pkts), font=font_xs, fill=_t.fg)
        y += _ROW_H

        anom_color = ERROR if anom > 0 else _t.muted
        c.text((_PAD_X, y), tr("ANOM"), font=font_xs, fill=_t.muted)
        c.text((40, y), str(anom), font=font_xs, fill=anom_color)
        y += _ROW_H

        c.text((_PAD_X, y), tr("SCORE"), font=font_xs, fill=_t.muted)
        c.text((40, y), f"{score:.3f}", font=font_xs, fill=INFO)
        y += _ROW_H

        with self._lock:
            recent_alerts = list(self._alerts)[:2]
        if recent_alerts:
            c.line([(0, y), (img.width, y)], fill=_t.muted, width=1)
            y += 3
            c.text((_PAD_X, y), tr("RECENT"), font=font_xs, fill=_t.muted)
            y += _ROW_H
            for alert in recent_alerts:
                if y + _ROW_H > bottom:
                    break
                c.rectangle([(0, y), (img.width, y + _ROW_H - 1)], fill=_t.status_bg)
                line = f"{alert['time']} pps={alert['pps']} p={alert['ports']} syn={alert['syn_ratio']}"
                c.text((_PAD_X, y + 1), line[:42], font=font_xs, fill=ERROR)
                y += _ROW_H

    def _render_alerts(self, c, img, top, bottom, font_xs, _t) -> None:
        with self._lock:
            if not self._alerts:
                c.text((_PAD_X, top + 20), tr("No alerts"), font=font_xs, fill=_t.muted)
                return
            rows = [[a["time"], a["pps"], a["ports"], a["syn_ratio"]] for a in self._alerts]
        self._alert_table.columns = [tr("Time"), tr("PPS"), tr("Ports"), tr("SYN")]
        self._alert_table.rows = rows
        rect_h = bottom - top
        max_rows = max(1, (rect_h - _ROW_H) // _ROW_H)
        max_offset = max(0, len(rows) - max_rows)
        self._scroll = min(self._scroll, max_offset)
        rect = (_PAD_X, top, img.width - _PAD_X * 2, rect_h)
        self._alert_table.scroll_offset = self._scroll
        self._alert_table.render(c, img, rect)

    def _render_stats(self, c, img, top, bottom, font_xs) -> None:
        trained_val = tr("YES") if self._trained else tr("NO")
        samples_val = str(self._train_samples) if self._trained else "-"
        cards = [
            StatCard(label=tr("TRAINED"), value=trained_val),
            StatCard(label=tr("SAMPLES"), value=samples_val),
            StatCard(label=tr("WINDOW"), value=f"{_WINDOW_SEC}s"),
            StatCard(label=tr("IFACE"), value=self._iface[:8]),
        ]
        grid = StatsGrid(cards=cards)
        rect_h = bottom - top
        grid.render(c, img, (_PAD_X, top, img.width - _PAD_X * 2, rect_h))

    def _slot_actions(self) -> list[tuple[str, str]]:
        """Footer slot labels (left to right) and the action each one runs.

        Slot 1 mirrors OK (Start/Stop) so the primary action stays visible in
        the positional footer (ADR-0022).
        """
        actions = [(tr("Stop") if self._monitoring else tr("Start"), "OK")]
        if self._monitoring and not self._training:
            actions.append((tr("Train"), "TRAIN"))
        actions.append((tr("Clear"), "CLEAR"))
        return actions

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            return "BACK"

        if key in _SLOT_KEYS:
            actions = self._slot_actions()
            slot = _SLOT_KEYS.index(key)
            if slot >= len(actions):
                return None
            key = actions[slot][1]

        if key == "OK":
            if self._monitoring:
                self._monitoring = False
            elif not self._sniff_running and not self._detect_running:
                self._monitoring = True
                self._sniff_running = True
                self._detect_running = True
                with self._lock:
                    self._stats = {"packets": 0, "anomalies": 0, "last_score": 0.0}
                    self._features.packets.clear()
                self._train_error = ""
                threading.Thread(target=self._sniff_worker, daemon=True, name="flint-sniff").start()
                threading.Thread(target=self._detect_worker, daemon=True, name="flint-detect").start()

        elif key == "TRAIN" and self._monitoring and not self._training:
            threading.Thread(target=self._train_worker, daemon=True).start()

        elif key == "CLEAR":
            with self._lock:
                self._alerts.clear()
                self._stats["anomalies"] = 0
            self._scroll = 0

        elif key == "RIGHT":
            self._view_idx = (self._view_idx + 1) % len(_VIEWS)
            self._scroll = 0

        elif key == "LEFT":
            self._view_idx = (self._view_idx - 1) % len(_VIEWS)
            self._scroll = 0

        elif key == "DOWN" and self._view_idx == 1:
            self._scroll += 1

        elif key == "UP" and self._view_idx == 1:
            self._scroll = max(0, self._scroll - 1)

        return None
