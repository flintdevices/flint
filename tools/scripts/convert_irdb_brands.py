#!/usr/bin/env python3
"""Extract power-off codes from Flipper IRDB repos, organized by brand.

Usage:
  python convert_irdb_brands.py <irdb_dir1> [irdb_dir2 ...] <output.ir>

Each IRDB directory layout accepted:
  <dir>/TVs/<Brand>/<files>.ir          (Flipper-IRDB flat layout)
  <dir>/database/categories/TVs/<Brand> (IRDB categories layout)
  <dir>/Projectors/<Brand>/...          (Flipper-IRDB)
  <dir>/Monitors/<Brand>/...            (Flipper-IRDB)
  <dir>/database/categories/Projector/  (IRDB categories)

Output: Flipper .ir file with entries named Brand_NNN (zero-padded).
Brand is extracted later by splitting on last '_' before a 3-digit number.
"""
import re
import sys
from pathlib import Path

POWER_NAMES = frozenset({"power", "pwr", "power_on", "power_off", "on_off"})

CATEGORY_DIRS = [
    "TVs", "Projectors", "Monitors",
    "database/categories/TVs",
    "database/categories/Projector",
]


def _slug(name: str) -> str:
    """Normalize brand name to a safe file-system slug."""
    return re.sub(r"[^A-Za-z0-9_]", "_", name).strip("_")


def _parse_entries(text: str) -> list[dict]:
    """Return list of dicts for each power entry in a .ir file."""
    results = []
    blocks = re.split(r"\nname:", "\n" + text)
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        lines = block.splitlines()
        if not lines:
            continue
        name = lines[0].strip()
        if name.lower() not in POWER_NAMES:
            continue
        d: dict = {}
        for line in lines[1:]:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" in line:
                k, _, v = line.partition(":")
                d[k.strip()] = v.strip()
        if d.get("type") in ("parsed", "raw"):
            results.append(d)
    return results


def _dedup_key(entry: dict) -> tuple:
    t = entry.get("type", "")
    if t == "parsed":
        return (
            t,
            entry.get("protocol", "").lower(),
            (entry.get("address", "") or "").split()[0],
            (entry.get("command", "") or "").split()[0],
        )
    if t == "raw":
        return ("raw", entry.get("data", "")[:100])
    return ("?", str(entry))


def collect_brands(irdb_dirs: list[Path]) -> dict[str, list[dict]]:
    """Return {brand_slug: [entries]} deduplicated per brand."""
    brand_data: dict[str, dict] = {}  # slug -> {display, codes, seen}

    for base in irdb_dirs:
        for cat_subpath in CATEGORY_DIRS:
            cat_dir = base / cat_subpath
            if not cat_dir.is_dir():
                continue
            for brand_dir in sorted(cat_dir.iterdir()):
                if not brand_dir.is_dir():
                    continue
                brand_display = brand_dir.name
                slug = _slug(brand_display)
                if slug not in brand_data:
                    brand_data[slug] = {
                        "display": brand_display,
                        "codes": [],
                        "seen": set(),
                    }
                for ir_file in brand_dir.rglob("*.ir"):
                    try:
                        text = ir_file.read_text(errors="ignore")
                        for entry in _parse_entries(text):
                            key = _dedup_key(entry)
                            if key not in brand_data[slug]["seen"]:
                                brand_data[slug]["seen"].add(key)
                                brand_data[slug]["codes"].append(entry)
                    except OSError:
                        pass

    return {
        slug: info["codes"]
        for slug, info in sorted(brand_data.items(), key=lambda x: x[0].lower())
        if info["codes"]
    }


def write_brands_ir(out_path: Path, irdb_dirs: list[Path]) -> None:
    brands = collect_brands(irdb_dirs)
    total_codes = sum(len(v) for v in brands.values())

    lines: list[str] = [
        "Filetype: IR signals file",
        "Version: 1",
        "#",
        "# TV-B-Gone brand database — power codes from Flipper IRDB",
        f"# {len(brands)} brands, {total_codes} unique power codes",
        "#",
    ]

    for slug, codes in brands.items():
        for i, entry in enumerate(codes):
            label = f"{slug}_{i:03d}"
            t = entry.get("type", "")
            lines.append("#")
            lines.append(f"name: {label}")
            lines.append(f"type: {t}")
            if t == "parsed":
                for field in ("protocol", "address", "command"):
                    if field in entry:
                        lines.append(f"{field}: {entry[field]}")
            elif t == "raw":
                freq = entry.get("frequency", "38000")
                duty = entry.get("duty_cycle", "0.330000")
                lines.append(f"frequency: {freq}")
                lines.append(f"duty_cycle: {duty}")
                lines.append(f"data: {entry['data']}")

    out_path.write_text("\n".join(lines) + "\n")
    print(f"Written {out_path}")
    print(f"  Brands: {len(brands)}")
    print(f"  Total codes: {total_codes}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2:
        print("Usage: convert_irdb_brands.py <irdb_dir1> [irdb_dir2 ...] <output.ir>")
        sys.exit(1)
    out = Path(args[-1])
    dirs = [Path(a) for a in args[:-1]]
    write_brands_ir(out, dirs)
