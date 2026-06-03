from tools.net.shell_tools.mtr_parser import MtrParser, MtrHop


def _make_parser(target: str = "8.8.8.8") -> MtrParser:
    return MtrParser(target=target)


def test_initial_state():
    p = _make_parser()
    assert p.stats.target == "8.8.8.8"
    assert p.stats.hops == []


def test_feed_host_line_creates_hop():
    p = _make_parser()
    p.feed("h 1 192.168.1.1")
    assert len(p.stats.hops) == 1
    assert p.stats.hops[0].index == 1
    assert p.stats.hops[0].host == "192.168.1.1"


def test_feed_probe_line_adds_sample():
    p = _make_parser()
    p.feed("h 1 192.168.1.1")
    p.feed("p 1 12340")  # 12340 microseconds = 12.34 ms
    assert len(p.stats.hops[0].samples) == 1
    assert abs(p.stats.hops[0].samples[0] - 12.34) < 0.01


def test_feed_dns_line_updates_host():
    p = _make_parser()
    p.feed("h 1 192.168.1.1")
    p.feed("d 1 router.local")
    assert p.stats.hops[0].host == "router.local"


def test_hop_avg():
    hop = MtrHop(index=1, host="h", samples=[10.0, 20.0, 30.0])
    assert hop.avg == 20.0


def test_hop_avg_empty():
    hop = MtrHop(index=1, host="h", samples=[])
    assert hop.avg == 0.0


def test_hop_jitter_two_samples():
    hop = MtrHop(index=1, host="h", samples=[10.0, 20.0])
    assert hop.jitter == 10.0


def test_hop_jitter_empty():
    hop = MtrHop(index=1, host="h", samples=[])
    assert hop.jitter == 0.0


def test_hop_loss_pct_no_loss():
    hop = MtrHop(index=1, host="h", samples=[10.0, 20.0])
    assert hop.loss_pct == 0.0


def test_feed_multiple_hops():
    p = _make_parser()
    p.feed("h 1 192.168.1.1")
    p.feed("h 2 10.0.0.1")
    p.feed("p 1 5000")
    p.feed("p 2 15000")
    assert len(p.stats.hops) == 2
    assert abs(p.stats.hops[0].samples[0] - 5.0) < 0.01
    assert abs(p.stats.hops[1].samples[0] - 15.0) < 0.01


def test_feed_probe_for_unknown_hop_ignored():
    p = _make_parser()
    p.feed("p 99 5000")  # no h 99 line yet
    assert p.stats.hops == []


def test_feed_ignores_unrecognised_lines():
    p = _make_parser()
    p.feed("some random line that does not match")
    assert p.stats.hops == []
