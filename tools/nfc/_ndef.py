"""NDEF message parser for the NFC tools (issue #65).

Validation is ported 1:1 from the vendor parser
(Cap-CC1101-NFC/src/nfc/ndef_parser.cpp): a message the vendor app rejects is
rejected here with the same reason. Additions on top of that port, both
degrade to plain records rather than failing the message:

* Smart Poster ('Sp') is unpacked into its URI and title.
* Wi-Fi Simple Configuration credentials (application/vnd.wfa.wsc) are decoded
  into SSID / auth type / network key.

Pure logic, no I/O, no flint imports.
"""
from __future__ import annotations

from dataclasses import dataclass

_MB, _ME, _CF, _SR, _IL = 0x80, 0x40, 0x20, 0x10, 0x08
_TNF_MASK = 0x07
_TNF_EMPTY, _TNF_WELL_KNOWN, _TNF_MIME, _TNF_EXTERNAL, _TNF_UNKNOWN, _TNF_UNCHANGED, _TNF_RESERVED = 0, 1, 2, 4, 5, 6, 7

_MAX_POSTER_DEPTH = 2
_PREVIEW_LEN = 64

URI_PREFIXES = (
    "", "http://www.", "https://www.", "http://", "https://", "tel:", "mailto:",
    "ftp://anonymous:anonymous@", "ftp://ftp.", "ftps://", "sftp://", "smb://", "nfs://",
    "ftp://", "dav://", "news:", "telnet://", "imap:", "rtsp://", "urn:", "pop:", "sip:",
    "sips:", "tftp:", "btspp://", "btl2cap://", "btgoep://", "tcpobex://", "irdaobex://",
    "file://", "urn:epc:id:", "urn:epc:tag:", "urn:epc:pat:", "urn:epc:raw:", "urn:epc:",
    "urn:nfc:",
)

_WSC_MIME = "application/vnd.wfa.wsc"
_WSC_CREDENTIAL, _WSC_SSID, _WSC_AUTH, _WSC_KEY = 0x100E, 0x1045, 0x1003, 0x1027
_WSC_AUTH_NAMES = {
    0x0001: "Open",
    0x0002: "WPA-Personal",
    0x0004: "Shared",
    0x0008: "WPA-Enterprise",
    0x0010: "WPA2-Enterprise",
    0x0020: "WPA2-Personal",
    0x0022: "WPA/WPA2-Personal",
}


class NdefError(ValueError):
    """The message is not a valid NDEF message; str() says why."""


@dataclass(frozen=True)
class NdefRecord:
    kind: str                            # URI | TEXT | WIFI | POSTER | MIME | EMPTY | OTHER
    type: str
    fields: "tuple[tuple[str, str], ...]"  # labelled values for the detail view
    summary: str = ""                    # short text for the table cell; "" = nothing readable


def _printable(data: bytes, limit: int = _PREVIEW_LEN) -> str:
    text = data[:limit].decode("utf-8", errors="replace")
    text = "".join(ch if ch.isprintable() else "." for ch in text)
    return text + ("…" if len(data) > limit else "")


def _wsc_attributes(data: bytes) -> "list[tuple[int, bytes]]":
    """Flat TLV walk; stops quietly at the first truncated attribute."""
    attrs: list[tuple[int, bytes]] = []
    i = 0
    while i + 4 <= len(data):
        attr_id = int.from_bytes(data[i:i + 2], "big")
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if i + 4 + length > len(data):
            break
        attrs.append((attr_id, data[i + 4:i + 4 + length]))
        i += 4 + length
    return attrs


def _decode_wifi(payload: bytes) -> "tuple[tuple[str, str], ...] | None":
    attrs = _wsc_attributes(payload)
    for attr_id, value in list(attrs):
        if attr_id == _WSC_CREDENTIAL:
            attrs.extend(_wsc_attributes(value))
    found = {attr_id: value for attr_id, value in attrs}
    ssid = found.get(_WSC_SSID)
    if not ssid:
        return None
    out = [("SSID", ssid.decode("utf-8", errors="replace"))]
    auth = found.get(_WSC_AUTH)
    if auth is not None and len(auth) == 2:
        code = int.from_bytes(auth, "big")
        out.append(("AUTH", _WSC_AUTH_NAMES.get(code, f"0x{code:04X}")))
    key = found.get(_WSC_KEY)
    if key:
        out.append(("KEY", key.decode("utf-8", errors="replace")))
    return tuple(out)


