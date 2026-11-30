# FLINT Design System

## Overview

FLINT is a design system for minimalist interfaces inspired by:

* embedded firmware
* offensive security tools
* terminal/TUI interfaces
* hacker devices
* low-level systems
* technical consoles

The UI should feel:

* compact
* technical
* objective
* visually silent
* highly consistent

The interface should NOT feel like:

* a generic SaaS dashboard
* Bootstrap
* Material UI
* a traditional web admin panel
* a generic corporate app

---

# Core Principles

## 1. Extreme Minimalism

Each screen should contain only what is necessary.

Avoid:

* excessive containers
* excessive borders
* excessive labels
* excessive text
* excessive icons

Prioritize:

* negative space
* alignment
* contrast
* visual focus

---

## 2. Firmware-first UI

The interface should feel like part of a dedicated device.

Characteristics:

* compact elements
* simple navigation
* keyboard-focused
* subtle visual feedback
* operational/tactical appearance

---

## 3. High Contrast

Visual hierarchy depends on:

* brightness
* contrast
* typography
* subtle glow
* spacing

Not on:

* gradients
* heavy shadows
* oversized cards
* decoration

---

# Color System

## Backgrounds

| Token                  | Value     |
| ---------------------- | --------- |
| `--color-void`         | `#070810` |
| `--color-bg-primary`   | `#0D0D1A` |
| `--color-bg-secondary` | `#13141F` |
| `--color-bg-elevated`  | `#1A1B28` |

---

## Stone Palette

| Token               | Value     |
| ------------------- | --------- |
| `--color-stone-900` | `#0F1018` |
| `--color-stone-800` | `#161722` |
| `--color-stone-700` | `#1C1D2E` |
| `--color-stone-600` | `#252638` |
| `--color-stone-500` | `#2E3048` |
| `--color-stone-400` | `#3A3C54` |
| `--color-stone-300` | `#4E5070` |
| `--color-stone-200` | `#7880A0` |
| `--color-stone-100` | `#A8AEBF` |
| `--color-stone-050` | `#D4D8E8` |

---

## Cyan Accent

Primary brand color.

| Token              | Value     |
| ------------------ | --------- |
| `--color-cyan-500` | `#00FFCC` |
| `--color-cyan-400` | `#33FFD6` |
| `--color-cyan-300` | `#66FFE0` |
| `--color-cyan-600` | `#00CCA3` |
| `--color-cyan-700` | `#009977` |

---

## Semantic Colors

| Purpose | Value     |
| ------- | --------- |
| Success | `#00FF9D` |
| Warning | `#FFB800` |
| Error   | `#FF3B5C` |
| Info    | `#00CCFF` |

---

# Typography

Font choice follows the CardputerZero AppStore guidelines: DejaVu Sans for
Western scripts, JetBrains Mono for terminals/code, Noto CJK for CJK — 12px
or larger, Regular weight or heavier, for good display quality. FLINT is a
terminal-style tool interface, so it uses the "terminal/code" font
throughout rather than mixing in a separate display face.

## Font Families

### Display Font

Use for:

* titles
* branding
* headers
* identity

```css
font-family: 'JetBrains Mono', monospace;
font-weight: bold;
```

An earlier revision of this document specified a pixel-art display face
(Orbitron, later Born2bSportyV2 — see ADR-0010). Neither was ever wired up;
`pixie.font.load_display_font()` has always fallen back to the bold body
font. ADR-0020 makes that the settled choice instead of reopening it — no
separate display font ships today.

---

### UI / Code Font

Use for:

* body text
* menus
* inputs
* terminal
* logs
* labels

```css
font-family: 'JetBrains Mono', monospace;
```

Loaded with `layout_engine=BASIC` (see `pixie/font.py`), not Pillow's
default: the raqm engine, when present on the host, silently applies
JetBrains Mono's programming ligatures (`<=` → `≤`, `!=` → `≠`, `->` → `→`,
...). That is wrong for a monospace terminal UI twice over — it changes what
captured/raw tool output actually displays, and it breaks fixed-width column
alignment.

---

# Typography Scale

| Token       | Size | Notes |
| ----------- | ---- | ----- |
| `text-xs`   | 12px | Compact controls: table cells, key hints, keyboard keys |
| `text-sm`   | 12px | Body/menu text |
| `text-base` | 12px | Body text |
| `text-md`   | 14px | |
| `text-lg`   | 16px | |
| `text-xl`   | 20px | |
| `text-2xl`  | 24px | |
| `text-3xl`  | 32px | |
| `text-4xl`  | 40px | |
| `text-5xl`  | 56px | |
| `text-6xl`  | 64px | |
| `text-7xl`  | 80px | Icon glyphs (`font_size_icon`) |

12px is the floor for any text a user reads (ADR-0020) — it is the minimum
CardputerZero recommends for good display quality. `xs` and `sm` used to sit
below it (9px/10px) despite being the primary sizes for compact body text
(`ScrollableTable` cells, key hints, keyboard keys), not just decorative
badges, which made most on-screen text render under the recommended
minimum. All three of `xs`/`sm`/`base` are 12px today; they are kept as
distinct tokens rather than collapsed into one so a future size hierarchy
can reintroduce a gap between them without touching every call site.

Row, header, and footer heights (`pixie.layout.text_row_height` /
`header_height` / `glyph_height`) are derived from these sizes rather than
hand-picked as independent literals, so raising a size here no longer
requires re-tuning every screen's layout by hand.

