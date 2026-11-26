"""EMV contactless bank card reader (issue #67): PAN, expiry, cardholder
name, country/currency, CVM list, and (when the card exposes one) a
transaction log, read via the public PPSE -> SELECT AID -> GPO -> READ
RECORD flow every EMV contactless card answers to any reader -- no PIN, no
key, no crypto. This is by design: EMV leaks this data to any reader that
asks, which is the whole reason this feature exists.

Ported from Raspyjack's nfc_emv.py (TLV walk, PAN/expiry/CVM formatting,
transaction log via GET DATA + AFL/log-format), adapted to:
- take a `transceive` callback instead of a concrete reader driver, so this
  stays pure logic with no HAL/UI dependency (mirrors tools/nfc/_ndef.py);
- explicitly split each R-APDU into data + SW1SW2 and check the status word,
  instead of letting the raw trailing SW bytes fall through the TLV walk.

Pure logic, no I/O, no flint imports.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

Transceive = Callable[[bytes], "bytes | None"]

_SW_OK = b"\x90\x00"

KNOWN_AIDS: "tuple[tuple[str, str], ...]" = (
    ("Visa", "A0000000031010"),
    ("Visa Electron", "A0000000032010"),
    ("Mastercard", "A0000000041010"),
    ("Maestro", "A0000000043060"),
    ("CB", "A0000000421010"),
    ("Amex", "A00000002501"),
    ("JCB", "A0000000651010"),
    ("Discover", "A0000001523010"),
    ("UnionPay", "A000000333010101"),
    ("Mir", "A0000006581010"),
    ("Interac", "A0000002771010"),
)

CURRENCY_CODES = {
    "0978": "EUR", "0840": "USD", "0826": "GBP", "0756": "CHF",
    "0124": "CAD", "0392": "JPY", "0036": "AUD", "0156": "CNY",
    "0985": "PLN", "0643": "RUB", "0946": "RON", "0203": "CZK",
    "0348": "HUF", "0752": "SEK", "0578": "NOK", "0208": "DKK",
    "0986": "BRL", "0484": "MXN", "0949": "TRY", "0410": "KRW",
}

COUNTRY_CODES = {
    "0250": "France", "0840": "USA", "0826": "UK", "0276": "Germany",
    "0380": "Italy", "0724": "Spain", "0056": "Belgium", "0756": "Switzerland",
    "0124": "Canada", "0392": "Japan", "0036": "Australia", "0616": "Poland",
    "0528": "Netherlands", "0620": "Portugal", "0040": "Austria", "0986": "Brazil",
}

CVM_METHODS = {
    0x00: "Fail CVM", 0x01: "Plaintext PIN offline", 0x02: "Enciphered PIN online",
    0x03: "Plaintext PIN offline + sign", 0x04: "Enciphered PIN offline",
    0x1E: "Signature", 0x1F: "No CVM required",
    0x20: "Contactless - No CVM", 0x3F: "No CVM required",
}

_MAX_TX_RECORDS = 20


@dataclass
class EmvApp:
    name: str
    aid: str
    label: str = ""
    log_sfi: "int | None" = None
    log_max: int = 10


@dataclass
class EmvResult:
    pan: str = ""
    expiry: str = ""
    effective: str = ""
    name: str = ""
    pan_seq: str = ""
    country: str = ""
    currency: str = ""
    language: str = ""
    app_version: str = ""
    atc: str = ""
    pin_tries: str = ""
    service_code: str = ""
    cvm: "list[str]" = field(default_factory=list)
    apps: "list[EmvApp]" = field(default_factory=list)
    transactions: "list[dict]" = field(default_factory=list)
    # Which step failed and why (e.g. "GPO: SW=6985"), in the order they
    # happened -- most cards that answer PPSE/SELECT but withhold PAN data
    # do so for one identifiable reason (a PDOL mismatch, a locked
    # application, ...), and surfacing the actual status word beats a bare
    # "no PAN read" for anyone trying to tell those apart.
    diagnostics: "list[str]" = field(default_factory=list)


def _split_sw(response: "bytes | None") -> "tuple[bytes, bytes] | None":
    """Splits an R-APDU into (data, sw). None if too short or SW != 9000."""
    if response is None or len(response) < 2:
        return None
    data, sw = bytes(response[:-2]), bytes(response[-2:])
    return (data, sw) if sw == _SW_OK else None


def _exchange(transceive: Transceive, apdu: bytes, label: str, result: EmvResult) -> "bytes | None":
    """Like _split_sw(transceive(apdu)), but records a diagnostic on
    `result` naming the step and status word when it fails, instead of
    silently discarding why."""
    response = transceive(apdu)
    if response is None or len(response) < 2:
        result.diagnostics.append(f"{label}: no response")
        del result.diagnostics[:-5]
        return None
    data, sw = bytes(response[:-2]), bytes(response[-2:])
    if sw != _SW_OK:
        result.diagnostics.append(f"{label}: SW={sw.hex().upper()}")
        del result.diagnostics[:-5]
        return None
    return data


def _parse_dol(dol: bytes) -> "list[tuple[int, int]]":
    """A Data Object List (PDOL/CDOL) is a sequence of (tag, length) pairs
    naming what the terminal should supply -- entries carry no value bytes
    of their own, unlike ordinary TLV, so this cannot reuse _parse_tlv()."""
    entries: list[tuple[int, int]] = []
    i = 0
    while i < len(dol):
        tag = dol[i]
        i += 1
        if (tag & 0x1F) == 0x1F:
            while i < len(dol):
                tag = (tag << 8) | dol[i]
                more = bool(dol[i] & 0x80)
                i += 1
                if not more:
                    break
        if i >= len(dol):
            break
        length = dol[i]
        i += 1
        entries.append((tag, length))
    return entries


# Terminal Transaction Qualifiers (tag 9F66): byte 1 bit 0x20 = qVSDC
# supported, 0x04 = online PIN supported, 0x02 = signature supported. Visa's
# PDOL asks for it first; an all-zero TTQ reads as "this terminal supports no
# contactless mode" and the card refuses GPO with SW=6985.
_TTQ_TAG = 0x9F66
_TTQ_VALUE = bytes([0x26, 0x00, 0x00, 0x00])


def _pdol_field(tag: int, length: int) -> bytes:
    """Value to send for one PDOL entry: zeros, except the TTQ, which must
    advertise a contactless mode for the card to proceed."""
    if tag == _TTQ_TAG and length == len(_TTQ_VALUE):
        return _TTQ_VALUE
    return bytes(length)


def _build_gpo_command(pdol: "bytes | None") -> bytes:
    """GET PROCESSING OPTIONS, with a PDOL-conformant data field when the
    card declared one (tag 0x9F38 in the SELECT AID response) -- some cards
    reject GPO outright (SW != 9000) if the data field's length doesn't
    match what they asked for, which silently ended the whole read right
    after SELECT (issue #67 follow-up, 2026-09-26: a real card returned
    only its app label, no PAN, no records). Filled with zero bytes: a
    reader not performing a real transaction has no genuine amount, date
    or unpredictable number to supply, but cards only enforce the DOL's
    *length* offline, not its content (the TTQ is the exception, see
    _pdol_field) -- the same approach read-only tools
    like Proxmark's `hf emv` use. A card without a PDOL (this function's
    original, still common case) gets the same empty-data GPO as before.
    """
    if not pdol:
        value = b""
    else:
        value = b"".join(_pdol_field(tag, length) for tag, length in _parse_dol(pdol))
    data_field = bytes([0x83, len(value)]) + value if len(value) < 0x80 \
        else bytes([0x83, 0x81, len(value)]) + value
    return bytes([0x80, 0xA8, 0x00, 0x00, len(data_field)]) + data_field + b"\x00"


def _parse_tlv(data: bytes) -> "list[tuple[int, bytes]]":
    """Flat (tag, value) list; recurses into BER-TLV constructed tags (bit
    0x20 of the first tag byte) so a tag can be found at any nesting depth."""
    results: list[tuple[int, bytes]] = []
    i = 0
    while i < len(data):
        b = data[i]
        if b in (0x00, 0xFF):
            i += 1
            continue
        tag = b
        i += 1
        if (b & 0x1F) == 0x1F:
            while i < len(data):
                tag = (tag << 8) | data[i]
                more = bool(data[i] & 0x80)
                i += 1
                if not more:
                    break
        if i >= len(data):
            break
        length = data[i]
        i += 1
        if length == 0x81:
            if i >= len(data):
                break
            length = data[i]
            i += 1
        elif length == 0x82:
            if i + 1 >= len(data):
                break
            length = (data[i] << 8) | data[i + 1]
            i += 2
        elif length > 0x82:
            break
        if i + length > len(data):
            length = len(data) - i
        value = data[i:i + length]
        i += length
        if b & 0x20:
            results.extend(_parse_tlv(value))
        else:
            results.append((tag, value))
    return results


def _format_pan(raw: bytes) -> str:
    hex_str = raw.hex().upper()
    if "D" in hex_str:
        pan = hex_str.split("D")[0]
    elif "F" in hex_str:
        pan = hex_str.rstrip("F")
    else:
        pan = hex_str
    return " ".join(pan[i:i + 4] for i in range(0, len(pan), 4))


def mask_pan(pan: str) -> str:
    """First 6 + last 4 digits, matching the convention printed on a real
    receipt -- used for the on-screen table/summary, never for the loot file."""
    digits = pan.replace(" ", "")
    if len(digits) <= 10:
        return pan
    return f"{digits[:6]} **** {digits[-4:]}"


def _format_expiry(raw: bytes) -> str:
    h = raw.hex()
    return f"{h[2:4]}/20{h[0:2]}" if len(h) >= 4 else h


def _format_name(raw: bytes) -> str:
    name = raw.decode("ascii", errors="replace").strip()
    if "/" in name:
        last, first = name.split("/", 1)
        return f"{first.strip()} {last.strip()}"
    return name


def _parse_cvm_list(raw: bytes) -> "list[str]":
    methods = []
    for i in range(8, len(raw), 2):
        if i + 1 >= len(raw):
            break
        code = raw[i] & 0x3F
        cond = raw[i + 1]
        name = CVM_METHODS.get(code, f"Method 0x{code:02X}")
        cond_str = {0x00: "always", 0x03: "if terminal supports", 0x06: "if < floor limit",
                    0x08: "if > CVM limit", 0x09: "if > floor limit"}.get(cond, "")
        methods.append(f"{name} ({cond_str})" if cond_str else name)
    return methods


def _parse_tx_record(raw: bytes, log_format: bytes) -> dict:
    tx: dict = {}
    offset = 0
    for tag, length_hint in (_parse_tlv(log_format) if log_format else []):
        ln = len(length_hint)
        if offset + ln > len(raw):
            break
        val = raw[offset:offset + ln]
        offset += ln
        if tag == 0x9A:
            tx["date"] = f"20{val[0]:02x}/{val[1]:02x}/{val[2]:02x}"
        elif tag == 0x9F21:
            tx["time"] = f"{val[0]:02x}:{val[1]:02x}:{val[2]:02x}"
        elif tag in (0x9F02, 0x81):
            tx["amount"] = f"{int(val.hex()) / 100:.2f}"
        elif tag == 0x5F2A:
            tx["currency"] = CURRENCY_CODES.get(val.hex(), val.hex().lstrip("0") or "0")
        elif tag == 0x9F1A:
            tx["country"] = COUNTRY_CODES.get(val.hex(), val.hex())
        elif tag == 0x9C:
            tx["type"] = {0x00: "Purchase", 0x01: "Cash"}.get(val[0], f"0x{val[0]:02x}")
    if not tx and len(raw) >= 10:
        tx["raw"] = raw.hex()
    return tx


def read_emv(transceive: Transceive) -> "EmvResult | None":
    """Runs SELECT PPSE -> (for each recognised AID) SELECT -> GPO ->
    READ RECORD -> GET DATA -> transaction log. Returns None only if PPSE
    itself fails (not an EMV card, or nothing answered); a card that answers
    PPSE but nothing else still comes back with `apps` populated."""
    ppse = bytes.fromhex("00A404000E325041592E5359532E444446303100")
    split = _split_sw(transceive(ppse))
    if split is None:
        return None
    ppse_data, _sw = split

    result = EmvResult()
    for tag, val in _parse_tlv(ppse_data):
        if tag == 0x4F:
            for name, known_aid in KNOWN_AIDS:
                if val.hex().upper().startswith(known_aid.upper()):
                    result.apps.append(EmvApp(name=name, aid=val.hex().upper()))
                    break

    for aid_name, aid in KNOWN_AIDS:
        _try_application(transceive, result, aid_name, aid)
        if result.pan:
            break

    return result


def _try_application(transceive: Transceive, result: EmvResult, aid_name: str, aid: str) -> None:
    # SELECT failures are not recorded as diagnostics: most of KNOWN_AIDS
    # will legitimately not be present on any given card, and that's not
    # informative noise worth keeping (unlike a failure *after* an
    # application actually selected, which is a real problem with that
    # specific application).
    aid_bytes = bytes.fromhex(aid)
    select_split = _split_sw(transceive(bytes.fromhex("00A40400") + bytes([len(aid_bytes)]) + aid_bytes + b"\x00"))
    if select_split is None:
        return
    select_data, _sw = select_split

    app = EmvApp(name=aid_name, aid=aid)
    pdol: "bytes | None" = None
    for tag, val in _parse_tlv(select_data):
        if tag == 0x50:
            app.label = val.decode("ascii", errors="replace")
        elif tag == 0x5F2D:
            result.language = val.decode("ascii", errors="replace")
        elif tag == 0x9F08 and len(val) >= 2:
            result.app_version = f"{val[0]}.{val[1]}"
        elif tag == 0x9F4D and len(val) >= 2:
            app.log_sfi, app.log_max = val[0], val[1]
        elif tag == 0x9F38:
            pdol = val
    existing = next((a for a in result.apps if a.aid == aid), None)
    if existing is not None:
        existing.label, existing.log_sfi, existing.log_max = app.label, app.log_sfi, app.log_max
    elif app.label:
        result.apps.append(app)

    gpo_data = _exchange(transceive, _build_gpo_command(pdol), f"{aid_name} GPO", result)
    if gpo_data is None:
        return

    # GPO answers in one of two formats: format 2 (constructed tag 0x77,
    # already flattened by _parse_tlv's recursion) carries the AFL under its
    # own tag 0x94; format 1 (tag 0x80) has no sub-tags at all -- AIP and AFL
    # are just concatenated raw inside the 0x80 value (AIP first, 2 bytes).
    gpo_tags = dict(_parse_tlv(gpo_data))
    afl = gpo_tags.get(0x94)
    if afl is None:
        afl = gpo_tags.get(0x80, b"")[2:]
    records = []
    for i in range(0, len(afl), 4):
        if i + 2 >= len(afl):
            break
        sfi = (afl[i] >> 3) & 0x1F
        for rec in range(afl[i + 1], afl[i + 2] + 1):
            records.append((sfi, rec))
    if not records:
        records = [(sfi, rec) for sfi in (1, 2, 3) for rec in (1, 2, 3)]

    for sfi, rec in records:
        _read_record(transceive, result, sfi, rec)

    _read_get_data(transceive, result)
    if app.log_sfi:
        _read_transaction_log(transceive, result, app.log_sfi, app.log_max)


def _read_record(transceive: Transceive, result: EmvResult, sfi: int, rec: int) -> None:
    p2 = (sfi << 3) | 0x04
    data = _exchange(transceive, bytes([0x00, 0xB2, rec, p2, 0x00]), f"READ RECORD sfi={sfi} rec={rec}", result)
    if data is None:
        return
    for tag, val in _parse_tlv(data):
        if tag == 0x57:
            pan = _format_pan(val)
            if len(pan.replace(" ", "")) >= 12:
                result.pan = pan
            h = val.hex().upper()
            d_idx = h.find("D")
            if 0 < d_idx and d_idx + 5 <= len(h):
                result.expiry = f"{h[d_idx + 3:d_idx + 5]}/20{h[d_idx + 1:d_idx + 3]}"
                if d_idx + 8 <= len(h):
                    result.service_code = h[d_idx + 5:d_idx + 8]
        elif tag == 0x5A and not result.pan:
            result.pan = _format_pan(val)
        elif tag == 0x5F24 and not result.expiry:
            result.expiry = _format_expiry(val)
        elif tag == 0x5F25:
            result.effective = _format_expiry(val)
        elif tag == 0x5F20:
            result.name = _format_name(val)
        elif tag == 0x5F28:
            result.country = COUNTRY_CODES.get(val.hex(), val.hex())
        elif tag == 0x5F34:
            result.pan_seq = str(int(val.hex()))
        elif tag == 0x9F42:
            result.currency = CURRENCY_CODES.get(val.hex(), val.hex())
        elif tag == 0x8E:
            result.cvm = _parse_cvm_list(val)


def _read_get_data(transceive: Transceive, result: EmvResult) -> None:
    atc_split = _split_sw(transceive(bytes([0x80, 0xCA, 0x9F, 0x36, 0x00])))
    if atc_split is not None:
        for tag, val in _parse_tlv(atc_split[0]):
            if tag == 0x9F36:
                result.atc = str(int(val.hex(), 16))
    pin_split = _split_sw(transceive(bytes([0x80, 0xCA, 0x9F, 0x17, 0x00])))
    if pin_split is not None:
        for tag, val in _parse_tlv(pin_split[0]):
            if tag == 0x9F17 and val:
                result.pin_tries = str(val[0])


def _read_transaction_log(transceive: Transceive, result: EmvResult, log_sfi: int, log_max: int) -> None:
    log_format = b""
    fmt_split = _split_sw(transceive(bytes([0x80, 0xCA, 0x9F, 0x4F, 0x00])))
    if fmt_split is not None:
        for tag, val in _parse_tlv(fmt_split[0]):
            if tag == 0x9F4F:
                log_format = val

    for rec in range(1, min(log_max, _MAX_TX_RECORDS) + 1):
        p2 = (log_sfi << 3) | 0x04
        split = _split_sw(transceive(bytes([0x00, 0xB2, rec, p2, 0x00])))
        if split is None:
            break
        tx = _parse_tx_record(split[0], log_format)
        if tx:
            result.transactions.append(tx)
