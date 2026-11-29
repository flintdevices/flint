"""Read history: dedupe, counters, cap, labels."""
from tools.rf._subhistory import SignalHistory, entry_label, entry_tag, same_signal
from tools.rf._visuals import clip


def _key(k):
    return {"protocol": "Princeton (EV1527)", "key": k, "bit_len": 24, "te": 350,
            "data": "350 -10850"}


def _raw(*d):
    return {"protocol": "RAW", "key": 0, "data": " ".join(str(x) for x in d)}


def test_same_key_is_a_duplicate_other_key_is_not():
    assert same_signal(_key(1), _key(1))
    assert not same_signal(_key(1), _key(2))


def test_raw_duplicates_tolerate_twenty_percent():
    assert same_signal(_raw(350, -1050, 1050), _raw(400, -1000, 1100))
    assert not same_signal(_raw(350, -1050, 1050), _raw(500, -1050, 1050))
    assert not same_signal(_raw(350, -1050), _raw(350, -1050, 1050))
    assert not same_signal(_raw(350, -1050), _raw(-350, 1050))


def test_add_dedupes_counts_and_moves_to_top():
    h = SignalHistory()
    h.add(_key(1), 1.0)
    h.add(_key(2), 2.0)
    e = h.add(_key(1), 3.0)
    assert len(h) == 2
    assert h.entries[0] is e and e.count == 2 and e.last_seen == 3.0


def test_cap_evicts_the_oldest():
    h = SignalHistory(cap=3)
    for k in range(5):
        h.add(_key(k), float(k))
    assert [e.signal["key"] for e in h.entries] == [4, 3, 2]


def test_unsaved_tracking_and_clear():
    h = SignalHistory()
    assert not h.has_unsaved()
    e = h.add(_key(1), 0.0)
    assert h.has_unsaved()
    e.saved = True
    assert not h.has_unsaved()
    h.clear()
    assert len(h) == 0


def test_labels_and_tags():
    h = SignalHistory()
    e = h.add(_key(0x95D5D4), 0.0)
    assert entry_label(e) == "Princeton 95D5D4"
    assert entry_tag(e, 5.0) == "5s"
    h.add(_key(0x95D5D4), 0.0)
    assert entry_tag(e, 125.0) == "x2 2m"
    r = h.add(_raw(350, -1050, 1050), 0.0)
    assert entry_label(r) == "RAW 3 pulses"


def test_clip():
    assert clip("abcdef", 4) == "abc…"
    assert clip("abc", 4) == "abc"