---

# Spacing System

Base unit = 4px

| Token      | Value |
| ---------- | ----- |
| `space-1`  | 4px   |
| `space-2`  | 8px   |
| `space-3`  | 12px  |
| `space-4`  | 16px  |
| `space-5`  | 20px  |
| `space-6`  | 24px  |
| `space-8`  | 32px  |
| `space-10` | 40px  |
| `space-12` | 48px  |
| `space-16` | 64px  |
| `space-20` | 80px  |
| `space-24` | 96px  |

---

# Borders

The interface must be sharp.

Avoid excessive rounded corners.

| Token         | Value |
| ------------- | ----- |
| `radius-none` | 0px   |
| `radius-sm`   | 2px   |
| `radius-md`   | 4px   |
| `radius-lg`   | 6px   |

---

# Glow & Shadows

Cyan glow is used for:

* focus
* selected item
* active state
* primary action

Never overdo it.

## Glow Tokens

```css
--glow-cyan-sm
--glow-cyan-md
--glow-cyan-lg
```

---

# Motion

Animations must be:

* fast
* subtle
* functional
* without cinematic effects

## Timing

| Token  | Value |
| ------ | ----- |
| fast   | 120ms |
| base   | 220ms |
| slow   | 380ms |
| slower | 600ms |

---

# Layout Rules

## Header

Every screen must have:

* thin top bar
* small title on the left
* status/time on the right
* compact height

### Example

```text
Ping                              07:26
```

---

## Main Area

The central area must:

* have plenty of empty space
* center the main content
* avoid complex grids
* avoid multiple panels

---

## Footer Actions (ADR-0022)

A screen shows exactly one of two footers.

**Positional action bar** — when the screen has secondary actions. The CardputerZero's
number keys **4–8** sit directly below the display; each footer slot is drawn directly
over its key (slot centers x = 49, 105, 161, 217, 273, 52 px wide, labels ≤ 48 px) —
horizontal alignment alone carries the mapping, flush with the screen's bottom edge
(ADR-0026 removed the tick that used to point down to the key, to keep the shared
footer height down). `OK` and `ESC` are implicit.

```text
 Save   Delete  Export    ·      ·
   4       5       6      7      8
```

**Text hint footer** — when the screen only uses `OK`, `ESC`, `TAB` or letters. Physical
key names, up to 4 hints:

```text
OK Open │ ▲▼ Move │ ESC Back
```

Rules:

* short labels — a verb, title case, ≤ 6 characters in the action bar (monospace 12 px)
* the most important action on the left
* `ESC` always exits; `TAB` only moves focus between fields — mode, sort and view toggles are actions too and go to a slot
* help is the `h` key, flagged by `h:help` in the status bar — it never takes a footer slot

---

# Navigation

## Rules

* simple
* subtle
* selection-based
* no heavy sidebars

### Lateral navigation

```text
<     ICON     >
```

### Indicators

```text
• ○ ○
```

---

# Inputs

## Style

Inputs should feel like:

* embedded configuration
* shell terminal
* firmware setup screen

### Expected format

```text
Host       [8.8.8.8]
Timeout    [2]
Count      [4]
```

---

## Focus State

When selected:

* cyan glow
* bright text
* clear highlight
* visible cursor

---

# Buttons

## Rules

Buttons must NOT look like default HTML.

They should look like:

* commands
* firmware actions
* operational labels

---

## Variants

### Primary

* cyan
* subtle glow
* primary action

### Outline

* transparent
* cyan border

### Ghost

* minimal visual

### Danger

* red
* used sparingly

---

# Cards

Cards must be:

* rare
* subtle
* low contrast
* compact

Avoid:

* oversized cards
* heavy shadows
* excessive padding

---

# Alerts

Alerts must be:

* compact
* status-focused
* without visual excess

---

# Code Blocks

Code blocks must:

* look like a terminal
* use JetBrains Mono
* deep dark background
* minimalist syntax highlight

---

# Interaction Rules

## Hover

Hover must:

* change brightness
* change contrast
* never use exaggerated animations

---

## Active

Active state:

* cyan
* glow
* strong highlight

---

## Disabled

Disabled state:

* low contrast
* dimmed appearance
* no glow

---

# Responsiveness

The UI must work on:

* desktop
* small displays
* embedded devices
* low-resolution screens

Prioritize:

* simplicity
* compactness
* readability

---

# Architectural Guidelines

## Required

Create:

* centralized design tokens
* theme provider
* reusable components
* consistent spacing system
* consistent typography system

---

## Avoid

Avoid:

* inline styles
* hardcoded values
* unnecessary multiple variations
* repeated local styles
* overly specific components

---

# Component Patterns

## Screen Structure

All screens must follow:

```text
┌────────────────────────────┐
│ TITLE                07:26 │
├────────────────────────────┤
│                            │
│                            │
│         CONTENT            │
│                            │
│                            │
├────────────────────────────┤
│                    [OK]Run │
└────────────────────────────┘
```

---

# Visual Identity

The interface must convey:

* precision
* control
* engineering
* offensive security
* specialized tooling

Never:

* casual
* fun
* corporate
* "friendly SaaS"

---

# UI Tone

The UI must feel:

* silent
* cold
* technical
* efficient
* operational

Little text.
Little decoration.
Maximum visual control.
