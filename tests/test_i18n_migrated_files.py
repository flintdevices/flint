from pathlib import Path


def test_network_tool_ui_files_are_marked_as_migrated():
    repo_root = Path(__file__).resolve().parent.parent
    migrated_file = repo_root / "flint/lint/i18n_migrated.txt"
    migrated = {
        line.strip()
        for line in migrated_file.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    expected = {
        "tools/net/payload_gen.py",
        "tools/net/packet_sniffer.py",
        "tools/net/cctv_scanner.py",
        "tools/net/anomaly_detector.py",
        "tools/net/dns_spoof.py",
        "tools/net/shell_tools/arp_scan.py",
    }

    assert expected <= migrated
