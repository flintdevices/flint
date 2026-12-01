"""Guards the exact bug found on real hardware 2026-12-01 (issue #224 follow-up):
tools/nfc/assets/mifare_classic_system_keys.txt was never declared in
pyproject.toml's [tool.setuptools.package-data], so `pip install` silently
dropped it from the installed wheel -- `make test`/mock-HAL tests read the
file straight off disk and never noticed, but a real deploy's installed
package raised FileNotFoundError the moment a user touched a card. This
checks every tools/<category>/assets/ directory's files are covered by a
package-data glob, so a new asset file can't ship broken the same way.
"""
from __future__ import annotations

import tomllib
from fnmatch import fnmatch
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent


def _package_data() -> dict[str, list[str]]:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    return data["tool"]["setuptools"]["package-data"]


def test_every_tools_assets_file_is_covered_by_package_data():
    package_data = _package_data()
    missing = []
    for assets_dir in sorted((REPO_ROOT / "tools").glob("*/assets")):
        pkg = f"tools.{assets_dir.parent.name}"
        patterns = package_data.get(pkg, [])
        for f in sorted(assets_dir.rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(assets_dir.parent).as_posix()
            if not any(fnmatch(rel, pat) for pat in patterns):
                missing.append(f"{pkg}: {rel} (declared patterns: {patterns})")
    assert not missing, (
        "These tools/*/assets files are not covered by any "
        "[tool.setuptools.package-data] glob, so `pip install` drops them "
        "from the real package -- add a matching pattern:\n" + "\n".join(missing)
    )
