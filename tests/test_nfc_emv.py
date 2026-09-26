"""Pure logic tests for tools/nfc/_emv.py -- no HAL, no I/O."""
from tools.nfc._emv import KNOWN_AIDS, _format_expiry, _format_name, _parse_cvm_list, _parse_tlv, mask_pan, read_emv


def _sw(data: bytes, ok: bool = True) -> bytes:
    return bytes(data) + (b"\x90\x00" if ok else b"\x6A\x82")


# ---------------------------------------------------------------------------
# _parse_tlv: flat walk + BER-TLV constructed-tag recursion
# ---------------------------------------------------------------------------

def test_parse_tlv_reads_a_simple_primitive_tag():
    data = bytes([0x5A, 0x02, 0xAB, 0xCD])
    assert _parse_tlv(data) == [(0x5A, bytes([0xAB, 0xCD]))]


def test_parse_tlv_recurses_into_a_constructed_tag():
    inner = bytes([0x5A, 0x01, 0x11])
    outer = bytes([0x70, len(inner)]) + inner  # 0x70 has bit 0x20 set: constructed
    assert _parse_tlv(outer) == [(0x5A, bytes([0x11]))]


def test_parse_tlv_handles_a_two_byte_tag_number():
    data = bytes([0x9F, 0x36, 0x02, 0x00, 0x2A])
    assert _parse_tlv(data) == [(0x9F36, bytes([0x00, 0x2A]))]


def test_parse_tlv_handles_81_length_form():
    value = bytes(range(0x90))  # 144 bytes: needs the 0x81 long-length form
    inner = bytes([0x5A, 0x81, len(value)]) + value
    data = bytes([0x70, 0x81, len(inner)]) + inner
    assert _parse_tlv(data) == [(0x5A, value)]


def test_parse_tlv_handles_82_length_form():
    value = bytes(300)
    inner = bytes([0x5A, 0x82]) + len(value).to_bytes(2, "big") + value
    data = bytes([0x70, 0x82]) + len(inner).to_bytes(2, "big") + inner
    assert _parse_tlv(data) == [(0x5A, value)]


def test_parse_tlv_skips_padding_bytes():
    data = bytes([0x00, 0x00, 0x5A, 0x01, 0x11, 0xFF])
    assert _parse_tlv(data) == [(0x5A, bytes([0x11]))]


def test_parse_tlv_does_not_crash_on_truncated_input():
    assert _parse_tlv(bytes([0x5A])) == []
    assert _parse_tlv(bytes([0x5A, 0x05, 0x11])) == [(0x5A, bytes([0x11]))]  # length clamped


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def test_format_expiry_yymm_to_mm_yyyy():
    assert _format_expiry(bytes.fromhex("2812")) == "12/2028"


def test_format_name_swaps_last_first():
    assert _format_name(b"CARDHOLDER/TEST") == "TEST CARDHOLDER"


def test_format_name_without_a_slash_is_unchanged():
    assert _format_name(b"TEST CARDHOLDER") == "TEST CARDHOLDER"


def test_mask_pan_keeps_first_six_and_last_four():
    assert mask_pan("4761 7394 1234 5678") == "476173 **** 5678"


def test_mask_pan_leaves_a_short_value_alone():
    assert mask_pan("12345") == "12345"


def test_parse_cvm_list_decodes_known_methods():
    cvm = bytes(8) + bytes([0x1E, 0x00]) + bytes([0x1F, 0x03])
    methods = _parse_cvm_list(cvm)
    assert methods == ["Signature (always)", "No CVM required (if terminal supports)"]


def test_known_aids_include_the_major_networks():
    names = [name for name, _aid in KNOWN_AIDS]
    assert "Visa" in names and "Mastercard" in names and "Amex" in names


# ---------------------------------------------------------------------------
# read_emv: scripted transceive callbacks
# ---------------------------------------------------------------------------

def test_read_emv_returns_none_when_ppse_is_not_answered():
    assert read_emv(lambda apdu: None) is None


def test_read_emv_returns_none_when_ppse_status_is_not_9000():
    assert read_emv(lambda apdu: _sw(b"", ok=False)) is None


def test_read_emv_end_to_end_against_the_mock_card():
    """Cross-check against flint/hal/mock/nfc.py's canned EMV responses:
    both were designed for the same Visa-shaped card."""
    from flint.hal.mock.nfc import _emv_response
    result = read_emv(_emv_response)
    assert result is not None
    assert result.pan.replace(" ", "") == "4761739412345678"
    assert result.expiry == "12/2028"
    assert result.name == "TEST CARDHOLDER"
    assert result.atc == "42"
    assert result.pin_tries == "3"
    assert any(a.aid == "A0000000031010" for a in result.apps)