def _decode_text(payload: bytes) -> NdefRecord:
    if not payload:
        raise NdefError("NDEF Text record has no status byte")
    status = payload[0]
    if status & 0x40:
        raise NdefError("NDEF Text record uses the reserved status bit")
    lang_len = status & 0x3F
    if lang_len > len(payload) - 1:
        raise NdefError("NDEF Text record language code exceeds its payload")
    lang = payload[1:1 + lang_len].decode("ascii", errors="replace")
    body = payload[1 + lang_len:]
    codec = "utf-16" if status & 0x80 else "utf-8"
    value = body.decode(codec, errors="replace")
    fields = (("TEXT", value),) + ((("LANG", lang),) if lang else ())
    return NdefRecord("TEXT", "T", fields, value)


def _decode_uri(payload: bytes) -> NdefRecord:
    if not payload:
        raise NdefError("NDEF URI record has no identifier code")
    code = payload[0]
    prefix = URI_PREFIXES[code] if code < len(URI_PREFIXES) else ""
    value = prefix + payload[1:].decode("utf-8", errors="replace")
    return NdefRecord("URI", "U", (("URI", value),), value)


def _decode_poster(payload: bytes, depth: int) -> "NdefRecord | None":
    if depth >= _MAX_POSTER_DEPTH:
        return None
    try:
        inner = parse_message(payload, _depth=depth + 1)
    except NdefError:
        return None
    uri = next((r for r in inner if r.kind == "URI"), None)
    title = next((r for r in inner if r.kind == "TEXT"), None)
    fields: list[tuple[str, str]] = []
    if uri is not None:
        fields.append(("URI", uri.summary))
    if title is not None:
        fields.append(("TITLE", title.summary))
    if not fields:
        return None
    return NdefRecord("POSTER", "Sp", tuple(fields), uri.summary if uri is not None else fields[0][1])


def _decode_record(tnf: int, rtype: bytes, payload: bytes, depth: int) -> NdefRecord:
    type_name = rtype.decode("ascii", errors="replace")

    if tnf == _TNF_EMPTY:
        return NdefRecord("EMPTY", "", ())

    if tnf == _TNF_WELL_KNOWN and rtype == b"T":
        return _decode_text(payload)
    if tnf == _TNF_WELL_KNOWN and rtype == b"U":
        return _decode_uri(payload)
    if tnf == _TNF_WELL_KNOWN and rtype == b"Sp":
        poster = _decode_poster(payload, depth)
        if poster is not None:
            return poster

    if tnf == _TNF_MIME:
        if type_name == _WSC_MIME:
            wifi = _decode_wifi(payload)
            if wifi is not None:
                return NdefRecord("WIFI", type_name, wifi, f"WiFi {wifi[0][1]}")
        return NdefRecord("MIME", type_name, (("MIME", type_name), ("DATA", _printable(payload))), type_name)

    return NdefRecord("OTHER", type_name, (("RECORD", type_name or "-"), ("SIZE", f"{len(payload)} B")))


class NdefBuildError(ValueError):
    """A build_*_record() input cannot be encoded (empty required field)."""


def _wsc_attr(attr_id: int, value: bytes) -> bytes:
    return attr_id.to_bytes(2, "big") + len(value).to_bytes(2, "big") + value


def build_uri_record(uri: str) -> bytes:
    """Single-record NDEF message (MB|ME|SR) with a URI record. Picks the
    longest matching well-known prefix from URI_PREFIXES (e.g. "https://www."
    over "https://") so the stored URI is as short as possible, mirroring
    what parse_message()'s URI_PREFIXES table expands back on read."""
    if not uri:
        raise NdefBuildError("URI is empty")
    code, rest = 0, uri
    for candidate, prefix in sorted(enumerate(URI_PREFIXES), key=lambda kv: -len(kv[1])):
        if prefix and uri.startswith(prefix):
            code, rest = candidate, uri[len(prefix):]
            break
    payload = bytes([code]) + rest.encode("utf-8")
    return bytes([_MB | _ME | _SR | _TNF_WELL_KNOWN, 1, len(payload), ord("U")]) + payload


def build_text_record(text: str, lang: str = "en") -> bytes:
    """Single-record NDEF message (MB|ME|SR) with a UTF-8 Text record."""
    if not text:
        raise NdefBuildError("text is empty")
    lang_b = lang.encode("ascii")
    payload = bytes([len(lang_b)]) + lang_b + text.encode("utf-8")
    return bytes([_MB | _ME | _SR | _TNF_WELL_KNOWN, 1, len(payload), ord("T")]) + payload


