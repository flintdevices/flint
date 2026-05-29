from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.core.registry import Registry


@dataclass
class Dependency:
    name: str
    required: bool
    check: str | None = field(default=None)


def _dep_present(dep: Dependency) -> bool:
    if dep.check:
        try:
            result = subprocess.run(
                dep.check.split(),
                capture_output=True,
                timeout=5,
            )
            return result.returncode == 0
        except Exception:
            return False
    return shutil.which(dep.name) is not None


def collect_deps(
    registry: "Registry",
) -> tuple[list[Dependency], list[Dependency]]:
    """Return (missing_required, missing_optional) from all registered tools."""
    missing_required: list[Dependency] = []
    missing_optional: list[Dependency] = []

    seen: set[str] = set()
    for tool in registry.all():
        for dep in getattr(tool, "dependencies", []):
            if dep.name in seen:
                continue
            seen.add(dep.name)
            if not _dep_present(dep):
                if dep.required:
                    missing_required.append(dep)
                else:
                    missing_optional.append(dep)

    return missing_required, missing_optional
