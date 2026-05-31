# Flint Landing Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a static "coming soon" landing page for the Flint portable cybersecurity platform, deployed to GitHub Pages.

**Architecture:** Single `index.html` file with all HTML, Tailwind config, and inline JS. Assets (logo, mascot, screenshots) live in `assets/`. No build step — deploy is a `git push`.

**Tech Stack:** Tailwind CSS Play CDN, Alpine.js, Swiper.js, AOS, Google Fonts (Orbitron + JetBrains Mono)

**Spec:** `docs/superpowers/specs/2026-05-31-flint-landing-page-design.md`

---

## File Structure

```
~/git/flint-landing-page/
├── index.html                    # All HTML + Tailwind classes + Alpine + Swiper + AOS
├── assets/
│   ├── flint_logo.png            # copied from flint repo
│   ├── flint_mascot.png          # copied from flint repo
│   └── screenshots/
│       ├── 01_home_carousel.png
│       ├── 02_category_wifi.png
│       ├── 03_category_net.png
│       ├── 04_shell_tools_submenu.png
│       ├── 05_param_ping.png
│       ├── 06_param_nmap.png
│       ├── 07_param_airodump.png
│       ├── 08_param_deauth.png
│       ├── 09_param_bleah.png
│       ├── 10_output_ping.png
│       ├── 11_rich_ping_stats.png
│       ├── 12_rich_ping_chart.png
│       ├── 13_wifi_scan.png
│       ├── 14_sysmon_dashboard.png
│       ├── 15_settings.png
│       └── 16_about.png
└── README.md
```

---

## Task 1: Initialize repo and copy assets

**Files:**
- Create: `~/git/flint-landing-page/README.md`
- Create: `~/git/flint-landing-page/assets/` (directory structure)

- [ ] **Step 1: Initialize git repo**

```bash
cd ~/git/flint-landing-page
git init
git branch -M main
```

- [ ] **Step 2: Create assets directory structure**

```bash
mkdir -p ~/git/flint-landing-page/assets/screenshots
```

- [ ] **Step 3: Copy logo and mascot from flint repo**

```bash
cp ~/git/flint/docs/flint_logo.png ~/git/flint-landing-page/assets/
cp ~/git/flint/docs/flint_mascot.png ~/git/flint-landing-page/assets/
```

- [ ] **Step 4: Copy all 16 screenshots (2x)**

```bash
cp ~/git/flint/docs/screenshots/2x/*.png ~/git/flint-landing-page/assets/screenshots/
```

- [ ] **Step 5: Verify assets are in place**

```bash
ls ~/git/flint-landing-page/assets/
# Expected: flint_logo.png  flint_mascot.png  screenshots/

ls ~/git/flint-landing-page/assets/screenshots/ | wc -l
# Expected: 16
```

- [ ] **Step 6: Create README**

```bash
cat > ~/git/flint-landing-page/README.md << 'EOF'
# Flint Landing Page

Landing page for the Flint portable cybersecurity platform.

Static HTML + Tailwind CSS. No build step. Deploy via GitHub Pages.

## Development

Open `index.html` in a browser. No server required.

## Deploy

Push to `main` branch. Enable GitHub Pages from repo settings (root of main branch).
EOF
```

- [ ] **Step 7: Commit**

```bash
cd ~/git/flint-landing-page
git add .
git commit -m "chore: initialize repo with assets and README"
```

---

## Task 2: HTML skeleton + CDN head

**Files:**
- Create: `~/git/flint-landing-page/index.html`

- [ ] **Step 1: Create index.html with full head block**

Create `~/git/flint-landing-page/index.html` with this content:

