# Releasing

Flint uses a `.deb`-based distribution built by GitHub Actions. Releases are
cut from `develop`, tagged immediately (that's what triggers the build), and
brought into `main`'s history through a PR — `main` is protected and never
receives a direct push, release included.

---

## Prerequisites

- Write access to the `flintdevices/flint` repository
- `git push` access (tag push triggers the build)
- the `gh` CLI, authenticated (`make ship` uses it to open the release PR)

---

## Release flow

### 1. Make sure develop is clean and tests pass

```bash
git checkout develop
git pull
make test && make lint
```

### 2. Ship it

```bash
make ship VERSION=1.2.3
```

This single command:
1. Runs `make changelog VERSION=1.2.3` — opens Claude Code with the
   `/changelog` skill, which reads commits since the last tag, generates
   bilingual (PT+EN) release notes grouped by tool, and commits the
   `CHANGELOG.md` update
2. Runs `make release VERSION=1.2.3` — bumps `version = "..."` in
   `pyproject.toml`, commits `chore(release): bump version to 1.2.3`, and
   creates the `v1.2.3` tag, all on `develop` (refuses to run from any other
   branch)
3. Pushes `develop` and the `v1.2.3` tag — **pushing the tag is what
   triggers the GitHub Actions release build**, independent of `main`
4. Opens a PR from `develop` into `main` via `gh pr create`, so main's
   history catches up with a review instead of a direct push

Review the generated `CHANGELOG.md` entry (step 1) before it's committed if
you're running the steps by hand instead of `make ship`.

### 3. Merge the release PR

Merge it with a **merge commit, not squash** — squashing would leave the
`v1.2.3` tag pointing at a commit no longer reachable from `main`'s history.

### 4. GitHub Actions takes over

The [release workflow](.github/workflows/release.yml) runs automatically as
soon as the tag is pushed in step 2 above (it does not wait for the PR to
merge):

1. Checks out the code at the tag
2. Extracts the version from the tag name (`v1.2.3` → `1.2.3`)
3. Runs `make deb DEB_VERSION=1.2.3`
4. Creates a GitHub Release and uploads `flint_1.2.3_all.deb` as an artifact

Monitor progress at: `https://github.com/flintdevices/flint/actions`

### Doing it by hand

If you want each step reviewable instead of running `make ship`:

```bash
git checkout develop && git pull
make changelog VERSION=1.2.3   # review the CHANGELOG.md diff
make release VERSION=1.2.3     # review pyproject.toml + the tag
git push origin develop v1.2.3
gh pr create --base main --head develop --title "release: v1.2.3"
```

---

## What the `.deb` contains

| Path | Contents |
|---|---|
| `/opt/flint/` | Source tree (`flint/`, `tools/`, `pyproject.toml`, `flint.desktop`) |
| `/opt/flint/.venv/` | Python venv created by `postinst` at install time |
| `/usr/bin/flint` | Shell wrapper that sets `FLINT_TARGET` and invokes the venv |

The `postinst` maintainer script runs `pip install /opt/flint` inside the venv after `dpkg -i` completes.

---

## Installing a release

```bash
curl -sSL https://raw.githubusercontent.com/flintdevices/flint/main/scripts/install.sh | sudo bash
```

Options:

| Flag | Effect |
|---|---|
| `--version=1.2.3` | Pin a specific release instead of latest |
| `--minimal` | Skip network tools (nmap, aircrack-ng, etc.) |
| `--dev` | Also install dev/test dependencies |
| `--target=emulator` | Set `FLINT_TARGET=emulator` in the wrapper |

---

## Building a `.deb` locally

```bash
make deb                        # uses version from pyproject.toml
make deb DEB_VERSION=0.0.0-test # override for testing
```

Output: `dist/flint_<VERSION>_all.deb`

Verify the artifact:

```bash
dpkg-deb --info dist/flint_0.0.0-test_all.deb
dpkg-deb --contents dist/flint_0.0.0-test_all.deb 2>/dev/null
```

---

## Versioning convention

Flint follows [Semantic Versioning](https://semver.org/):

- `MAJOR` — breaking change to the tool contract or HAL interface
- `MINOR` — new tools or features, backwards compatible
- `PATCH` — bug fixes

Version is stored in `pyproject.toml` under `[project] version`. The Makefile reads it automatically via `tomllib`.
