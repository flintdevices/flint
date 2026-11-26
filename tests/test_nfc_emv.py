"""Pure logic tests for tools/nfc/_emv.py -- no HAL, no I/O."""
from tools.nfc._emv import (
    KNOWN_AIDS, _build_gpo_command, _format_expiry, _format_name, _parse_cvm_list, _parse_dol, _parse_tlv,
    mask_pan, read_emv,
)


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


# ---------------------------------------------------------------------------
# PDOL-aware GPO (issue #67 follow-up, 2026-09-26): a real card that
# declares a PDOL rejected the previous hardcoded empty-PDOL GPO command,
# silently ending the read right after SELECT (app label only, no PAN).
# ---------------------------------------------------------------------------

def test_parse_dol_reads_one_byte_tags():
    dol = bytes([0x9A, 0x03, 0x9C, 0x01])  # date(3) + transaction type(1)
    assert _parse_dol(dol) == [(0x9A, 3), (0x9C, 1)]


def test_parse_dol_reads_two_byte_tags():
    dol = bytes([0x9F, 0x02, 0x06, 0x9F, 0x1A, 0x02])  # amount(6) + country(2)
    assert _parse_dol(dol) == [(0x9F02, 6), (0x9F1A, 2)]


def test_build_gpo_command_without_a_pdol_matches_the_original_empty_command():
    assert _build_gpo_command(None) == bytes.fromhex("80A8000002830000")
    assert _build_gpo_command(b"") == bytes.fromhex("80A8000002830000")


def test_build_gpo_command_sizes_the_data_field_to_the_pdol():
    pdol = bytes([0x9F, 0x02, 0x06, 0x9A, 0x03])  # amount(6) + date(3) = 9 zero bytes
    command = _build_gpo_command(pdol)
    assert command[:4] == bytes.fromhex("80A80000")
    data_field_len = command[4]
    assert data_field_len == 2 + 9  # tag(0x83) + length byte + 9 zero bytes
    assert command[5] == 0x83 and command[6] == 9
    assert command[7:7 + 9] == bytes(9)
    assert command[-1] == 0x00  # Le


def test_build_gpo_command_fills_the_ttq_so_a_visa_card_does_not_answer_6985():
    """Visa's PDOL (observed on a real card) starts with 9F66 (TTQ, 4 bytes).
    An all-zero TTQ tells the card the terminal supports no contactless mode,
    and the card refuses GPO with SW=6985. The TTQ must advertise qVSDC
    (byte 1 bit 0x20); every other field stays zero-filled."""
    pdol = bytes.fromhex("9f66049f02069f03069f1a0295055f2a029a039c019f3704")
    command = _build_gpo_command(pdol)
    value = command[7:7 + command[6]]
    assert len(value) == 4 + 6 + 6 + 2 + 5 + 2 + 3 + 1 + 4
    assert value[0] & 0x20, "TTQ byte 1 must set the qVSDC-supported bit"
    assert value[4:] == bytes(len(value) - 4), "all non-TTQ fields stay zero-filled"


def test_build_gpo_command_leaves_a_ttq_of_unexpected_length_zero_filled():
    # 9F66 is always 4 bytes; a malformed entry must not get a mis-sized value.
    command = _build_gpo_command(bytes([0x9F, 0x66, 0x02]))
    assert command[7:9] == bytes(2)


def test_build_gpo_command_uses_long_length_form_past_127_bytes():
    # A single (unrealistically large, but validly encoded) 150-byte field:
    # 2-byte tag 0x9F19 (0x19's top bit clear ends the tag), length 0x96.
    pdol = bytes([0x9F, 0x19, 0x96])
    command = _build_gpo_command(pdol)
    assert command[5:8] == bytes([0x83, 0x81, 0x96])


def test_read_emv_sends_a_pdol_conformant_gpo_and_still_reads_the_pan():
    """A card whose SELECT AID declares a 9-byte PDOL rejects any GPO whose
    data field isn't exactly 9 bytes."""
    pdol = bytes([0x9F, 0x02, 0x06, 0x9A, 0x03])
    pan_record = bytes([0x5A, 0x08]) + bytes.fromhex("4761739412345678")

    def transceive(apdu):
        if apdu[:2] == bytes.fromhex("00a4") and b"2PAY.SYS.DDF01" in apdu:
            aid_tlv = bytes([0x4F, 0x07]) + bytes.fromhex(KNOWN_AIDS[0][1])
            app_tpl = bytes([0x61, len(aid_tlv)]) + aid_tlv
            return _sw(bytes([0x6F, len(app_tpl)]) + app_tpl)
        if apdu[:4] == bytes.fromhex("00a40400"):
            fci = bytes([0x50, 0x04]) + b"TEST" + bytes([0x9F, 0x38, len(pdol)]) + pdol
            return _sw(bytes([0x6F, len(fci)]) + fci)
        if apdu[:2] == bytes.fromhex("80a8"):
            if apdu != _build_gpo_command(pdol):
                return _sw(b"", ok=False)  # a non-conformant GPO is rejected, like a real card
            afl = bytes([0x18, 0x01, 0x01, 0x00])  # SFI=3, record 1-1
            return _sw(bytes([0x80, 2 + len(afl)]) + bytes.fromhex("1980") + afl)
        if apdu[:2] == bytes.fromhex("00b2"):
            p1, p2 = apdu[2], apdu[3]
            if (p2 >> 3) & 0x1F == 3 and p1 == 1:
                return _sw(bytes([0x70, len(pan_record)]) + pan_record)
            return _sw(b"", ok=False)
        return _sw(b"", ok=False)

    result = read_emv(transceive)
    assert result is not None
    assert result.pan.replace(" ", "") == "4761739412345678"


def test_read_emv_records_a_diagnostic_when_gpo_fails_after_a_real_select():
    def transceive(apdu):
        if apdu[:2] == bytes.fromhex("00a4") and b"2PAY.SYS.DDF01" in apdu:
            aid_tlv = bytes([0x4F, 0x07]) + bytes.fromhex(KNOWN_AIDS[0][1])
            app_tpl = bytes([0x61, len(aid_tlv)]) + aid_tlv
            return _sw(bytes([0x6F, len(app_tpl)]) + app_tpl)
        if apdu[:4] == bytes.fromhex("00a40400"):
            fci = bytes([0x50, 0x04]) + b"TEST"
            return _sw(bytes([0x6F, len(fci)]) + fci)
        if apdu[:2] == bytes.fromhex("80a8"):
            return _sw(b"", ok=False)  # SW=6A82
        return _sw(b"", ok=False)

    result = read_emv(transceive)
    assert result is not None
    assert result.pan == ""
    assert any("GPO" in d and "6A82" in d for d in result.diagnostics)


def test_read_emv_does_not_record_a_diagnostic_for_an_absent_aid():
    """SELECT failing for an AID that simply isn't on the card is expected
    for 10 of the 11 KNOWN_AIDS on any given card -- not worth surfacing."""
    def transceive(apdu):
        if apdu[:2] == bytes.fromhex("00a4") and b"2PAY.SYS.DDF01" in apdu:
            return _sw(bytes([0x6F, 0x00]))  # PPSE answers, lists no applications
        return _sw(b"", ok=False)  # every SELECT AID fails: none of them are present

    result = read_emv(transceive)
    assert result is not None
    assert result.diagnostics == []