```html
<!DOCTYPE html>
<html lang="en" class="scroll-smooth">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Flint — Portable Cybersecurity Hub</title>
  <meta name="description" content="Flint is a portable offensive security platform. 50+ tools for WiFi, network, Bluetooth, and IR. Coming soon." />

  <!-- Fonts -->
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link href="https://fonts.googleapis.com/css2?family=Orbitron:wght@400;600;700;900&family=JetBrains+Mono:wght@300;400;500;700&display=swap" rel="stylesheet" />

  <!-- Tailwind CDN -->
  <script src="https://cdn.tailwindcss.com"></script>
  <script>
    tailwind.config = {
      theme: {
        extend: {
          colors: {
            void:      '#070810',
            primary:   '#0D0D1A',
            secondary: '#13141F',
            elevated:  '#1A1B28',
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
              300: '#66FFE0',
              400: '#33FFD6',
              500: '#00FFCC',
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
          boxShadow: {
            'cyan-sm': '0 0 8px rgba(0,255,204,0.4)',
            'cyan-md': '0 0 16px rgba(0,255,204,0.35), 0 0 32px rgba(0,255,204,0.15)',
            'cyan-lg': '0 0 24px rgba(0,255,204,0.5), 0 0 64px rgba(0,255,204,0.2)',
          },
        }
      }
    }
  </script>

  <!-- AOS -->
  <link rel="stylesheet" href="https://unpkg.com/aos@2.3.4/dist/aos.css" />

  <!-- Swiper -->
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swiper@11/swiper-bundle.min.css" />

  <style>
    body { background-color: #0D0D1A; }
    .cyan-glow-text { text-shadow: 0 0 8px rgba(0,255,204,0.6); }
    .swiper-pagination-bullet { background: #4E5070 !important; opacity: 1 !important; }
    .swiper-pagination-bullet-active { background: #00FFCC !important; }
    .swiper-button-next, .swiper-button-prev { color: #00FFCC !important; }
  </style>
</head>
<body class="font-mono text-stone-100 bg-primary">

  <!-- SECTIONS GO HERE -->

  <!-- Alpine.js -->
  <script defer src="https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js"></script>
  <!-- Swiper -->
  <script src="https://cdn.jsdelivr.net/npm/swiper@11/swiper-bundle.min.js"></script>
  <!-- AOS -->
  <script src="https://unpkg.com/aos@2.3.4/dist/aos.js"></script>
  <script>
    AOS.init({ duration: 600, once: true, easing: 'ease-out' });
  </script>
</body>
</html>
```

- [ ] **Step 2: Open in browser to verify fonts and Tailwind load**

Open `~/git/flint-landing-page/index.html` in a browser. The page should be blank but dark (`#0D0D1A` background). No console errors.

- [ ] **Step 3: Commit**

```bash
cd ~/git/flint-landing-page
git add index.html
git commit -m "feat: add HTML skeleton with CDN dependencies and Tailwind config"
```

---

## Task 3: Hero section

**Files:**
- Modify: `~/git/flint-landing-page/index.html` — replace `<!-- SECTIONS GO HERE -->` with hero + subsequent section placeholders

- [ ] **Step 1: Add hero section HTML**

Replace `<!-- SECTIONS GO HERE -->` in `index.html` with:

```html
  <!-- ═══════════════════════════════════════════
       HERO
  ═══════════════════════════════════════════ -->
  <section class="min-h-screen flex items-center bg-primary px-6 md:px-16 py-20">
    <div class="max-w-7xl mx-auto w-full flex flex-col md:flex-row items-center justify-between gap-12">

      <!-- Left: content -->
      <div class="flex-1 max-w-xl">

        <!-- Logo + wordmark -->
        <div class="flex items-center gap-4 mb-8" data-aos="fade-up">
          <img src="assets/flint_logo.png" alt="Flint logo" class="h-16 w-auto" />
          <span class="font-display font-black text-4xl text-cyan-500 tracking-widest cyan-glow-text">FLINT</span>
        </div>

        <!-- Tagline -->
        <h1 class="font-display font-bold text-3xl md:text-4xl text-stone-50 leading-tight mb-4" data-aos="fade-up" data-aos-delay="100">
          The portable<br/>cybersecurity hub.
        </h1>

        <!-- Subtitle -->
        <p class="font-mono text-stone-200 text-base md:text-lg leading-relaxed mb-8" data-aos="fade-up" data-aos-delay="200">
          50+ offensive security tools.<br/>One device. Pocket-sized.
        </p>

        <!-- Coming soon badge -->
        <div data-aos="fade-up" data-aos-delay="300">
          <span class="inline-block font-mono text-xs font-medium tracking-widest uppercase px-4 py-2 border border-cyan-500 text-cyan-500 rounded-sm"
                style="background: rgba(0,255,204,0.06);">
            Coming Soon
          </span>
        </div>
      </div>

      <!-- Right: mascot -->
      <div class="flex-shrink-0" data-aos="fade-left" data-aos-delay="200">
        <img src="assets/flint_mascot.png" alt="Flint mascot" class="w-56 md:w-72 drop-shadow-2xl" />
      </div>

    </div>
  </section>

  <!-- REMAINING SECTIONS GO HERE -->
```

