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

## Font Families

### Display Font

Use for:

* titles
* branding
* headers
* identity

```css
font-family: 'Orbitron', monospace;
```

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

---

# Typography Scale

| Token       | Size |
| ----------- | ---- |
| `text-xs`   | 10px |
| `text-sm`   | 12px |
| `text-base` | 14px |
| `text-md`   | 16px |
| `text-lg`   | 18px |
| `text-xl`   | 22px |
| `text-2xl`  | 28px |
| `text-3xl`  | 36px |
| `text-4xl`  | 48px |
| `text-5xl`  | 64px |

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

## Footer Actions

Important actions should be placed:

* bottom-right corner
* compact
* short labels

### Examples

```text
[OK] Run
[OK] Save
[OK] Connect
```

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
