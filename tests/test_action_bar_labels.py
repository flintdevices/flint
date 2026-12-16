"""CI guard: literal action-bar labels must fit their slot (ADR-0022).

Scans every ``render_action_bar(...)`` call in tools/, pixie/ and flint/ and
measures each string literal in its actions list with the real bar font. The
renderer clips overflow with an ellipsis as a safety net; this test makes sure
that never happens for labels we ship.
"""
from __future__ import annotations

import ast
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from flint.display.theme import _REGULAR_TTF
from pixie.action_bar import ACTION_BAR_FONT_SIZE, LABEL_TEXT_MAX_W, SLOT_COUNT

_ROOT = Path(__file__).resolve().parent.parent
_DIRS = ("tools", "pixie", "flint")


# Measure with the font the device actually renders (JetBrains Mono), loaded
# directly at the action bar's own size — pixie.font's configured fonts are
# process-global and other tests may reconfigure them, which made this check
# order-dependent. Labels are checked against LABEL_TEXT_MAX_W, not the full
# slot width: every slot also draws a dimmed digit ("4"…"8") before the
# label, so the label itself only gets what's left of the slot after that.
_FONT = ImageFont.truetype(_REGULAR_TTF, ACTION_BAR_FONT_SIZE)
_MEASURE = ImageDraw.Draw(Image.new("1", (1, 1)))


def label_width(text: str) -> int:
    return int(_MEASURE.textlength(text, font=_FONT))


def test_measures_with_the_real_monospace_font():
    """Guard against silently measuring with Pillow's proportional fallback."""
    assert label_width("iiiiii") == label_width("MMMMMM")


def _is_slot_fn(name: str) -> bool:
    """Methods that build action-bar labels (ADR-0022 convention)."""
    return "slot" in name or name.endswith("_actions") or name == "_action_labels"


def _calls():
    """Yield (path, line, node) for every place that supplies bar labels:

    - the actions argument of ``render_action_bar(draw, img, actions)``;
    - an ``actions=`` keyword (e.g. ``FileBrowserScreen.render(actions=...)``);
    - list literals returned by, and ``(label, action)`` tuples built inside,
      ``*slot*`` / ``*_actions`` methods.
    """
    for d in _DIRS:
        for path in (_ROOT / d).rglob("*.py"):
            if "tests" in path.parts:
                continue
            tree = ast.parse(path.read_text(), filename=str(path))
            rel = path.relative_to(_ROOT)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    fn = node.func
                    name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
                    if name == "render_action_bar" and len(node.args) >= 3:
                        yield rel, node.lineno, node.args[2]
                    for kw in node.keywords:
                        if kw.arg == "actions":
                            yield rel, node.lineno, kw.value
                elif isinstance(node, ast.FunctionDef) and _is_slot_fn(node.name):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Return) and isinstance(sub.value, ast.List):
                            yield rel, sub.lineno, sub.value
                        elif isinstance(sub, ast.Tuple) and sub.elts:
                            yield rel, sub.lineno, sub.elts[0]
                        elif isinstance(sub, ast.Assign) and isinstance(sub.value, ast.IfExp):
                            yield rel, sub.lineno, sub.value


def _literals(node):
    if isinstance(node, (ast.List, ast.Tuple)):
        for elt in node.elts:
            yield from _literals(elt)
    elif isinstance(node, ast.IfExp):
        yield from _literals(node.body)
        yield from _literals(node.orelse)
    elif isinstance(node, ast.Call) and getattr(node.func, "id", None) in ("tr", "N_") and node.args:
        yield from _literals(node.args[0])
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value


def test_scanner_finds_calls():
    assert list(_calls()), "no render_action_bar calls found — scanner broken?"


def _catalog_translations(lang_dir: Path) -> dict[str, str]:
    from babel.messages.pofile import read_po

    with lang_dir.open("rb") as fh:
        return {m.id: m.string for m in read_po(fh) if m.id and isinstance(m.id, str) and m.string}


def test_every_literal_label_fits_its_slot_in_every_catalog():
    """Each action-bar msgid, in every shipped language, must fit the slot."""
    msgids = {lab for _, _, arg in _calls() for lab in _literals(arg)}
    po_files = sorted((_ROOT / "flint" / "locale").glob("*/LC_MESSAGES/flint.po"))
    assert po_files
    too_wide = []
    for po in po_files:
        cat = _catalog_translations(po)
        for lab in msgids:
            text = cat.get(lab)
            if text and label_width(text) > LABEL_TEXT_MAX_W:
                too_wide.append(f"{po.parent.parent.name}: {lab!r} -> {text!r} = {label_width(text)}px")
    assert not too_wide, f"translated labels wider than {LABEL_TEXT_MAX_W}px: {too_wide}"


def test_every_literal_label_fits_its_slot():
    too_wide = [
        f"{p}:{ln} {lab!r} = {label_width(lab)}px"
        for p, ln, arg in _calls()
        for lab in _literals(arg)
        if label_width(lab) > LABEL_TEXT_MAX_W
    ]
    assert not too_wide, f"labels wider than {LABEL_TEXT_MAX_W}px: {too_wide}"


def test_no_literal_list_exceeds_slot_count():
    over = [
        f"{p}:{ln}"
        for p, ln, arg in _calls()
        if isinstance(arg, (ast.List, ast.Tuple)) and len(arg.elts) > SLOT_COUNT
    ]
    assert not over, f"more than {SLOT_COUNT} actions: {over}"


def test_tools_with_a_fifth_slot_order_it_as_least_important():
    """ADR-0022 says slots are assigned left to right by importance. On a
    4-slot board (Flipper One) the 5th entry is silently unreachable, so a
    5-action tool's own ordering is the only thing protecting it from losing
    an important action there. This test is a reminder, not an enforcement:
    it lists every call site with exactly 5 literal actions so a reviewer
    double-checks ordering by hand when one is added or changed."""
    five_slot_calls = [
        f"{p}:{ln}"
        for p, ln, arg in _calls()
        if isinstance(arg, (ast.List, ast.Tuple)) and len(arg.elts) == 5
    ]
    # No 5-action tool exists today — this documents that baseline and will
    # need updating, with a manual importance-ordering check, the day one is
    # added.
    assert five_slot_calls == []
