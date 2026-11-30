import pytest
from pathlib import Path

from tools.nfc._nfcfile import (
    NfcFileError, build_iso14443_3a, build_iso14443_4a, build_mifare_classic,
    build_mifare_desfire, build_ntag_ultralight, build_emv_extension,
    parse_text, parse_path,
)

_FIXTURES = Path(__file__).parent / "fixtures" / "nfc"


def test_iso14443_3a_round_trip():
    f = build_iso14443_3a(uid=bytes.fromhex("34196D4114"), atqa=bytes.fromhex("0044"), sak=0x00)
    text = f.to_text()
    parsed = parse_text(text)
    assert parsed.filetype == "Flipper NFC device"
    assert parsed.version == 4
    assert parsed.device_type == "ISO14443-3A"
    assert parsed.uid == bytes.fromhex("34196D4114")
    assert parsed.get("ATQA") == "00 44"
    assert parsed.get("SAK") == "00"


def test_iso14443_4a_round_trip():
    f = build_iso14443_4a(uid=bytes.fromhex("04486A3233"), atqa=bytes.fromhex("0344"),
                           sak=0x20, ats=bytes.fromhex("067577810280"))
    parsed = parse_text(f.to_text())
    assert parsed.device_type == "ISO14443-4A"
    assert parsed.get("ATS") == "06 75 77 81 02 80"


def test_mifare_classic_unknown_blocks_use_question_marks():
    f = build_mifare_classic(uid=bytes.fromhex("BAE27C9D"), atqa=bytes.fromhex("0002"),
                              sak=0x18, classic_type="4K", block_count=256)
    parsed = parse_text(f.to_text())
    assert parsed.device_type == "Mifare Classic"
    assert parsed.get("Mifare Classic type") == "4K"
    assert parsed.get("Block 0") == "??"
    assert parsed.get("Block 255") == "??"
    assert len(parsed.get_prefixed("Block ")) == 256


def test_mifare_classic_known_blocks_from_a_dictionary_attack_are_written_as_hex():
    known = {0: bytes(range(16)), 3: bytes.fromhex("FFFFFFFFFFFFFF078069FFFFFFFFFFFF")[:16]}
    f = build_mifare_classic(uid=bytes.fromhex("BAE27C9D"), atqa=bytes.fromhex("0002"),
                              sak=0x08, classic_type="1K", block_count=64, blocks=known)
    parsed = parse_text(f.to_text())
    assert parsed.get("Block 0") == "00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F"
    assert parsed.get("Block 3") == "FF FF FF FF FF FF FF 07 80 69 FF FF FF FF FF FF"
    # Blocks the attack never read (or that weren't passed at all) stay
    # unknown -- never invented from a partial read.
    assert parsed.get("Block 1") == "??"
    assert parsed.get("Block 63") == "??"


def test_mifare_classic_without_blocks_argument_is_unchanged():
    f = build_mifare_classic(uid=bytes.fromhex("BAE27C9D"), atqa=bytes.fromhex("0002"),
                              sak=0x18, classic_type="4K", block_count=256)
    parsed = parse_text(f.to_text())
    assert parsed.get("Block 0") == "??"


def test_mifare_desfire_round_trip():
    f = build_mifare_desfire(uid=bytes.fromhex("042F190ACD6680"), atqa=bytes.fromhex("0344"),
                              sak=0x20, ats=bytes.fromhex("067577810280"))
    parsed = parse_text(f.to_text())
    assert parsed.device_type == "Mifare DESFire"
    assert parsed.get("ATS") == "06 75 77 81 02 80"


def test_ntag_ultralight_full_dump():
    pages = [bytes([i, i, i, i]) for i in range(45)]
    f = build_ntag_ultralight(uid=bytes.fromhex("0485905412"), atqa=bytes.fromhex("0044"), sak=0x00,
                               ntag_type="NTAG213", pages=pages, pages_complete=True)
    parsed = parse_text(f.to_text())
    assert parsed.device_type == "NTAG/Ultralight"
    assert parsed.get("NTAG/Ultralight type") == "NTAG213"
    assert parsed.get("Pages total") == "45"
    assert parsed.get("Pages read") == "45"
    assert parsed.get("Page 0") == "00 00 00 00"
    assert parsed.get("Page 44") == "2C 2C 2C 2C"


def test_ntag_ultralight_partial_dump_does_not_invent_pages():
    pages = [bytes([i, i, i, i]) for i in range(8)]   # only the NDEF-area pages
    f = build_ntag_ultralight(uid=bytes.fromhex("0485905412"), atqa=bytes.fromhex("0044"), sak=0x00,
                               ntag_type=None, pages=pages, pages_complete=False)
    parsed = parse_text(f.to_text())
    assert parsed.get("Pages total") == "8"   # honest: what we actually read, not an invented total
    assert parsed.get("Pages read") == "8"
    assert parsed.get("NTAG/Ultralight type") is None   # unknown chip -- never guessed
    assert len(parsed.get_prefixed("Page ")) == 8


def test_emv_extension_has_its_own_filetype_and_extra_fields():
    f = build_emv_extension(
        uid=bytes.fromhex("0411223344"), atqa=bytes.fromhex("0344"), sak=0x20,
        ats=bytes.fromhex("067577810280"),
        pan="4111 1111 1111 1111", expiry="12/28", cardholder="J DOE", aid="A0000000031010",
    )
    parsed = parse_text(f.to_text())
    assert parsed.filetype == "flint EMV device"
    assert parsed.is_emv_extension is True
    assert parsed.device_type == "ISO14443-4A"   # still a valid standard device type underneath
    assert parsed.get("PAN") == "4111 1111 1111 1111"
    assert parsed.get("Cardholder") == "J DOE"
    assert "# flint-only extension" in f.to_text()


def test_parse_rejects_unknown_filetype():
    with pytest.raises(NfcFileError):
        parse_text("Filetype: Something Else\nVersion: 1\n")


def test_parse_rejects_malformed_line():
    with pytest.raises(NfcFileError):
        parse_text("Filetype: Flipper NFC device\nVersion 4\n")  # missing colon


def test_parse_rejects_unknown_device_type():
    with pytest.raises(NfcFileError):
        parse_text("Filetype: Flipper NFC device\nVersion: 4\nDevice type: Something Else\n")


def test_real_flipper_fixture_round_trips_unknown_fields():
    original = parse_path(_FIXTURES / "ntag213_real_flipper.nfc")
    assert original.get("Signature") is not None
    assert original.get("Counter 0") == "0"
    # Rewriting unchanged must keep every field this module does not
    # understand -- Signature/Mifare version/Counter/Tearing/Failed
    # authentication attempts are not modelled by any builder above.
    rewritten = parse_text(original.to_text())
    assert rewritten.get("Signature") == original.get("Signature")
    assert rewritten.get("Failed authentication attempts") == "0"
    assert rewritten.get("Page 3") == "E1 10 6D 00"
