# Contributing

## Quick orientation

Flint is security research firmware for the M5Stack CardputerZero (and RPi 3B), written in Python.
It is intended for authorized security testing, penetration testing on networks you own or have explicit written permission to test, and educational research.
The stack has a pygame emulator for development — no hardware needed to start contributing.

```
Display → Input → UI → Shell → HAL → Core → Web → Tools
```

Tools live in `tools/` and are auto-discovered by the registry. Most contributions are new tools.

By participating in this project you agree to follow the
[Code of Conduct](../CODE_OF_CONDUCT.md). Found a security vulnerability
instead of a regular bug? See [SECURITY.md](../SECURITY.md) — do not open a
public issue for it.

---

## Architecture decisions

Understanding the layer graph is required before writing any code. Each layer has a single responsibility and may only import from layers below it.

### Layer graph

```
tools/            — one @flint_tool class per file
    ↓ imports
flint/ui/         — widget library, screens, focus management, key hints
    ↓ imports
flint/display/    — PIL → framebuffer / pygame; color/spacing tokens; font loading
flint/hal/        — Wi-Fi, BT, IR, storage, system, device capabilities
flint/core/       — tool contract (@flint_tool), registry, FlintContext
```

`flint/shell/` sits beside `flint/ui/` and imports from it. It is the menu ↔ tool navigation state machine — not a UI component library.

### Where to put things

| What you're adding | Where it goes |
|---|---|
| New tool | `tools/<category>/<tool_id>.py` |
| Reusable widget | `flint/ui/widgets/` |
| Screen (param form, output view) | `flint/ui/screens/` |
| Drawing primitive (shaped component) | `flint/ui/primitives.py` |
| Color/spacing constant | `flint/display/theme.py` |
| HAL capability (hardware call) | `flint/hal/` — real + mock both required |
| Context property | `flint/core/context.py` |

### Key architectural decisions

| Decision | Rationale |
|---|---|
| `render_key_hints()` for all footer hints | Consistent placement, formatting, and keyboard-adaptive text across every tool |
| `FocusRing` for multi-element screens | Decouples focus state from widget rendering; prevents focus logic being duplicated in every tool |
| `ctx.capabilities.has_keyboard` | Cardputer has a full keyboard; other targets don't. Widgets must adapt — not assume |
| Widgets from `flint.ui.widgets` only | Prevents divergent implementations of Button/Modal/TextInput across tools |
| Drawing primitives in `flint.ui.primitives`, tokens in `flint.display.theme` | Display layer stays pure (tokens + PIL); UI layer owns semantic components |
| `argv: list[str]` only in `sys_exec` | No shell string → no injection. Structural guarantee, not a lint rule |
| Mock HAL first-class | Every HAL function must work with `FLINT_MOCK_HAL=1`. Tests run without hardware |
| `init()` < 16 ms | The display loop cannot block; slow ops go in worker threads |

---

## Picking something to work on

Browse the [Feature Roadmap](roadmap-features.md) — every `🔲 Planned` row is open.
The roadmap covers 19 categories (WiFi, BLE, NFC, BadKB, GPS, SDR, IR, RF, and more)
with over 100 features across all complexity levels.

1. Find a feature you want to implement
2. Open (or claim) the corresponding GitHub issue
3. Fork, implement, open a PR