- [ ] **Step 2: Open in browser and verify**

Open `index.html`. You should see:
- Dark background
- Flint logo + FLINT wordmark in cyan with glow
- Tagline in large Orbitron text
- Subtitle in JetBrains Mono
- "Coming Soon" badge with cyan border
- Mascot to the right (desktop) or below (mobile)
- Elements fade in on load via AOS

- [ ] **Step 3: Commit**

```bash
cd ~/git/flint-landing-page
git add index.html
git commit -m "feat: add hero section with logo, tagline, badge and mascot"
```

---

## Task 4: What is Flint section

**Files:**
- Modify: `~/git/flint-landing-page/index.html` — replace `<!-- REMAINING SECTIONS GO HERE -->`

- [ ] **Step 1: Add about section HTML**

Replace `<!-- REMAINING SECTIONS GO HERE -->` with:

```html
  <!-- ═══════════════════════════════════════════
       ABOUT
  ═══════════════════════════════════════════ -->
  <section class="py-24 px-6 md:px-16 bg-secondary">
    <div class="max-w-7xl mx-auto flex flex-col md:flex-row items-center gap-16">

      <!-- Left: text -->
      <div class="flex-1 max-w-lg">
        <p class="font-mono text-xs text-cyan-500 tracking-widest uppercase mb-3" data-aos="fade-up">
          // about
        </p>
        <h2 class="font-display font-bold text-3xl text-stone-50 leading-tight mb-6" data-aos="fade-up" data-aos-delay="100">
          One device.<br/>Every tool.
        </h2>
        <p class="font-mono text-stone-200 text-sm leading-loose mb-8" data-aos="fade-up" data-aos-delay="200">
          Flint is a portable offensive security platform built for the
          M5Stack CardputerZero. A curated hub of 50+ tools for WiFi,
          network, Bluetooth, and IR — all running from your pocket.
        </p>
        <p class="font-mono text-stone-400 text-xs tracking-wide" data-aos="fade-up" data-aos-delay="300">
          <span class="text-stone-600">// </span>github.com/flintdevices/flint
          <span class="ml-2 text-stone-600">— coming soon</span>
        </p>
      </div>

      <!-- Right: device screenshot -->
      <div class="flex-1 flex justify-center" data-aos="fade-left" data-aos-delay="150">
        <div class="relative">
          <!-- Device frame -->
          <div class="border border-stone-700 rounded p-2"
               style="box-shadow: 0 0 24px rgba(0,255,204,0.08);">
            <img src="assets/screenshots/01_home_carousel.png"
                 alt="Flint home screen"
                 class="rounded-sm w-80 md:w-96 block" />
          </div>
          <!-- Subtle glow dot -->
          <div class="absolute -bottom-3 left-1/2 -translate-x-1/2 w-24 h-1 rounded-full"
               style="background: radial-gradient(ellipse, rgba(0,255,204,0.3) 0%, transparent 70%);"></div>
        </div>
      </div>

    </div>
  </section>

  <!-- REMAINING SECTIONS GO HERE -->
```

- [ ] **Step 2: Open in browser and verify**

Open `index.html`. Scrolling down from hero you should see:
- Dark secondary background (`#13141F`)
- `// about` tag in cyan
- Title + body text in correct fonts
- Screenshot inside a stone-bordered device frame with subtle cyan glow
- GitHub line in muted color with "coming soon"

- [ ] **Step 3: Commit**

```bash
cd ~/git/flint-landing-page
git add index.html
git commit -m "feat: add about section with device screenshot frame"
```

---

## Task 5: Tool categories section

**Files:**
- Modify: `~/git/flint-landing-page/index.html` — replace `<!-- REMAINING SECTIONS GO HERE -->`

- [ ] **Step 1: Add tool categories section HTML**

Replace `<!-- REMAINING SECTIONS GO HERE -->` with:

