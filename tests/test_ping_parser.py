from tools.net.shell_tools.ping_parser import PingParser


def _make_parser(host: str = "8.8.8.8") -> PingParser:
    return PingParser(host=host)


def test_initial_state():
    p = _make_parser()
    stats = p.stats
    assert stats.host == "8.8.8.8"
    assert stats.samples == []
    assert stats.sent == 0
    assert stats.received == 0
    assert stats.loss_pct == 0.0


def test_feed_per_packet_line():
    p = _make_parser()
    p.feed("64 bytes from 8.8.8.8: icmp_seq=1 ttl=115 time=55.4 ms")
    assert p.stats.samples == [55.4]


def test_feed_multiple_packets():
    p = _make_parser()
    p.feed("64 bytes from 8.8.8.8: icmp_seq=1 ttl=115 time=10.0 ms")
    p.feed("64 bytes from 8.8.8.8: icmp_seq=2 ttl=115 time=20.0 ms")
    assert p.stats.samples == [10.0, 20.0]


def test_feed_summary_rtt_line():
    p = _make_parser()
    p.feed("rtt min/avg/max/mdev = 54.718/55.154/55.412/0.280 ms")
    assert p.stats.rtt_min == 54.718
    assert p.stats.rtt_avg == 55.154
    assert p.stats.rtt_max == 55.412
    assert p.stats.jitter == 0.280


def test_feed_packet_loss_line():
    p = _make_parser()
    p.feed("4 packets transmitted, 3 received, 25% packet loss, time 3005ms")
    assert p.stats.sent == 4
    assert p.stats.received == 3
    assert p.stats.loss_pct == 25.0


def test_feed_ignores_unrecognised_lines():
    p = _make_parser()
    p.feed("PING 8.8.8.8 (8.8.8.8) 56(84) bytes of data.")
    assert p.stats.samples == []


def test_feed_zero_packet_loss():
    p = _make_parser()
    p.feed("4 packets transmitted, 4 received, 0% packet loss, time 3005ms")
    assert p.stats.loss_pct == 0.0