def test_read_emv_masks_nothing_itself_pan_is_returned_in_full():
    """mask_pan() is the caller's job (tool-layer display choice); read_emv()
    itself always returns the unmasked PAN."""
    from flint.hal.mock.nfc import _emv_response
    result = read_emv(_emv_response)
    assert " **** " not in result.pan


def test_read_emv_populates_apps_even_when_no_aid_selects():
    ppse_fci = bytes([0x84, 0x0E]) + b"2PAY.SYS.DDF01" + bytes([0xA5, 0x00])
    ppse_resp = _sw(bytes([0x6F, len(ppse_fci)]) + ppse_fci)

    def transceive(apdu):
        if apdu[:2] == bytes.fromhex("00a4"):
            return ppse_resp if b"2PAY.SYS.DDF01" in apdu else _sw(b"", ok=False)
        return _sw(b"", ok=False)

    result = read_emv(transceive)
    assert result is not None
    assert result.apps == []  # PPSE had no app template (4F) to list
    assert result.pan == ""


def test_read_emv_stops_trying_aids_once_a_pan_is_found():
    from flint.hal.mock.nfc import _emv_response
    calls = []

    def counting_transceive(apdu):
        calls.append(bytes(apdu))
        return _emv_response(bytes(apdu))

    read_emv(counting_transceive)
    # Only the first KNOWN_AIDS entry (Visa) should ever be SELECTed
    # (PPSE SELECT is excluded: it also starts with 00 A4 04 00, but its
    # data field is the DF name, not an AID).
    select_calls = [c for c in calls if c[:4] == bytes.fromhex("00a40400") and b"2PAY.SYS.DDF01" not in c]
    aids_tried = {c[5:5 + c[4]].hex() for c in select_calls}
    assert aids_tried == {"a0000000031010"}


def test_read_emv_reads_a_transaction_log():
    """GPO format 1 (tag 0x80 = AIP+AFL concatenated, no 0x94 sub-tag) must
    still yield the right AFL -- regression for a bug ported from the
    reference implementation, which only handled GPO format 2."""
    log_format = bytes([0x9F, 0x02, 0x06, 0x9A, 0x03])  # amount(6) + date(3)
    tx_record = bytes.fromhex("00000010000028091500")   # 9 bytes: matches log_format's lengths
    pan_record = bytes([0x5A, 0x08]) + bytes.fromhex("4761739412345678")

    def transceive(apdu):
        if apdu[:2] == bytes.fromhex("00a4") and b"2PAY.SYS.DDF01" in apdu:
            aid_tlv = bytes([0x4F, 0x07]) + bytes.fromhex(KNOWN_AIDS[0][1])
            app_tpl = bytes([0x61, len(aid_tlv)]) + aid_tlv
            return _sw(bytes([0x6F, len(app_tpl)]) + app_tpl)
        if apdu[:4] == bytes.fromhex("00a40400"):
            log_entry = bytes([0x9F, 0x4D, 0x02, 0x04, 0x02])  # log SFI=4, max=2
            fci = bytes([0x50, 0x04]) + b"TEST" + log_entry
            return _sw(bytes([0x6F, len(fci)]) + fci)
        if apdu[:2] == bytes.fromhex("80a8"):
            afl = bytes([0x18, 0x01, 0x01, 0x00])  # SFI=3 (0x18>>3), record 1-1
            return _sw(bytes([0x80, 2 + len(afl)]) + bytes.fromhex("1980") + afl)
        if apdu[:2] == bytes.fromhex("00b2"):
            p1, p2 = apdu[2], apdu[3]
            sfi = (p2 >> 3) & 0x1F
            if sfi == 3 and p1 == 1:
                return _sw(bytes([0x70, len(pan_record)]) + pan_record)
            if sfi == 4 and p1 <= 2:
                return _sw(tx_record)
            return _sw(b"", ok=False)
        if apdu[:4] == bytes.fromhex("80ca9f4f"):
            return _sw(bytes([0x9F, 0x4F, len(log_format)]) + log_format)
        return _sw(b"", ok=False)

    result = read_emv(transceive)
    assert result is not None
    assert result.pan.replace(" ", "") == "4761739412345678"
    assert len(result.transactions) == 2
