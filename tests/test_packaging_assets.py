"""Guards the exact bug found on real hardware 2026-12-01 (issue #224 follow-up):
tools/nfc/assets/mifare_classic_system_keys.txt was never declared in
pyproject.toml's [tool.setuptools.package-data], so `pip install` silently
dropped it from the installed wheel -- `make test`/mock-HAL tests read the
file straight off disk and never noticed, but a real deploy's installed
package raised FileNotFoundError the moment a user touched a card. This
checks every non-.py file under tools/<category>/ (assets/, shell_tools/*.yaml,
or a loose file like tools/bluetooth/ble_scan.yaml) is covered by a
package-data glob, so a new data file can't ship broken the same way --
confirmed on real hardware again 2026-12-11 (device_finder CLI test):
tools/bluetooth/ble_scan.yaml had no package-data entry at all, so
list_schemas(include_shell=True) 500'd for every CLI tool invocation, not
just ble_scan's own.
"""
from __future__ import annotations

import tomllib
from fnmatch import fnmatch
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent


def _package_data() -> dict[str, list[str]]:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    return data["tool"]["setuptools"]["package-data"]


def test_every_tools_data_file_is_covered_by_package_data():
    package_data = _package_data()
    missing = []
    for category_dir in sorted((REPO_ROOT / "tools").iterdir()):
        if not category_dir.is_dir() or category_dir.name == "__pycache__":
            continue
        pkg = f"tools.{category_dir.name}"
        patterns = package_data.get(pkg, [])
        for f in sorted(category_dir.rglob("*")):
            if not f.is_file() or f.suffix in (".py", ".pyc", ".md"):
                continue
            if "__pycache__" in f.parts:
                continue
            rel = f.relative_to(category_dir).as_posix()
            if not any(fnmatch(rel, pat) for pat in patterns):
                missing.append(f"{pkg}: {rel} (declared patterns: {patterns})")
    assert not missing, (
        "These tools/*/ data files are not covered by any "
        "[tool.setuptools.package-data] glob, so `pip install` drops them "
        "from the real package -- add a matching pattern:\n" + "\n".join(missing)
    )
