from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from PIL import Image

from pixie.font import load_font
from pixie.key_hints import HINT_H, render_key_hints
from pixie.action_bar import ACTION_BAR_H, render_action_bar
from pixie.keys import KEY1
from pixie.layout import text_row_height
from pixie.primitives import HEADER_H, draw_tool_header
from pixie.text_entry import open_text_entry
from pixie.tokens import FORM_RADIUS, STONE_700, TEXT_MUTED, TEXT_SIZE
from pixie.widgets.toggle_switch import ToggleSwitch
from pixie.widgets.scrollbar import draw_scrollbar
from pixie.widgets.string_editor import StringEditor
from pixie.i18n import tr

if TYPE_CHECKING := False:
    pass

# Rows carry both font_size_xs (labels) and font_size_sm (values); height
# derived from the larger of the two font metrics (ADR-0020).
_ROW_H = text_row_height(TEXT_SIZE["sm"])
_SCROLL_W = 4
_PAD_X = 6
_PAD_Y = 4


@dataclass
class FormRow:
    key: str
    label: str
    type: str  # "string"|"int"|"bool"|"enum"|"iface"|"readonly"|"range"|"loading"
    default: Any
    required: bool = False
    min: int | None = None
    max: int | None = None
    choices: list[str] = field(default_factory=list)
    description: str = ""
    flags: list[str] = field(default_factory=list)
    step: int = 1


ParamDef = FormRow