```html
  <!-- ═══════════════════════════════════════════
       TOOL CATEGORIES
  ═══════════════════════════════════════════ -->
  <section class="py-24 px-6 md:px-16 bg-primary">
    <div class="max-w-7xl mx-auto">

      <p class="font-mono text-xs text-cyan-500 tracking-widest uppercase mb-3" data-aos="fade-up">
        // tools
      </p>
      <h2 class="font-display font-bold text-3xl text-stone-50 leading-tight mb-3" data-aos="fade-up" data-aos-delay="100">
        Built for the field.
      </h2>
      <p class="font-mono text-stone-200 text-sm leading-loose mb-12 max-w-xl" data-aos="fade-up" data-aos-delay="150">
        Every tool a maker or security enthusiast needs, packaged and ready.
      </p>

      <!-- Grid -->
      <div class="grid grid-cols-2 md:grid-cols-4 gap-4">

        <!-- WiFi -->
        <div class="group border border-stone-700 bg-elevated rounded p-6 transition-all duration-200 hover:border-cyan-500 cursor-default"
             style="transition: box-shadow 200ms;"
             onmouseenter="this.style.boxShadow='0 0 16px rgba(0,255,204,0.12)'"
             onmouseleave="this.style.boxShadow='none'"
             data-aos="fade-up" data-aos-delay="0">
          <svg class="w-7 h-7 text-cyan-500 mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5">
            <path stroke-linecap="round" stroke-linejoin="round" d="M8.288 15.038a5.25 5.25 0 017.424 0M5.106 11.856c3.807-3.808 9.98-3.808 13.788 0M1.924 8.674c5.565-5.565 14.587-5.565 20.152 0M12 20.25h.008v.008H12v-.008z"/>
          </svg>
          <div class="font-display font-bold text-sm text-stone-50 tracking-wide mb-1">WiFi</div>
          <div class="font-mono text-xs text-stone-400">27 tools</div>
        </div>

        <!-- Network -->
        <div class="group border border-stone-700 bg-elevated rounded p-6 transition-all duration-200 hover:border-cyan-500 cursor-default"
             onmouseenter="this.style.boxShadow='0 0 16px rgba(0,255,204,0.12)'"
             onmouseleave="this.style.boxShadow='none'"
             data-aos="fade-up" data-aos-delay="50">
          <svg class="w-7 h-7 text-cyan-500 mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5">
            <path stroke-linecap="round" stroke-linejoin="round" d="M12 21a9.004 9.004 0 008.716-6.747M12 21a9.004 9.004 0 01-8.716-6.747M12 21c2.485 0 4.5-4.03 4.5-9S14.485 3 12 3m0 18c-2.485 0-4.5-4.03-4.5-9S9.515 3 12 3m0 0a8.997 8.997 0 017.843 4.582M12 3a8.997 8.997 0 00-7.843 4.582m15.686 0A11.953 11.953 0 0112 10.5c-2.998 0-5.74-1.1-7.843-2.918m15.686 0A8.959 8.959 0 0121 12c0 .778-.099 1.533-.284 2.253"/>
          </svg>
          <div class="font-display font-bold text-sm text-stone-50 tracking-wide mb-1">Network</div>
          <div class="font-mono text-xs text-stone-400">19 tools</div>
        </div>

        <!-- Bluetooth -->
        <div class="group border border-stone-700 bg-elevated rounded p-6 transition-all duration-200 hover:border-cyan-500 cursor-default"
             onmouseenter="this.style.boxShadow='0 0 16px rgba(0,255,204,0.12)'"
             onmouseleave="this.style.boxShadow='none'"
             data-aos="fade-up" data-aos-delay="100">
          <svg class="w-7 h-7 text-cyan-500 mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5">
            <path stroke-linecap="round" stroke-linejoin="round" d="M8.288 15.038a5.25 5.25 0 017.424 0M5.106 11.856c3.807-3.808 9.98-3.808 13.788 0M1.924 8.674c5.565-5.565 14.587-5.565 20.152 0M12 20.25h.008v.008H12v-.008z"/>
          </svg>
          <div class="font-display font-bold text-sm text-stone-50 tracking-wide mb-1">Bluetooth</div>
          <div class="font-mono text-xs text-stone-400">5 tools</div>
        </div>

        <!-- IR -->
        <div class="group border border-stone-700 bg-elevated rounded p-6 transition-all duration-200 hover:border-cyan-500 cursor-default"
             onmouseenter="this.style.boxShadow='0 0 16px rgba(0,255,204,0.12)'"
             onmouseleave="this.style.boxShadow='none'"
             data-aos="fade-up" data-aos-delay="150">
          <svg class="w-7 h-7 text-cyan-500 mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5">
            <path stroke-linecap="round" stroke-linejoin="round" d="M9.348 14.651a3.75 3.75 0 010-5.303m5.304 0a3.75 3.75 0 010 5.303m-7.425 2.122a6.75 6.75 0 010-9.546m9.546 0a6.75 6.75 0 010 9.546M5.106 18.394c-3.807-3.807-3.807-9.98 0-13.788m13.788 0c3.807 3.807 3.807 9.98 0 13.788M12 12h.008v.008H12V12z"/>
          </svg>
          <div class="font-display font-bold text-sm text-stone-50 tracking-wide mb-1">IR</div>
          <div class="font-mono text-xs text-stone-400">1 tool</div>
        </div>

        <!-- System -->
        <div class="group border border-stone-700 bg-elevated rounded p-6 transition-all duration-200 hover:border-cyan-500 cursor-default"
             onmouseenter="this.style.boxShadow='0 0 16px rgba(0,255,204,0.12)'"
             onmouseleave="this.style.boxShadow='none'"
             data-aos="fade-up" data-aos-delay="0">
          <svg class="w-7 h-7 text-cyan-500 mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5">
            <path stroke-linecap="round" stroke-linejoin="round" d="M9 17.25v1.007a3 3 0 01-.879 2.122L7.5 21h9l-.621-.621A3 3 0 0115 18.257V17.25m6-12V15a2.25 2.25 0 01-2.25 2.25H5.25A2.25 2.25 0 013 15V5.25m18 0A2.25 2.25 0 0018.75 3H5.25A2.25 2.25 0 003 5.25m18 0H3"/>
          </svg>
          <div class="font-display font-bold text-sm text-stone-50 tracking-wide mb-1">System</div>
          <div class="font-mono text-xs text-stone-400">5 tools</div>
        </div>

        <!-- Shell Tools -->
        <div class="group border border-stone-700 bg-elevated rounded p-6 transition-all duration-200 hover:border-cyan-500 cursor-default"
             onmouseenter="this.style.boxShadow='0 0 16px rgba(0,255,204,0.12)'"
             onmouseleave="this.style.boxShadow='none'"
             data-aos="fade-up" data-aos-delay="50">
          <svg class="w-7 h-7 text-cyan-500 mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5">
            <path stroke-linecap="round" stroke-linejoin="round" d="M6.75 7.5l3 2.25-3 2.25m4.5 0h3m-9 8.25h13.5A2.25 2.25 0 0021 18V6a2.25 2.25 0 00-2.25-2.25H5.25A2.25 2.25 0 003 6v12a2.25 2.25 0 002.25 2.25z"/>
          </svg>
          <div class="font-display font-bold text-sm text-stone-50 tracking-wide mb-1">Shell Tools</div>
          <div class="font-mono text-xs text-stone-400">wraps any binary</div>
        </div>

        <!-- Games -->
        <div class="group border border-stone-700 bg-elevated rounded p-6 transition-all duration-200 hover:border-cyan-500 cursor-default"
             onmouseenter="this.style.boxShadow='0 0 16px rgba(0,255,204,0.12)'"
             onmouseleave="this.style.boxShadow='none'"
             data-aos="fade-up" data-aos-delay="100">
          <svg class="w-7 h-7 text-cyan-500 mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5">
            <path stroke-linecap="round" stroke-linejoin="round" d="M14.25 6.087c0-.355.186-.676.401-.959.221-.29.349-.634.349-1.003 0-1.036-1.007-1.875-2.25-1.875s-2.25.84-2.25 1.875c0 .369.128.713.349 1.003.215.283.401.604.401.959v0a.64.64 0 01-.657.643 48.39 48.39 0 01-4.163-.3c.186 1.613.293 3.25.315 4.907a.656.656 0 01-.658.663v0c-.355 0-.676-.186-.959-.401a1.647 1.647 0 00-1.003-.349c-1.036 0-1.875 1.007-1.875 2.25s.84 2.25 1.875 2.25c.369 0 .713-.128 1.003-.349.283-.215.604-.401.959-.401v0c.31 0 .555.26.532.57a48.039 48.039 0 01-.642 5.056c1.518.19 3.058.309 4.616.354a.64.64 0 00.657-.643v0c0-.355-.186-.676-.401-.959a1.647 1.647 0 01-.349-1.003c0-1.035 1.008-1.875 2.25-1.875 1.243 0 2.25.84 2.25 1.875 0 .369-.128.713-.349 1.003-.215.283-.4.604-.4.959v0c0 .333.277.599.61.58a48.1 48.1 0 005.427-.63 48.05 48.05 0 00.582-4.717.532.532 0 00-.533-.57v0c-.355 0-.676.186-.959.401-.29.221-.634.349-1.003.349-1.035 0-1.875-1.007-1.875-2.25s.84-2.25 1.875-2.25c.37 0 .713.128 1.003.349.283.215.604.401.959.401v0a.656.656 0 00.658-.663 48.422 48.422 0 00-.37-5.36c-1.886.342-3.81.574-5.766.689a.578.578 0 01-.61-.58v0z"/>
          </svg>
          <div class="font-display font-bold text-sm text-stone-50 tracking-wide mb-1">Games</div>
          <div class="font-mono text-xs text-stone-400">3 tools</div>
        </div>

        <!-- JS Runner -->
        <div class="group border border-stone-700 bg-elevated rounded p-6 transition-all duration-200 hover:border-cyan-500 cursor-default"
             onmouseenter="this.style.boxShadow='0 0 16px rgba(0,255,204,0.12)'"
             onmouseleave="this.style.boxShadow='none'"
             data-aos="fade-up" data-aos-delay="150">
          <svg class="w-7 h-7 text-cyan-500 mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5">
            <path stroke-linecap="round" stroke-linejoin="round" d="M17.25 6.75L22.5 12l-5.25 5.25m-10.5 0L1.5 12l5.25-5.25m7.5-3l-4.5 16.5"/>
          </svg>
          <div class="font-display font-bold text-sm text-stone-50 tracking-wide mb-1">JS Runner</div>
          <div class="font-mono text-xs text-stone-400">1 tool</div>
        </div>

      </div>
    </div>
  </section>

  <!-- REMAINING SECTIONS GO HERE -->
```

