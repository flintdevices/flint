import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL

_VALID_TYPES = {"NFC-A", "NFC-B", "NFC-F", "NFC-V"}


def test_nfc_capabilities_abstract_on_base():
    assert hasattr(FlintHAL, "nfc_capabilities")
    assert getattr(inspect.getattr_static(FlintHAL, "nfc_capabilities"), "__isabstractmethod__", False)


def test_nfc_scan_abstract_on_base():
    assert hasattr(FlintHAL, "nfc_scan")
    assert getattr(inspect.getattr_static(FlintHAL, "nfc_scan"), "__isabstractmethod__", False)


def test_mock_nfc_capabilities_schema():
    hal = get_hal()
    caps = hal.nfc_capabilities()
    assert isinstance(caps, dict)
    assert "has_nfc" in caps
    assert "protocols" in caps
    assert isinstance(caps["has_nfc"], bool)
    assert isinstance(caps["protocols"], list)


def test_mock_nfc_scan_returns_list():
    hal = get_hal()
    result = hal.nfc_scan(timeout_s=1.0)
    assert isinstance(result, list)


def test_mock_nfc_scan_tag_schema():
    hal = get_hal()
    tags = hal.nfc_scan(timeout_s=1.0)
    for tag in tags:
        assert "uid" in tag
        assert "type" in tag
        assert "atqa" in tag
        assert "sak" in tag


def test_mock_nfc_scan_uid_is_hex_string():
    hal = get_hal()
    tags = hal.nfc_scan(timeout_s=1.0)
    for tag in tags:
        uid = tag["uid"]
        assert isinstance(uid, str)
        # UID is colon-separated hex bytes
        parts = uid.split(":")
        assert len(parts) >= 1
        for part in parts:
            int(part, 16)  # must be valid hex


def test_mock_nfc_scan_type_is_valid():
    hal = get_hal()
    tags = hal.nfc_scan(timeout_s=1.0)
    for tag in tags:
        assert tag["type"] in _VALID_TYPES


def test_mock_nfc_only_advertises_the_protocols_the_real_hal_implements():
    """RealNfcHAL only does NFC-A (ISO 14443-A): the mock must not claim more."""
    assert get_hal().nfc_capabilities()["protocols"] == ["NFC-A"]


def test_mock_nfc_scan_only_returns_tags_the_real_hal_could_produce():
    for tag in get_hal().nfc_scan(timeout_s=1.0):
        assert tag["type"] == "NFC-A"
        assert tag["sak"] is not None, "an NFC-A tag always answers SELECT with a SAK"


def test_mock_nfc_scan_includes_an_iso_dep_tag():
    assert any(t["sak"] is not None and t["sak"] & 0x20 for t in get_hal().nfc_scan(timeout_s=1.0))


def test_mock_nfc_scan_type2_tag_has_full_page_dump():
    hal = get_hal()
    tags = hal.nfc_scan(timeout_s=1.0)
    type2 = next(t for t in tags if t.get("sak") == 0)
    assert "pages" in type2
    assert type2["pages_complete"] is True
    assert len(type2["pages"]) * 4 >= type2["ndef"]["capacity"]
    assert all(isinstance(p, bytes) and len(p) == 4 for p in type2["pages"])


def test_mock_write_ndef_reports_progress():
    from flint.hal.mock.nfc import MockNfcHAL
    hal = MockNfcHAL()
    calls = []
    result = hal.write_ndef(b"hello", on_progress=lambda done, total: calls.append((done, total)))
    assert result["written"] is True
    assert calls, "on_progress was never called"
    assert calls[-1][0] == calls[-1][1]   # the last call reports 100%


def test_mock_nfc_scan_unknown_chip_reports_partial_dump():
    """A Type 2 tag whose GET_VERSION the fixed table does not cover (or
    that never answers GET_VERSION) must not invent extra pages: pages_complete
    is False and only the pages actually read are present."""
    from flint.hal.mock.nfc import MockNfcHAL
    hal = MockNfcHAL()
    unknown = next(t for t in hal._tags if t.get("sak") == 0)
    unknown["version"] = None  # simulate an older tag that NAKs GET_VERSION
    tags = hal.scan(timeout_s=1.0)
    tag = next(t for t in tags if t["uid"] == unknown["uid"])
    assert tag["pages_complete"] is False
    # Only the header pages (0-3: UID/lock/CC) plus the NDEF-area pages it
    # could derive from the Capability Container -- nothing past that.
    assert len(tag["pages"]) * 4 == 16 + tag["ndef"]["capacity"]
