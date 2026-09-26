"""NDEF message parser (issue #65).

Ported from the vendor parser (Cap-CC1101-NFC/src/nfc/ndef_parser.cpp): same
validation rules, so a message the vendor app rejects is rejected here too.
Smart Poster and Wi-Fi (WSC) decoding are additions on top of that port.
"""
import pytest

from tools.nfc._ndef import (
    NdefBuildError, NdefError, NdefRecord, build_text_record, build_uri_record, build_vcard_record,
    build_wifi_record, parse_message,
)


def rec(tnf, rtype=b"", payload=b"", *, mb=False, me=False, sr=True, rid=b"", chunk=False):
    header = tnf | (0x80 if mb else 0) | (0x40 if me else 0) | (0x10 if sr else 0) | (0x08 if rid else 0)
    header |= 0x20 if chunk else 0
    out = bytes([header, len(rtype)])
    out += bytes([len(payload)]) if sr else len(payload).to_bytes(4, "big")
    if rid:
        out += bytes([len(rid)])
    return out + rtype + rid + payload


def uri(text_after_prefix, prefix=0x04, **kw):
    return rec(0x01, b"U", bytes([prefix]) + text_after_prefix, **kw)


def text(value, lang=b"en", **kw):
    return rec(0x01, b"T", bytes([len(lang)]) + lang + value, **kw)


def fields(record):
    return dict(record.fields)


# --- well-known records ---------------------------------------------------

def test_uri_record_expands_the_prefix_code():
    (r,) = parse_message(uri(b"m5stack.com", 0x02, mb=True, me=True))
    assert r.kind == "URI"
    assert fields(r)["URI"] == "https://www.m5stack.com"
    assert r.summary == "https://www.m5stack.com"


def test_uri_prefix_table_covers_the_full_nfc_forum_range():
    (r,) = parse_message(uri(b"x", 0x23, mb=True, me=True))
    assert fields(r)["URI"] == "urn:nfc:x"
    (r,) = parse_message(uri(b"x", 0x7F, mb=True, me=True))  # unknown code: no prefix
    assert fields(r)["URI"] == "x"


def test_text_record_utf8():
    (r,) = parse_message(text("Olá".encode(), mb=True, me=True))
    assert r.kind == "TEXT"
    assert fields(r)["TEXT"] == "Olá"
    assert fields(r)["LANG"] == "en"


def test_text_record_utf16_flag_is_decoded():
    payload = bytes([0x80 | 2]) + b"en" + "Hi".encode("utf-16")
    (r,) = parse_message(rec(0x01, b"T", payload, mb=True, me=True))
    assert fields(r)["TEXT"] == "Hi"


def test_text_record_with_invalid_utf8_is_shown_not_rejected():
    (r,) = parse_message(text(b"ok\xff", mb=True, me=True))
    assert fields(r)["TEXT"].startswith("ok")


# --- structure -----------------------------------------------------------

def test_multiple_records_are_returned_in_order():
    msg = uri(b"a.com", mb=True) + text(b"hello") + uri(b"b.com", me=True)
    records = parse_message(msg)
    assert [r.kind for r in records] == ["URI", "TEXT", "URI"]
    assert fields(records[2])["URI"] == "https://b.com"


def test_long_record_with_32_bit_payload_length():
    (r,) = parse_message(rec(0x01, b"U", bytes([0x04]) + b"a" * 300, mb=True, me=True, sr=False))
    assert fields(r)["URI"] == "https://" + "a" * 300


def test_id_field_is_skipped():
    (r,) = parse_message(rec(0x01, b"U", bytes([0x04]) + b"x.io", mb=True, me=True, rid=b"id1"))
    assert fields(r)["URI"] == "https://x.io"


def test_empty_record():
    (r,) = parse_message(rec(0x00, b"", b"", mb=True, me=True))
    assert r.kind == "EMPTY"


