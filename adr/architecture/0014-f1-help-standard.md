# ADR-0014

Title: F1 as Universal Help Key — help_text / help_painter Contract
Status: Accepted — help key (F1) superseded by ADR-0022; help_text / help_painter contract still in force
Category: Architecture
Tags: [ui, input, keys, ux, tools, help]
Keywords: F1, KEY1, help, InfoPanel, help_text, help_painter, ToolScreen
Summary: F1 (KEY1) is universally reserved for contextual help across all tools. ToolScreen intercepts F1 before forwarding to the tool, opens an InfoPanel overlay from help_text or help_painter, and supports UP/DOWN scroll.
Related: ADR-0012
Date: 2026-06-22

---

## Context

Tools in flint had no standard way to expose contextual help. The home screen had
a one-off InfoPanel on TAB. There was no convention for other tools, leaving users
with no discoverable help mechanism.

## Decision

F1 (`KEY1`) is universally reserved for help across all tools. No tool may use F1
for any other purpose (see ADR-0012, priority 4 updated to "Help (reserved)").

`ToolScreen` intercepts F1 before forwarding keys to the tool. If the tool exposes
`help_text` (str) or `help_painter` (Painter callback), `ToolScreen` opens an
`InfoPanel` overlay. If neither is present, F1 is silently consumed.

### Tool contract additions

```python
help_text: str | None      # plain text; lines starting with # are headings
help_painter: Painter | None  # rich override; takes precedence over help_text
```

Both are optional. Existing tools without either attribute continue to work.
`help_painter` takes precedence when both are present.

### help_text format

```
# Tool Name
One-line description of what the tool does.

# Controls
OK      Primary action
TAB     Secondary action
BACK    Exit
```

Lines starting with `#` are rendered as headings (accent color). All other lines
are body text (muted color). Blank lines produce vertical spacing.

### InfoPanel scroll

`InfoPanel` supports UP/DOWN scroll when the painter returns the total content
height as an `int`. `ToolScreen`'s built-in text painter always returns height,
enabling automatic scroll for `help_text` content. ▲/▼ indicators appear when
content overflows.

## Consequences

- All tools must define `help_text` (enforced at PR review via `tool-logic-review` skill).
- KEY1 aliases that were redundant with TAB/OK are removed from 8 tools.
- ADR-0012 updated: F1 priority 4 = Help (reserved).
- `InfoPanel` painter signature extended: returns `int | None` (backwards-compatible).
- `pixie/keys.py` gains `F1 = "KEY1"` alias so both spellings work in tests and tool code.