If no issue exists for the feature yet, open one first using the
[Feature request](https://github.com/flintdevices/flint/issues/new?template=feature_request.yml)
template.

The **Good for First-Time Contributors** table in the roadmap lists low-complexity features
that require no new HAL work — a good place to start.

---

## Branch model

| Branch    | Purpose                                  |
|-----------|------------------------------------------|
| `main`    | Stable releases only — never push directly |
| `develop` | Integration branch — all PRs target here  |
| `feat/*`  | Feature branches cut from `develop`       |
| `fix/*`   | Bug-fix branches cut from `develop`       |

## Contributor workflow

1. Fork and clone
2. `make setup` — create venv, install deps, verify pygame
3. `make test` — all tests must be green before you start
4. Claim the GitHub issue (comment "I'll work on this")
5. Create a branch from `develop`: `git checkout -b feat/my-feature origin/develop`
6. Implement with TDD: write the test first, then the code
7. `make test && make lint` — both must pass
8. Open a PR **targeting `develop`** and referencing the issue (`Closes #123`)

> `main` is protected. PRs that target `main` directly will be redirected to `develop`.

### Running the emulator

```bash
make run        # pygame window, mock HAL — no hardware needed
make run-real   # CardputerZero or RPi 3B (requires hardware)
```

---

## Adding a tool

Most features map to a new tool file. The minimal contract:

```python
from flint.core.tool import flint_tool

@flint_tool
class MyTool:
    id = "my_tool"          # [a-z0-9_], max 32 chars
    name = "My Tool"
    category = "WiFi"
    icon = None

    def init(self, ctx): pass      # must return in < 16 ms — no blocking I/O
    def deinit(self, ctx): pass    # idempotent
    def render(self, draw, img): pass
    def on_key(self, ctx, key): pass   # UP/DOWN/LEFT/RIGHT/OK/TAB/KEY1-5 (keys 4–8)/BACK
```

For tools that wrap a Linux binary (nmap, aircrack-ng, etc.), use `ShellTool` — far less boilerplate:

```python
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool

@flint_tool
class NmapTool(ShellTool):
    id = "nmap_scan"
    tool_yaml = "tools/net/nmap.yaml"
```

Generate the YAML skeleton from the binary's `--help`:

```bash
python tools/scripts/gen_yaml.py nmap
```

Full guide: [tool-development.md](tool-development.md)

---

## Non-negotiable rules

- Hardware access only through the HAL (`flint_ctx` / `flint/hal/`). Never directly.
- `init()` must return in < 16 ms. Long operations go in a worker thread.
- `deinit()` is idempotent — called even if `init()` failed partially.
- Every new HAL function needs a real implementation **and** a mock (`FLINT_MOCK_HAL=1`). PRs without mocks are rejected.
- Subprocess calls use `argv: list[str]` only. No shell string interpolation, ever.
- User-visible text goes through `tr()` and every catalog stays in sync: run `make i18n-sync` after touching text. `make lint` (and CI) reject untranslated new strings.

### UI rules (non-negotiable)

- **Footer** — use `render_action_bar()` (screens with number-key actions 4–8) or `render_key_hints()` from `flint.ui.key_hints`, never both (ADR-0022). No hardcoded `"[OK] ..."` strings in tool render methods.
- **Widgets** — use `Button`, `TextInput`, `SelectField`, `Modal` from `flint.ui.widgets`. Do not re-implement these inline.
- **Focus** — use `FocusRing` from `flint.ui.focus` for any screen with more than one interactive element.
- **Device capabilities** — check `ctx.capabilities.has_keyboard` before assuming keyboard input is available. Pass `has_keyboard` to widgets that adapt their behavior (`TextInput`).
- **Layer boundaries** — drawing primitives (`draw_button`, `draw_badge`, etc.) come from `flint.ui.primitives`. Color/font tokens come from `flint.display.theme`. Never import drawing functions from `flint.display.theme`.
- **No re-implementation** — if a widget already exists, use it. PRs that duplicate existing UI components are rejected.

---

## Commit convention

```
feat(wifi): add deauth attack tool
fix(hal): handle monitor mode error on CYW43438
docs(tools): add tool development guide
chore(deps): update pillow
test(shell): add menu navigation tests
refactor(display): extract ScaledDraw to config module
```

Format: `type(scope): description`

---

## Code style

- `ruff` for linting (`make lint`)
- Line length: 100
- No comments unless the WHY is non-obvious
- No shell injection: always `argv: list[str]` in `sys_exec`

---

## PR checklist

- [ ] `make test` passes
- [ ] `make lint` passes
- [ ] New or changed user-visible text is wrapped in `tr()`, and `make i18n-sync` was run and the new entries translated (see [docs/i18n.md](i18n.md))
- [ ] Tool id matches `[a-z0-9_]{1,32}`
- [ ] `deinit` is idempotent
- [ ] No blocking calls in `init` (use worker threads)
- [ ] New HAL functions have a corresponding mock
- [ ] Key hints use `render_key_hints()` — no hardcoded hint strings
- [ ] Keyboard availability checked via `ctx.capabilities.has_keyboard` if relevant
- [ ] No UI components re-implemented inline (use `flint.ui.widgets`)
- [ ] PR description references the issue (`Closes #123`)

---

## Reporting a bug

If you found a bug but don't want to fix it yourself, open a GitHub issue
using the [Bug report](https://github.com/flintdevices/flint/issues/new?template=bug_report.yml)
template — it asks for the target, environment, flint version, repro steps,
and logs, and applies the `bug` label automatically.

If the bug is a **security vulnerability**, do not open a public issue — see
[SECURITY.md](../SECURITY.md).

---

## CI / Continuous Integration

Every push to `main` and `develop`, and every PR targeting those branches,
runs the CI pipeline automatically on GitHub Actions:

| Job    | Command                          | Must pass |
|--------|----------------------------------|-----------|
| `lint` | `ruff check .` + `mypy flint/ tools/` | Yes |
| `test` | `pytest tests/ -v`               | Yes       |

CI runs with `FLINT_MOCK_HAL=1` and a headless SDL driver — no hardware
or display required. A red CI means the PR will not be merged.

---

## Releasing a new version

See [releasing.md](releasing.md) for the full release workflow.

**TL;DR:**

```bash
# on develop, after all features are merged
make ship VERSION=1.2.3
```

This bumps the version, generates the changelog, pushes `develop` plus the
`v1.2.3` tag (which triggers the build), and opens the `develop` → `main`
release PR for you to merge.

---

## Developer tooling: `/port` command

The `/port` slash command in Claude Code guides you through porting a feature from
ESP32Marauder, Bruce, or Raspyjack into Flint. It enforces architecture constraints,
TDD gates, and the full four-phase workflow automatically.

**Usage:** Type `/port` in Claude Code, then paste your roadmap row when prompted.

The command lives at `.claude/commands/port.md` in this repository.
The porting skill lives at `~/.claude/skills/port-to-flint/` (personal, not in repo).

---

## Issue labels

**Priority uses exactly one of `critical`, `high`, `medium`, `low`.** There is no
other priority scale — do not invent or reuse a `tier-*`, `p0`/`p1`, or similar
label for priority. (`tier-1`/`tier-2`/`tier-3` existed briefly as a parallel
"buildable now vs. hardware-blocked" scale that always mirrored `high`/`medium`/`low`
1:1; it was removed as redundant — express the hardware-blocked reason with the
`hardware` label instead, see below.)

Labels are layered, not mutually exclusive — combine them:

| Axis | Labels | Notes |
|---|---|---|
| Kind | `bug`, `enhancement`, `feature`, `documentation`, `question` | What the issue *is* |
| Priority | `critical`, `high`, `medium`, `low` | How urgent it is — pick exactly one |
| Blocked reason | `hardware`, `new-hal` | Why it can't be built today, if applicable |
| Area | `hal`, `wifi`, `bluetooth`, `nfc`, `rf`, `ir`, `gps`, `net`, `hid`, `webui`, `ui`, `pixie`, `system`, `security`, `packaging`, `recon`, `attack`, `defense`, `exfil`, `evasion`, `utils`, `enterprise`, `sdr`, `games`, `others` | Subsystem/category |
| Tracking | `roadmap` | Tracked in the feature roadmap (vs. an ad-hoc bug/task) |

When filing or triaging an issue, set priority from this question: *does leaving
it unfixed compromise the core product experience now, or is it future-roadmap
work?* A bug affecting stability, security, or a shipped tool's correctness is at
least `high`; a roadmap feature not yet started is typically `medium`/`low` unless
explicitly prioritized for the next release.