def test_unknown_type_is_reported_by_type_and_size():
    (r,) = parse_message(rec(0x01, b"abc", b"\x01\x02\x03", mb=True, me=True))
    assert r.kind == "OTHER"
    assert fields(r)["RECORD"] == "abc"
    assert fields(r)["SIZE"] == "3 B"
    assert r.summary == ""


def test_external_type_record():
    (r,) = parse_message(rec(0x04, b"example.com:t", b"xyz", mb=True, me=True))
    assert r.kind == "OTHER" and fields(r)["RECORD"] == "example.com:t"


# --- MIME / Wi-Fi ---------------------------------------------------------

def test_mime_record_shows_type_and_a_printable_preview():
    (r,) = parse_message(rec(0x02, b"text/vcard", b"BEGIN:VCARD\nFN:Ana\x00", mb=True, me=True))
    assert r.kind == "MIME"
    assert fields(r)["MIME"] == "text/vcard"
    assert fields(r)["DATA"].startswith("BEGIN:VCARD.FN:Ana")
    assert r.summary == "text/vcard"


def _attr(attr_id, value):
    return attr_id.to_bytes(2, "big") + len(value).to_bytes(2, "big") + value


def test_wifi_credential_is_decoded():
    credential = _attr(0x1045, b"HomeNet") + _attr(0x1003, (0x0020).to_bytes(2, "big")) + _attr(0x1027, b"s3cret!!")
    payload = _attr(0x104A, b"\x10") + _attr(0x100E, credential)
    (r,) = parse_message(rec(0x02, b"application/vnd.wfa.wsc", payload, mb=True, me=True))
    assert r.kind == "WIFI"
    assert fields(r) == {"SSID": "HomeNet", "AUTH": "WPA2-Personal", "KEY": "s3cret!!"}
    assert r.summary == "WiFi HomeNet"


def test_wifi_record_without_an_ssid_falls_back_to_plain_mime():
    (r,) = parse_message(rec(0x02, b"application/vnd.wfa.wsc", _attr(0x104A, b"\x10"), mb=True, me=True))
    assert r.kind == "MIME"


def test_wifi_with_a_truncated_attribute_does_not_crash():
    (r,) = parse_message(rec(0x02, b"application/vnd.wfa.wsc", b"\x10\x0e\x00\xff\x10", mb=True, me=True))
    assert r.kind == "MIME"


# --- Smart Poster ---------------------------------------------------------

def test_smart_poster_exposes_its_uri_and_title():
    inner = uri(b"m5stack.com", mb=True) + text(b"M5Stack", me=True)
    (r,) = parse_message(rec(0x01, b"Sp", inner, mb=True, me=True))
    assert r.kind == "POSTER"
    assert fields(r) == {"URI": "https://m5stack.com", "TITLE": "M5Stack"}
    assert r.summary == "https://m5stack.com"


def test_smart_poster_with_a_broken_payload_becomes_other():
    (r,) = parse_message(rec(0x01, b"Sp", b"\x99\x99", mb=True, me=True))
    assert r.kind == "OTHER"


# --- validation (mirrors the vendor parser) --------------------------------

@pytest.mark.parametrize("data,needle", [
    (b"", "empty"),
    (uri(b"a", me=True), "MB"),                                  # first record missing MB
    (uri(b"a", mb=True), "ME"),                                  # never ends
    (uri(b"a", mb=True, me=True) + uri(b"b", mb=True, me=True), "ME"),  # data after ME
    (uri(b"a", mb=True) + uri(b"b", mb=True, me=True), "MB"),    # MB on a later record
    (b"\xd1", "type length"),
    (b"\xd1\x01", "payload length"),
    (rec(0x01, b"U", b"\x04a", mb=True, me=True, chunk=True), "hunk"),
    (rec(0x07, b"", b"", mb=True, me=True), "reserved"),
    (rec(0x06, b"", b"", mb=True, me=True), "Unchanged"),
    (rec(0x01, b"", b"x", mb=True, me=True), "empty type"),
    (rec(0x00, b"U", b"", mb=True, me=True), "Empty"),
    (rec(0x05, b"U", b"x", mb=True, me=True), "Unknown"),
    (bytes([0xD1, 0x01, 0x10, ord("U")]) + b"\x04ab", "payload"),  # payload longer than the message
    (rec(0x01, b"U", b"", mb=True, me=True), "identifier"),
    (rec(0x01, b"T", b"", mb=True, me=True), "status"),
    (rec(0x01, b"T", bytes([0x40, 0x00]), mb=True, me=True), "reserved"),
    (rec(0x01, b"T", bytes([0x05]) + b"en", mb=True, me=True), "language"),
])
def test_invalid_messages_raise_with_a_reason(data, needle):
    with pytest.raises(NdefError) as exc:
        parse_message(data)
    assert needle.lower() in str(exc.value).lower()


