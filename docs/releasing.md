# Releasing

Flint uses a `.deb`-based distribution built by GitHub Actions. A single `make release` command handles the entire version bump and tagging flow; CI does the rest.

---

## Prerequisites

- Write access to the `flintdevices/flint` repository
- `git push` access (tag push triggers the build)

---

## Release flow

### 1. Make sure main is clean and tests pass

```bash
git checkout main
git pull
make test && make lint
```

### 2. Generate release notes

```bash
make changelog VERSION=1.2.3
```

This opens Claude Code with the `/changelog` skill, which:
1. Reads commits since the last tag
2. Generates bilingual (PT+EN) release notes grouped by tool
3. Shows a preview for you to confirm or edit
4. Injects the block into `CHANGELOG.md` and creates a commit

Review the generated `CHANGELOG.md` entry before proceeding.

### 3. Bump version, commit, and tag

```bash
make release VERSION=1.2.3
```

This single command:
1. Updates `version = "..."` in `pyproject.toml`
2. Commits with `chore(release): bump version to 1.2.3`
3. Creates the `v1.2.3` tag locally

### 4. Push

```bash
git push origin main v1.2.3
```

Pushing the tag triggers the GitHub Actions release workflow.

### 5. GitHub Actions takes over

The [release workflow](.github/workflows/release.yml) runs automatically:

1. Checks out the code at the tag
2. Extracts the version from the tag name (`v1.2.3` → `1.2.3`)
3. Runs `make deb DEB_VERSION=1.2.3`
4. Creates a GitHub Release and uploads `flint_1.2.3_all.deb` as an artifact

Monitor progress at: `https://github.com/flintdevices/flint/actions`

---

## What the `.deb` contains

| Path | Contents |
|---|---|
| `/opt/flint/` | Source tree (`flint/`, `tools/`, `pyproject.toml`, `flint.desktop`) |
| `/opt/flint/.venv/` | Python venv created by `postinst` at install time |
| `/usr/local/bin/flint` | Shell wrapper that sets `FLINT_TARGET` and invokes the venv |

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
