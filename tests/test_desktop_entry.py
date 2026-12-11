import configparser
from pathlib import Path

DESKTOP_FILE = Path(__file__).resolve().parent.parent / "flint.desktop"


def test_desktop_entry_declares_gh0st_network_permission():
    parser = configparser.ConfigParser(strict=False)
    parser.read(DESKTOP_FILE)
    entry = parser["Desktop Entry"]
    assert entry.get("X-Gh0st-Permissions") == "network"