def test_records_are_immutable_values():
    (r,) = parse_message(uri(b"a.com", mb=True, me=True))
    assert isinstance(r, NdefRecord)
    with pytest.raises(Exception):
        r.kind = "TEXT"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Builders (issue #73): each one round-trips through parse_message()
# ---------------------------------------------------------------------------

def test_build_uri_record_round_trips_and_picks_the_longest_prefix():
    message = build_uri_record("https://www.m5stack.com")
    (r,) = parse_message(message)
    assert r.kind == "URI"
    assert fields(r)["URI"] == "https://www.m5stack.com"


def test_build_uri_record_falls_back_to_no_prefix():
    message = build_uri_record("ldap://example.org")
    (r,) = parse_message(message)
    assert fields(r)["URI"] == "ldap://example.org"


def test_build_uri_record_rejects_empty_input():
    with pytest.raises(NdefBuildError):
        build_uri_record("")


def test_build_text_record_round_trips():
    message = build_text_record("Olá mundo", lang="pt")
    (r,) = parse_message(message)
    assert r.kind == "TEXT"
    assert fields(r) == {"TEXT": "Olá mundo", "LANG": "pt"}


def test_build_text_record_rejects_empty_input():
    with pytest.raises(NdefBuildError):
        build_text_record("")


def test_build_wifi_record_round_trips():
    message = build_wifi_record("HomeNet", "s3cret!!", auth="WPA2-Personal")
    (r,) = parse_message(message)
    assert r.kind == "WIFI"
    assert fields(r) == {"SSID": "HomeNet", "AUTH": "WPA2-Personal", "KEY": "s3cret!!"}


def test_build_wifi_record_without_a_password():
    message = build_wifi_record("OpenNet", auth="Open")
    (r,) = parse_message(message)
    assert fields(r) == {"SSID": "OpenNet", "AUTH": "Open"}


def test_build_wifi_record_rejects_empty_ssid():
    with pytest.raises(NdefBuildError):
        build_wifi_record("")


def test_build_vcard_record_round_trips_as_mime():
    message = build_vcard_record("Ana Silva", "+55 11 99999-0000")
    (r,) = parse_message(message)
    assert r.kind == "MIME"
    assert fields(r)["MIME"] == "text/vcard"
    assert "FN:Ana Silva" in fields(r)["DATA"]
    assert "TEL:+55 11 99999-0000" in fields(r)["DATA"]


def test_build_vcard_record_without_a_phone():
    message = build_vcard_record("Ana Silva")
    (r,) = parse_message(message)
    assert "FN:Ana Silva" in fields(r)["DATA"]
    assert "TEL" not in fields(r)["DATA"]


def test_build_vcard_record_rejects_empty_name():
    with pytest.raises(NdefBuildError):
        build_vcard_record("")


def test_build_vcard_record_uses_long_form_for_a_big_card():
    """A body >= 0xFF bytes needs the 32-bit payload length field (no SR bit);
    parse_message() must still read it back without truncation-related errors."""
    long_name = "A" * 300
    message = build_vcard_record(long_name)
    (r,) = parse_message(message)
    assert r.kind == "MIME"
    assert fields(r)["DATA"].startswith("BEGIN:VCARD")
