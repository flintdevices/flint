from tools.net.shell_tools.arp_scan_parser import ArpScanParser


def _make_parser() -> ArpScanParser:
    return ArpScanParser()


def test_initial_state():
    p = _make_parser()
    assert p.stats.entries == []
    assert p.stats.interface == ""
    assert p.stats.done is False


def test_feed_interface_line():
    p = _make_parser()
    p.feed("Interface: eth0, type: EN10MB, MAC: aa:bb:cc:dd:ee:ff, IPv4: 192.168.1.100")
    assert p.stats.interface == "eth0"


def test_feed_host_line():
    p = _make_parser()
    p.feed("192.168.1.1\taa:bb:cc:11:22:33\tTP-Link")
    assert len(p.stats.entries) == 1
    assert p.stats.entries[0].ip == "192.168.1.1"
    assert p.stats.entries[0].mac == "aa:bb:cc:11:22:33"
    assert p.stats.entries[0].vendor == "TP-Link"


def test_feed_host_line_spaces():
    p = _make_parser()
    p.feed("192.168.1.1     aa:bb:cc:11:22:33       Vendor Name Here")
    assert p.stats.entries[0].ip == "192.168.1.1"
    assert p.stats.entries[0].vendor == "Vendor Name Here"


def test_feed_ending_line_marks_done():
    p = _make_parser()
    p.feed("Ending arp-scan 1.10.0: 256 hosts scanned in 2.145 seconds (119.35 hosts/sec). 2 responded")
    assert p.stats.done is True
    assert p.stats.total_scanned == 256
    assert abs(p.stats.elapsed - 2.145) < 0.001


def test_feed_ignores_header_lines():
    p = _make_parser()
    p.feed("Starting arp-scan 1.10.0 with 256 hosts ...")
    assert p.stats.entries == []


def test_feed_multiple_hosts():
    p = _make_parser()
    p.feed("192.168.1.1\taa:bb:cc:11:22:33\tVendor A")
    p.feed("192.168.1.5\tdd:ee:ff:44:55:66\tVendor B")
    assert len(p.stats.entries) == 2