- [ ] **Step 2: Open in browser and verify**

Scroll to tools section. You should see:
- 8 cards in a 4-column grid (desktop) / 2-column grid (mobile)
- Each card: cyan SVG icon, white category name, muted tool count
- Hover produces cyan border + subtle glow
- Cards animate in via AOS

- [ ] **Step 3: Commit**

```bash
cd ~/git/flint-landing-page
git add index.html
git commit -m "feat: add tool categories grid section"
```

---

## Task 6: Screenshots carousel section

**Files:**
- Modify: `~/git/flint-landing-page/index.html` — replace `<!-- REMAINING SECTIONS GO HERE -->`

- [ ] **Step 1: Add screenshots section HTML**

Replace `<!-- REMAINING SECTIONS GO HERE -->` with:

```html
  <!-- ═══════════════════════════════════════════
       SCREENSHOTS
  ═══════════════════════════════════════════ -->
  <section class="py-24 px-6 md:px-16" style="background: #0F1018;">
    <div class="max-w-7xl mx-auto">

      <p class="font-mono text-xs text-cyan-500 tracking-widest uppercase mb-3" data-aos="fade-up">
        // in action
      </p>
      <h2 class="font-display font-bold text-3xl text-stone-50 leading-tight mb-12" data-aos="fade-up" data-aos-delay="100">
        See it running.
      </h2>

      <!-- Swiper -->
      <div class="swiper screenshots-swiper" data-aos="fade-up" data-aos-delay="150">
        <div class="swiper-wrapper">

          <div class="swiper-slide">
            <img src="assets/screenshots/01_home_carousel.png" alt="Home" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">HOME</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/02_category_wifi.png" alt="WiFi category" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">WIFI CATEGORY</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/03_category_net.png" alt="Network category" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">NETWORK CATEGORY</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/04_shell_tools_submenu.png" alt="Shell tools" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">SHELL TOOLS</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/05_param_ping.png" alt="Ping params" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">PING — PARAMS</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/06_param_nmap.png" alt="Nmap params" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">NMAP — PARAMS</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/07_param_airodump.png" alt="Airodump params" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">AIRODUMP — PARAMS</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/08_param_deauth.png" alt="Deauth params" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">DEAUTH — PARAMS</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/09_param_bleah.png" alt="Bleah params" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">BLEAH — PARAMS</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/10_output_ping.png" alt="Ping output" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">PING — OUTPUT</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/11_rich_ping_stats.png" alt="Ping stats" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">PING — STATS</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/12_rich_ping_chart.png" alt="Ping chart" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">PING — CHART</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/13_wifi_scan.png" alt="WiFi scan" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">WIFI SCAN</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/14_sysmon_dashboard.png" alt="Sysmon" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">SYS MONITOR</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/15_settings.png" alt="Settings" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">SETTINGS</p>
          </div>
          <div class="swiper-slide">
            <img src="assets/screenshots/16_about.png" alt="About" class="w-full rounded-sm border border-stone-800" />
            <p class="font-mono text-xs text-stone-400 mt-3 text-center tracking-wide">ABOUT</p>
          </div>

        </div>
        <div class="swiper-pagination mt-6"></div>
        <div class="swiper-button-prev"></div>
        <div class="swiper-button-next"></div>
      </div>

    </div>
  </section>

  <!-- REMAINING SECTIONS GO HERE -->
```

