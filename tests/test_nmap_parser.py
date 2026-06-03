from tools.net.shell_tools.nmap_parser import NmapParser


def _make_parser() -> NmapParser:
    return NmapParser()


def test_initial_state():
    p = _make_parser()
    assert p.stats.hosts == []
    assert p.stats.done is False
    assert p.stats.progress_pct is None


def test_feed_scan_report_creates_host():
    p = _make_parser()
    p.feed("Nmap scan report for example.com (93.184.216.34)")
    assert len(p.stats.hosts) == 1
    assert p.stats.hosts[0].ip == "93.184.216.34"
    assert p.stats.hosts[0].hostname == "example.com"


def test_feed_scan_report_ip_only():
    p = _make_parser()
    p.feed("Nmap scan report for 192.168.1.1")
    assert p.stats.hosts[0].ip == "192.168.1.1"
    assert p.stats.hosts[0].hostname == "192.168.1.1"


def test_feed_host_up_latency():
    p = _make_parser()
    p.feed("Nmap scan report for 192.168.1.1")
    p.feed("Host is up (0.0012s latency).")
    assert abs(p.stats.hosts[0].latency - 0.0012) < 0.0001


def test_feed_port_line():
    p = _make_parser()
    p.feed("Nmap scan report for 192.168.1.1")
    p.feed("80/tcp   open  http")
    assert len(p.stats.hosts[0].ports) == 1
    port = p.stats.hosts[0].ports[0]
    assert port.port == 80
    assert port.proto == "tcp"
    assert port.state == "open"
    assert port.service == "http"


def test_feed_multiple_ports():
    p = _make_parser()
    p.feed("Nmap scan report for 192.168.1.1")
    p.feed("22/tcp   open  ssh")
    p.feed("80/tcp   open  http")
    p.feed("443/tcp  open  https")
    assert len(p.stats.hosts[0].ports) == 3


def test_feed_done_line():
    p = _make_parser()
    p.feed("Nmap done: 1 IP address (1 host up) scanned in 5.23 seconds")
    assert p.stats.done is True
    assert p.stats.hosts_up == 1
    assert p.stats.elapsed == "5.23"


def test_feed_progress_line():
    p = _make_parser()
    p.feed("About 34.5% done; ETC: 10:30 (0:02:00 remaining)")
    assert abs(p.stats.progress_pct - 34.5) < 0.01


def test_feed_ignores_unrecognised_lines():
    p = _make_parser()
    p.feed("Starting Nmap 7.93 ( https://nmap.org ) at 2024-01-01 10:00")
    assert p.stats.hosts == []