def build_wifi_record(ssid: str, password: str = "", auth: str = "WPA2-Personal") -> bytes:
    """Single-record NDEF message (MB|ME|SR) with a Wi-Fi Simple Configuration
    (application/vnd.wfa.wsc) credential — the counterpart to _decode_wifi()."""
    if not ssid:
        raise NdefBuildError("SSID is empty")
    auth_code = next((code for code, name in _WSC_AUTH_NAMES.items() if name == auth), 0x0020)
    credential = _wsc_attr(_WSC_SSID, ssid.encode("utf-8")) + _wsc_attr(_WSC_AUTH, auth_code.to_bytes(2, "big"))
    if password:
        credential += _wsc_attr(_WSC_KEY, password.encode("utf-8"))
    payload = _wsc_attr(_WSC_CREDENTIAL, credential)
    mime = _WSC_MIME.encode("ascii")
    return bytes([_MB | _ME | _SR | _TNF_MIME, len(mime), len(payload)]) + mime + payload


def build_vcard_record(name: str, phone: str = "") -> bytes:
    """Single-record NDEF message with a text/vcard MIME record (vCard 3.0)."""
    if not name:
        raise NdefBuildError("name is empty")
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"FN:{name}"]
    if phone:
        lines.append(f"TEL:{phone}")
    lines.append("END:VCARD")
    body = ("\r\n".join(lines) + "\r\n").encode("utf-8")
    mime = b"text/vcard"
    if len(body) < 0xFF:
        return bytes([_MB | _ME | _SR | _TNF_MIME, len(mime), len(body)]) + mime + body
    return bytes([_MB | _ME | _TNF_MIME, len(mime)]) + len(body).to_bytes(4, "big") + mime + body


def parse_message(data: bytes, *, _depth: int = 0) -> "list[NdefRecord]":
    """Parses one NDEF message. Raises NdefError (with a human-readable reason)
    for anything the vendor parser would reject."""
    if not data:
        raise NdefError("NDEF message is empty")

    pos = 0
    records: list[NdefRecord] = []
    first = True
    ended = False

    def take(n: int, what: str) -> bytes:
        nonlocal pos
        if n > len(data) - pos:
            raise NdefError(what)
        chunk = data[pos:pos + n]
        pos += n
        return chunk

    while pos < len(data):
        if ended:
            raise NdefError("NDEF message contains data after its ME record")

        header = take(1, "NDEF record header is truncated")[0]
        message_begin = bool(header & _MB)
        record_end = bool(header & _ME)
        tnf = header & _TNF_MASK

        if first != message_begin:
            raise NdefError("First NDEF record is missing MB" if first else "NDEF record after the first record sets MB")
        if header & _CF:
            raise NdefError("Chunked NDEF records are not supported")
        if tnf == _TNF_UNCHANGED:
            raise NdefError("TNF Unchanged is only valid in chunked NDEF records")
        if tnf == _TNF_RESERVED:
            raise NdefError("NDEF record uses reserved TNF")

        type_len = take(1, "NDEF record is missing its type length")[0]
        if header & _SR:
            payload_len = take(1, "Short NDEF record is missing its payload length")[0]
        else:
            payload_len = int.from_bytes(take(4, "NDEF record has a truncated 32-bit payload length"), "big")
        id_len = take(1, "NDEF record is missing its ID length")[0] if header & _IL else 0

        if tnf == _TNF_EMPTY and (type_len or id_len or payload_len):
            raise NdefError("TNF Empty record contains a type, ID, or payload")
        if _TNF_WELL_KNOWN <= tnf <= _TNF_EXTERNAL and type_len == 0:
            raise NdefError("Typed NDEF record has an empty type")
        if tnf == _TNF_UNKNOWN and type_len:
            raise NdefError("TNF Unknown record contains a type")

        rtype = take(type_len, "NDEF record type exceeds the message boundary")
        take(id_len, "NDEF record ID exceeds the message boundary")
        payload = take(payload_len, "NDEF record payload exceeds the message boundary")

        records.append(_decode_record(tnf, rtype, payload, _depth))
        first = False
        ended = record_end

    if not ended:
        raise NdefError("NDEF message is missing its ME record")
    return records