- [ ] **Step 2: Initialize Swiper in the script block**

Find the `<script>` block at the bottom of `index.html` (after AOS.init) and add:

```js
    new Swiper('.screenshots-swiper', {
      slidesPerView: 1.2,
      spaceBetween: 16,
      centeredSlides: false,
      loop: true,
      autoplay: { delay: 4000, disableOnInteraction: true, pauseOnMouseEnter: true },
      pagination: { el: '.swiper-pagination', clickable: true },
      navigation: { nextEl: '.swiper-button-next', prevEl: '.swiper-button-prev' },
      breakpoints: {
        768:  { slidesPerView: 2, spaceBetween: 20 },
        1024: { slidesPerView: 3, spaceBetween: 24 },
      },
    });
```

- [ ] **Step 3: Open in browser and verify**

Scroll to screenshots section. You should see:
- Dark background (`#0F1018`)
- Swiper carousel with screenshots visible
- 3 slides on desktop, 1.2 on mobile (peek)
- Cyan prev/next arrows
- Pagination dots (cyan for active)
- Autoplay every 4s, pauses on hover
- Touch/drag works on mobile

- [ ] **Step 4: Commit**

```bash
cd ~/git/flint-landing-page
git add index.html
git commit -m "feat: add screenshots carousel with Swiper.js"
```

