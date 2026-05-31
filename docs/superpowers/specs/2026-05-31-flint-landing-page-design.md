# Flint Landing Page — Design Spec

**Date:** 2026-05-31  
**Status:** Approved  
**Target directory:** `~/git/flint-landing-page`

---

## Goal

A public-facing landing page that positions Flint as the portable cybersecurity hub for makers and hardware enthusiasts. Communication is "coming soon" — the firmware project is not yet publicly available. No email capture, no CTA button. Pure awareness and positioning.

---

## Audience

Makers and hardware enthusiasts who want to understand what Flint is, see it running, and know it's coming.

---

## Stack

| Layer | Tool | Delivery |
|-------|------|----------|
| CSS | Tailwind CSS Play CDN + inline theme config | CDN |
| Interactivity | Alpine.js | CDN |
| Screenshot carousel | Swiper.js | CDN |
| Scroll animations | AOS (Animate On Scroll) | CDN |
| Fonts | Google Fonts (Orbitron + JetBrains Mono) | CDN |

Zero build step. Zero node_modules. Deploy = `git push` to GitHub Pages.

---

## Design Tokens (from Flint design system)

```js
// Tailwind theme.extend (inline in index.html)
colors: {
  void:    '#070810',
  primary: '#0D0D1A',
  secondary: '#13141F',
  elevated: '#1A1B28',
  stone: {
    900: '#0F1018',
    800: '#161722',
    700: '#1C1D2E',
    600: '#252638',
    500: '#2E3048',
    400: '#3A3C54',
    300: '#4E5070',
    200: '#7880A0',
    100: '#A8AEBF',
    50:  '#D4D8E8',
  },
  cyan: {
    500: '#00FFCC',
    400: '#33FFD6',
    300: '#66FFE0',
    600: '#00CCA3',
    700: '#009977',
  },
  success: '#00FF9D',
  warning: '#FFB800',
  error:   '#FF3B5C',
  info:    '#00CCFF',
},
fontFamily: {
  display: ['Orbitron', 'monospace'],
  mono:    ['JetBrains Mono', 'monospace'],
},
```

---

## Assets

| Asset | Source | Usage |
|-------|--------|-------|
| `flint_logo.png` | `docs/flint_logo.png` | Hero, favicon, footer |
| `flint_mascot.png` | `docs/flint_mascot.png` | Hero (right side desktop, below mobile) |
| Screenshots 2x | `docs/screenshots/2x/*.png` | Swiper carousel (16 images) |

---

## Sections

### 1. Hero

Full-viewport section. Background `#0D0D1A`. Two-column layout on desktop (content left, mascot right), single column on mobile.

**Left column (top to bottom):**
1. Flint logo PNG (~80px height) + wordmark "FLINT" in Orbitron 900, `#00FFCC`, cyan text-shadow glow
2. Tagline: `The portable cybersecurity hub.` — JetBrains Mono, large, `stone-50`
3. Subtitle: `50+ offensive security tools. One device. Pocket-sized.` — JetBrains Mono, smaller, `stone-200`
4. Badge: `COMING SOON` — bordered cyan, uppercase, wide letter-spacing

**Right column:**
- Mascot pangolin PNG (~240px), no background, slight drop shadow

**Animations:** AOS fade-in sequential — logo → tagline → subtitle → badge → mascot (slight delay offset).

No CTA button. No email form.

---

### 2. What is Flint

Two-column layout on desktop (text left, device screenshot right), single column on mobile.

**Text column:**
- Section tag: `// ABOUT` — cyan, monospace, uppercase, small
- Title: `One device. Every tool.` — Orbitron 700, large, stone-50
- Body: "Flint is a portable offensive security platform built for the M5Stack CardputerZero. A curated hub of 50+ tools for WiFi, network, Bluetooth, and IR — all running from your pocket."
- GitHub link: grayed out with `// coming soon` label (repo not yet public)

**Visual column:**
- Screenshot `01_home_carousel.png` (2x) inside a styled device frame — border `stone-700`, subtle cyan glow, `radius-md`

---

### 3. Tool Categories

Section tag: `// TOOLS`  
Title: `Built for the field.`  
Subtitle: `Every tool a maker or pentester needs, packaged and ready.`

**Grid:** 4 columns desktop / 2 columns mobile. 8 cards total.

| Category | Icon | Tool count |
|----------|------|------------|
| WiFi | wireless signal SVG | 27 tools |
| Network | network/globe SVG | 19 tools |
| Bluetooth | bluetooth SVG | 5 tools |
| IR | infrared/remote SVG | 1 tool |
| System | terminal/cpu SVG | 5 tools |
| Games | gamepad SVG | 3 tools |
| JS Runner | code brackets SVG | 1 tool |
| Shell Tools | shell/terminal SVG | wraps any binary |

**Card style:** background `#1A1B28`, border `stone-700`, hover → border `cyan-500` + subtle glow. Icon in cyan, category name in Orbitron, count in JetBrains Mono stone-200.

---

### 4. Screenshots

Section tag: `// IN ACTION`  
Title: `See it running.`

**Swiper.js carousel:**
- 3 slides visible on desktop, 1.2 on mobile (peek effect)
- Each slide: screenshot image (2x) + tool name label below in JetBrains Mono stone-200
- Navigation: prev/next arrows (cyan) + pagination dots
- Touch/drag enabled
- Loop enabled
- Autoplay: 4s interval, pause on hover

Section background: `#0F1018` (stone-900) for contrast with the dark screenshots.

**16 screenshots in order:**
1. Home Carousel
2. Category: WiFi
3. Category: Network
4. Shell Tools Submenu
5. Param: Ping
6. Param: Nmap
7. Param: Airodump
8. Param: Deauth
9. Param: Bleah
10. Output: Ping
11. Rich: Ping Stats
12. Rich: Ping Chart
13. WiFi Scan
14. Sysmon Dashboard
15. Settings
16. About

---

### 5. Footer

Simple single-row footer. Background `#070810` (void). Border-top `stone-800`.

**Left:** Flint logo (small, ~32px) + `FLINT — Offensive Security Firmware` in JetBrains Mono stone-200

**Right:** GitHub icon (grayed, coming soon) + email `mjunior2305@gmail.com`

**Center bottom tag:** `Built for the M5Stack CardputerZero · Coming Soon` — stone-400, tiny, uppercase

---

## Responsive Behavior

| Breakpoint | Layout change |
|------------|---------------|
| `< 768px` (mobile) | All sections single column; mascot below text; carousel shows 1.2 slides; category grid 2 cols |
| `768px–1024px` (tablet) | Two columns with adjusted proportions; carousel shows 2 slides |
| `> 1024px` (desktop) | Full two-column hero; 4-col category grid; 3 slides carousel |

---

## File Structure

```
~/git/flint-landing-page/
├── index.html          # single file, all HTML + Tailwind classes
├── assets/
│   ├── flint_logo.png
│   ├── flint_mascot.png
│   └── screenshots/
│       ├── 01_home_carousel.png
│       ├── 02_category_wifi.png
│       └── ... (16 total, 2x versions)
└── README.md
```

---

## Deployment

GitHub Pages from `main` branch root. No build step required. Push `index.html` and assets, enable Pages in repo settings.

---

## Out of Scope

- Email capture / waitlist
- Blog or news section
- i18n / Portuguese version
- Dark/light toggle
- Analytics (can be added later with a single script tag)
