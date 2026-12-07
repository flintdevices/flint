"""Download the UberGuidoZ/Flipper BadUSB/ folder: listing, fetch, filtering
out ReadMe.md, atomic replace. Network-free, same pattern as
tests/test_subghz_subdb.py."""
import json


def _tree(tmp_path, entries):
    path = tmp_path / "tree.json"
    mode = {"blob": "100644", "tree": "040000"}
    path.write_text(json.dumps({
        "sha": "deadbeef", "truncated": False,
        "tree": [{"path": p, "type": t, "size": s, "sha": "x", "mode": mode[t]}
                 for p, t, s in entries],
    }))
    return path.as_uri()


def _raw_tree(tmp_path, files):
    root = tmp_path / "raw"
    for rel, content in files.items():
        target = root / "BadUSB" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return root.as_uri()


def test_download_extracts_payloads_and_skips_readme(tmp_path):
    from tools.badusb import _payloaddb

    tree_url = _tree(tmp_path, [
        ("BadUSB/Windows/reverse_shell.txt", "blob", 7),
        ("BadUSB/ReadMe.md", "blob", 3),
    ])
    raw_base = _raw_tree(tmp_path, {"Windows/reverse_shell.txt": b"STRING a\n"})
    dest = tmp_path / "badusb" / "UberGuidoZ"
    n = _payloaddb.download_database(
        dest, lambda *a: None, tree_url=tree_url, raw_base=raw_base)
    assert n == 1
    assert (dest / "Windows" / "reverse_shell.txt").read_bytes() == b"STRING a\n"
    assert not (dest / "ReadMe.md").exists()