---

## Task 7: Footer section

**Files:**
- Modify: `~/git/flint-landing-page/index.html` — replace `<!-- REMAINING SECTIONS GO HERE -->`

- [ ] **Step 1: Add footer HTML**

Replace `<!-- REMAINING SECTIONS GO HERE -->` with:

```html
  <!-- ═══════════════════════════════════════════
       FOOTER
  ═══════════════════════════════════════════ -->
  <footer class="border-t border-stone-800 py-10 px-6 md:px-16" style="background: #070810;">
    <div class="max-w-7xl mx-auto flex flex-col md:flex-row items-center justify-between gap-6">

      <!-- Left: logo + name -->
      <div class="flex items-center gap-3">
        <img src="assets/flint_logo.png" alt="Flint" class="h-8 w-auto opacity-80" />
        <span class="font-mono text-xs text-stone-400 tracking-wide">
          FLINT — Offensive Security Firmware
        </span>
      </div>

      <!-- Right: links -->
      <div class="flex items-center gap-6">
        <!-- GitHub (grayed, coming soon) -->
        <span class="font-mono text-xs text-stone-600 tracking-wide cursor-default select-none"
              title="Coming soon">
          github <!-- coming soon -->
        </span>
        <!-- Email -->
        <a href="mailto:mjunior2305@gmail.com"
           class="font-mono text-xs text-stone-400 hover:text-cyan-500 transition-colors duration-150 tracking-wide">
          mjunior2305@gmail.com
        </a>
      </div>

    </div>

    <!-- Bottom tag -->
    <div class="max-w-7xl mx-auto mt-6 pt-6 border-t border-stone-900 text-center">
      <span class="font-mono text-xs text-stone-600 tracking-widest uppercase">
        Built for the M5Stack CardputerZero · Coming Soon
      </span>
    </div>
  </footer>
```

