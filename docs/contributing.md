# Contributing

## Quick orientation

Flint is offensive security firmware for the M5Stack CardputerZero (and RPi 3B), written in Python.
The stack has a pygame emulator for development — no hardware needed to start contributing.

```
Display → Input → Shell → HAL → Core → Web → Tools
```

Tools live in `tools/` and are auto-discovered by the registry. Most contributions are new tools.

---

## Picking something to work on

Browse the [Feature Roadmap](roadmap-features.md) — every `🔲 Planejado` row is open.
The roadmap covers 22 categories (WiFi, BLE, NFC, BadUSB, GPS, SDR, and more) with ~283 features
sourced from ESP32Marauder, Bruce, and Raspyjack as reference implementations.

1. Find a feature you want to implement
2. Open (or claim) the corresponding GitHub issue
3. Fork, implement, open a PR

If no issue exists for the feature yet, open one first (see [Reporting a bug](#reporting-a-bug) for the format — feature requests follow the same process with the `enhancement` label).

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
    def on_key(self, ctx, key): pass   # UP/DOWN/LEFT/RIGHT/OK/KEY1-5/BACK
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
- [ ] Tool id matches `[a-z0-9_]{1,32}`
- [ ] `deinit` is idempotent
- [ ] No blocking calls in `init` (use worker threads)
- [ ] New HAL functions have a corresponding mock
- [ ] PR description references the issue (`Closes #123`)

---

## Reporting a bug

If you found a bug but don't want to fix it yourself, open a GitHub issue with:

**Title:** `[bug] short description of the problem`

**Body:**

```
**Environment**
- Target: emulator / CardputerZero / RPi 3B
- OS: (host OS if emulator, or hardware revision)
- Flint commit: (git rev-parse --short HEAD)

**Steps to reproduce**
1. ...
2. ...

**Expected behavior**
...

**Actual behavior**
...

**Logs / screenshots**
(paste relevant output or attach screenshot)
```

Use the `bug` label. If the bug is a security issue, do not open a public issue — email the maintainers directly.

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
make release VERSION=1.2.3
git push origin develop
# open a PR from develop → main, merge, then:
git push origin main v1.2.3
```

GitHub Actions builds and publishes the `.deb` automatically when a `v*.*.*`
tag is pushed to `main`.

---

## Developer tooling: `/port` command

The `/port` slash command in Claude Code guides you through porting a feature from
ESP32Marauder, Bruce, or Raspyjack into Flint. It enforces architecture constraints,
TDD gates, and the full four-phase workflow automatically.

**Usage:** Type `/port` in Claude Code, then paste your roadmap row when prompted.

The command lives at `.claude/commands/port.md` in this repository.
The porting skill lives at `~/.claude/skills/port-to-flint/` (personal, not in repo).