class FormScreenBase:
    """Base class for key-value form screens."""

    def __init__(
        self,
        title: str,
        rows: list[FormRow],
        button_label: str | None = "RUN",
        has_keyboard: bool = True,
    ) -> None:
        self._title = title
        self._rows = rows
        self._button_label = button_label
        self._has_keyboard = has_keyboard
        self._values: dict[str, Any] = {r.key: r.default for r in rows}
        self._index: int = 0
        self._scroll_offset: int = 0
        self._editor: StringEditor | None = None
        self._canvas_h: int = 170  # updated on each render() call

    @property
    def values(self) -> dict[str, Any]:
        return self._values

    @property
    def selected_index(self) -> int:
        return self._index

    @property
    def _show_button(self) -> bool:
        """Draw the on-screen submit button only without a keyboard.

        With a keyboard the submit action lives on key 4 (ADR-0022) and the
        footer shows it, so an on-screen RUN/SAVE row would just repeat it.
        Without one (e.g. Flipper One: no number keys), the button is the
        only OK-plus-arrows way to submit, since OK edits the focused field.
        """
        return self._button_label is not None and not self._has_keyboard

    @property
    def at_button(self) -> bool:
        if not self._show_button:
            return False
        return self._index == len(self._rows)

    @property
    def at_run_button(self) -> bool:
        return self.at_button

    def is_text_editing(self) -> bool:
        return self._editor is not None

    def at_row(self, key: str) -> bool:
        """True when the focused row has the given key."""
        if self.at_button or not self._rows:
            return False
        return self._rows[self._index].key == key

    def set_value(self, key: str, value: Any) -> None:
        self._values[key] = value

    def _set_rows(self, rows: list[FormRow]) -> None:
        """Replace rows and reset focus/scroll. Called by subclasses on dynamic rebuild."""
        self._rows = rows
        self._values = {r.key: r.default for r in rows}
        self._index = 0
        self._scroll_offset = 0
        self._editor = None

    def _total_items(self) -> int:
        return len(self._rows) + (1 if self._show_button else 0)

    def _follow_selection(self, visible: int = 0) -> None:
        if visible == 0:
            btn_reserve = (_ROW_H + _PAD_Y * 2) if self._show_button else 0
            # ADR-0023: when slot actions are shown, the action bar replaces
            # the text footer and is taller — and _show_button (hence
            # btn_reserve) is never true at the same time as slot actions.
            footer_reserve = (ACTION_BAR_H + 1) if self._action_labels() else (HINT_H + _PAD_Y * 2 + btn_reserve)
            content_h = self._canvas_h - HEADER_H - footer_reserve
            visible = max(1, content_h // _ROW_H)
        row_idx = min(self._index, max(0, len(self._rows) - 1))
        if row_idx < self._scroll_offset:
            self._scroll_offset = row_idx
        elif row_idx >= self._scroll_offset + visible:
            self._scroll_offset = row_idx - visible + 1

    def _key_hints(self) -> list[tuple[str, str]]:
        """Text footer, used only when the form has no slot actions."""
        if self._show_button:
            return [("▲▼", tr("Scroll")), ("◄ ►", tr("Edit")), ("OK", tr(self._button_label.title()) if self._button_label else tr("Run"))]
        return [("▲▼", tr("Scroll")), ("◄ ►", tr("Edit")), ("ESC", tr("Back"))]

    def _action_labels(self) -> list[str] | None:
        """Positional footer labels for keys 4–8 (ADR-0022), or None.

        By default the submit action sits on key 4 ("RUN" → "Run") so the
        form runs from any field. Without a keyboard there is no key 4: the
        on-screen button is drawn instead and the text footer is used.
        Subclasses override this (and handle the extra slot keys) to add
        actions.
        """
        if self._button_label is None or not self._has_keyboard:
            return None
        return [tr(self._button_label.title())]

    def on_key(self, key: str) -> str | tuple | None:
        if self._editor is not None:
            result = self._editor.on_key(key)
            if result is True:
                row = self._rows[self._index]
                self._values[row.key] = self._editor.value
                self._editor = None
            elif result is False:
                self._editor = None
            return None

        if key == "BACK":
            return "BACK"

        # Slot 1 (key 4) submits from any field (ADR-0022).
        if key == KEY1 and self._button_label is not None:
            return "SUBMIT"

        n = self._total_items()

        if key == "DOWN":
            self._index = min(self._index + 1, n - 1)
            self._follow_selection()
            return None
        if key == "UP":
            self._index = max(self._index - 1, 0)
            self._follow_selection()
            return None
        if key == "TAB":
            if not self._show_button:
                self._index = (self._index + 1) % max(1, n)   # next field
            elif self.at_button:
                self._index = 0
            else:
                self._index = n - 1
            self._follow_selection()
            return None

        if self.at_button:
            if key == "OK":
                return "SUBMIT"
            return None

        row = self._rows[self._index]

        if row.type in ("readonly", "loading"):
            return None

        if key == "OK":
            if row.type == "string":
                current = str(self._values.get(row.key, ""))
                def _setter(v: str, k: str = row.key) -> None:
                    self._values[k] = v
                push = open_text_entry(row.label, current, _setter, self._has_keyboard, context=self._title)
                if push is not None:
                    return push
                self._editor = StringEditor(current)
                return None
            if row.type == "bool":
                self._values[row.key] = not self._values[row.key]
                return None

        if key in ("LEFT", "RIGHT"):
            delta = 1 if key == "RIGHT" else -1
            if row.type == "int":
                v = int(self._values[row.key]) + delta
                if row.min is not None:
                    v = max(row.min, v)
                if row.max is not None:
                    v = min(row.max, v)
                self._values[row.key] = v
            elif row.type == "range":
                step = row.step if row.step > 0 else 1
                v = int(self._values[row.key]) + delta * step
                if row.min is not None:
                    v = max(row.min, v)
                if row.max is not None:
                    v = min(row.max, v)
                self._values[row.key] = v
            elif row.type == "bool":
                self._values[row.key] = not self._values[row.key]
            elif row.type in ("enum", "iface") and row.choices:
                current = self._values[row.key]
                try:
                    idx = row.choices.index(current)
                except ValueError:
                    idx = 0
                self._values[row.key] = row.choices[(idx + delta) % len(row.choices)]

        return None

    def render(self, draw: Any, img: Image.Image, theme: Any = None) -> None:
        from pixie.theme_provider import MockThemeProvider
        t = theme if theme is not None else MockThemeProvider()
        w, h = img.width, img.height
        self._canvas_h = h

        draw.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(draw, img, self._title, title_color=t.fg, bg_color=t.status_bg)

        font_sm = load_font(t.font_size_sm)
        font_xs = load_font(t.font_size_xs)

        labels = self._action_labels()
        btn_reserve = (_ROW_H + _PAD_Y * 2) if self._show_button else 0
        content_top = HEADER_H + _PAD_Y
        # ADR-0023: slot actions (action bar) and the on-screen button
        # (btn_reserve) are mutually exclusive — see _action_labels().
        footer_reserve = (ACTION_BAR_H + 1) if labels else (HINT_H + btn_reserve)
        content_h = h - content_top - footer_reserve
        visible_count = max(1, content_h // _ROW_H)
        self._follow_selection(visible_count)

        label_x = _PAD_X
        # Budget for ~14 monospace characters at the label font's current
        # size — fits the longest real row labels ("TARGET BSSID", "DEAUTH
        # IFACE": 12 chars) with margin. This used to be a flat 80px, tuned
        # against the old 9px font; at 12px (ADR-0020) several real labels
        # already need more than 80px and were overlapping the value box's
        # left edge, while short labels ("MODE") left the box looking
        # oversized by comparison. Deriving it from the live font makes the
        # label column track the font size instead of drifting stale again.
        label_w = int(draw.textlength("M" * 14, font=font_xs))
        value_right = w - _SCROLL_W - _PAD_X
        scrollbar_x = w - _SCROLL_W

        y = content_top
        visible_rows = self._rows[self._scroll_offset: self._scroll_offset + visible_count]
        for rel_i, row in enumerate(visible_rows):
            abs_i = self._scroll_offset + rel_i
            selected = (abs_i == self._index) and not self.at_button

            label_color = t.accent if selected else t.muted
            draw.text((label_x, y + 2), row.label.upper(), fill=label_color, font=font_xs)

            if row.type not in ("readonly", "bool"):
                box_color = t.accent if selected else STONE_700
                draw.rounded_rectangle(
                    [label_x + label_w - 2, y, value_right, y + _ROW_H - 2],
                    radius=FORM_RADIUS,
                    fill=None,
                    outline=box_color,
                    width=1,
                )

            val = self._values.get(row.key, "")

            if row.type == "bool":
                ToggleSwitch(value=bool(val)).render(
                    draw,
                    img,
                    rect=(label_x + label_w, y, value_right - (label_x + label_w), _ROW_H),
                    focused=selected,
                    accent=t.accent,
                    muted=STONE_700,
                )
            elif row.type == "range":
                # Draw a horizontal slider bar in the value area
                bar_x0 = label_x + label_w
                bar_x1 = value_right - 28  # leave room for numeric readout
                bar_y = y + _ROW_H // 2 - 2
                bar_h = 4
                draw.rectangle([bar_x0, bar_y, bar_x1, bar_y + bar_h], fill=STONE_700)
                lo = row.min if row.min is not None else 0
                hi = row.max if row.max is not None else 100
                ratio = (int(val) - lo) / max(1, hi - lo)
                fill_x = bar_x0 + int((bar_x1 - bar_x0) * ratio)
                if fill_x > bar_x0:
                    draw.rectangle([bar_x0, bar_y, fill_x, bar_y + bar_h], fill=t.accent)
                pct_str = str(val)
                try:
                    pw = int(draw.textlength(pct_str, font=font_sm))
                except Exception:
                    pw = len(pct_str) * 6
                draw.text((value_right - pw, y + 1), pct_str, fill=t.fg if selected else t.muted, font=font_sm)
            elif row.type == "loading":
                loading_str = str(val)
                draw.text((label_x + label_w, y + 1), loading_str, fill=TEXT_MUTED, font=font_sm)
            else:
                if self._editor is not None and selected and row.type == "string":
                    val_display = self._editor.display
                elif selected and row.type not in ("readonly", "string"):
                    val_display = f"◄ {val} ►"
                else:
                    val_display = str(val)

                val_color = t.fg if selected else t.muted
                try:
                    vw = int(draw.textlength(val_display, font=font_sm))
                except Exception:
                    vw = len(val_display) * 6
                vx = max(label_x + label_w, value_right - vw)
                draw.text((vx, y + 1), val_display, fill=val_color, font=font_sm)

            y += _ROW_H

        draw_scrollbar(
            draw,
            x=scrollbar_x,
            y_top=content_top,
            height=content_h,
            total=len(self._rows),
            visible=visible_count,
            offset=self._scroll_offset,
            accent=t.accent,
        )

        if self._show_button:
            by = h - HINT_H - btn_reserve + _PAD_Y
            btn_color = t.accent if self.at_button else t.muted
            btn_outline = t.accent if self.at_button else STONE_700
            bx0 = w // 4
            bx1 = w * 3 // 4
            draw.rounded_rectangle([bx0, by, bx1, by + _ROW_H], radius=FORM_RADIUS, fill=None, outline=btn_outline, width=1)
            label = self._button_label or ""
            try:
                tw = int(draw.textlength(label, font=font_sm))
            except Exception:
                tw = len(label) * 6
            draw.text((w // 2 - tw // 2, by + 2), label, fill=btn_color, font=font_sm)

        if labels:
            render_action_bar(draw, img, labels)
        else:
            render_key_hints(draw, img, self._key_hints(), text_color=t.muted)