- [ ] **Step 2: Open in browser and verify**

Scroll to the footer. You should see:
- Very dark background (`#070810`)
- Left: logo + "FLINT — Offensive Security Firmware" in muted text
- Right: grayed "github — coming soon" + clickable email
- Bottom: "Built for the M5Stack CardputerZero · Coming Soon" in very muted caps
- No broken layout on mobile (stacks vertically)

- [ ] **Step 3: Commit**

```bash
cd ~/git/flint-landing-page
git add index.html
git commit -m "feat: add footer with logo, links and device tagline"
```

---

## Task 8: Polish — mobile responsiveness and visual QA

**Files:**
- Modify: `~/git/flint-landing-page/index.html` — targeted fixes only

- [ ] **Step 1: Test at 375px width (iPhone SE)**

Open Chrome DevTools → toggle device toolbar → select iPhone SE (375px).

Check each section:
- Hero: mascot renders below text, not overlapping. Badge visible.
- About: screenshot frame doesn't overflow viewport.
- Tools grid: 2 columns, no overflow.
- Carousel: 1.2 slides visible, arrows don't overlap content.
- Footer: stacks vertically, email readable.

Fix any overflow or layout issues found.

- [ ] **Step 2: Test at 768px (tablet)**

Check:
- Hero: two-column layout kicks in at md breakpoint.
- Tools grid: 4 columns or acceptable 2-column.
- Carousel: 2 slides visible.

Fix any issues.

- [ ] **Step 3: Verify AOS animations**

Reload the page. All sections should animate in on scroll with fade-up. No elements should flash/jump.

If elements are invisible on initial load (AOS hides them before scroll), verify `data-aos` attributes are present and `AOS.init({ once: true })` is set.

- [ ] **Step 4: Verify Swiper autoplay and loop**

Watch the carousel for 10 seconds. Slides should advance automatically. Hover should pause. Click next/prev arrows. Drag on mobile.

- [ ] **Step 5: Commit any fixes**

```bash
cd ~/git/flint-landing-page
git add index.html
git commit -m "fix: mobile layout and animation polish"
```

---

## Task 9: GitHub Pages deployment

**Files:**
- No code changes. Infrastructure setup only.

- [ ] **Step 1: Create GitHub repo**

On GitHub, create a new public repository named `flint-landing-page` under your account (or `flintdevices` org if available).

- [ ] **Step 2: Add remote and push**

```bash
cd ~/git/flint-landing-page
git remote add origin git@github.com:<YOUR_USERNAME>/flint-landing-page.git
git push -u origin main
```

Replace `<YOUR_USERNAME>` with your GitHub username.

- [ ] **Step 3: Enable GitHub Pages**

In the repo on GitHub:
- Go to **Settings → Pages**
- Source: **Deploy from a branch**
- Branch: `main` / `/ (root)`
- Click **Save**

- [ ] **Step 4: Verify deployment**

Wait ~60 seconds. Visit `https://<YOUR_USERNAME>.github.io/flint-landing-page/`.

Check:
- Page loads with correct fonts (Orbitron + JetBrains Mono)
- Assets load (logo, mascot, screenshots)
- No 404s in browser console
- Swiper carousel works
- AOS animations trigger on scroll

If assets return 404, verify paths in `index.html` are relative (e.g., `assets/flint_logo.png`, not `/assets/flint_logo.png`).

---

## Checklist — Spec Coverage

| Spec requirement | Task |
|-----------------|------|
| Tailwind CDN + custom theme | Task 2 |
| Alpine.js | Task 2 (included in head) |
| Swiper.js carousel | Task 6 |
| AOS scroll animations | Tasks 2, 3, 4, 5, 6 |
| Orbitron + JetBrains Mono fonts | Task 2 |
| Hero: logo + wordmark + tagline + badge + mascot | Task 3 |
| About: text + device screenshot frame | Task 4 |
| Tool categories: 8-card grid | Task 5 |
| Screenshots: 16-slide Swiper carousel | Task 6 |
| Footer: logo + email + GitHub placeholder + tagline | Task 7 |
| Mobile responsive (375px, 768px, 1024px+) | Task 8 |
| GitHub Pages deploy | Task 9 |
| Assets copied from flint repo | Task 1 |
