from __future__ import annotations

import socket
from pathlib import Path

_WEB_DIR = Path(__file__).parent
_INSTALL_SH_TMPL = _WEB_DIR / "install.sh.tmpl"
_INSTALL_HTML_TMPL = _WEB_DIR / "install.html.tmpl"
_UNINSTALL_SH_TMPL = _WEB_DIR / "uninstall.sh.tmpl"


def device_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def device_hostname() -> str:
    try:
        return socket.gethostname()
    except Exception:
        return "codegotchi"


def install_sh(ip: str) -> bytes:
    content = (
        _INSTALL_SH_TMPL.read_text()
        .replace("__IP__", ip)
        .replace("__HOSTNAME__", device_hostname())
        .replace("__PORT__", "7801")
        .replace("__APPROVAL_PORT__", "7802")
    )
    return content.encode()


def install_html(ip: str) -> bytes:
    return _INSTALL_HTML_TMPL.read_text().format(ip=ip, hostname=device_hostname()).encode()


def uninstall_sh(ip: str) -> bytes:
    return _UNINSTALL_SH_TMPL.read_bytes()
