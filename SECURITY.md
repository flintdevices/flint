# Security Policy

## Scope

This policy covers vulnerabilities **in flint itself** — e.g. a crash,
memory-safety bug, privilege escalation, command injection, or a flaw that
lets flint be exploited by a third party (a malicious Wi-Fi AP, a crafted NFC
tag, a malicious input over the web UI, etc.).

It does **not** cover:

- Reports describing how to use flint's offensive tools (deauth, evil twin,
  handshake capture, and similar) against a network or device. Flint is
  intended solely for authorized security testing, penetration testing on
  systems you own or have explicit written permission to test, and
  educational research — see the legal notice in [README.md](README.md).
  Questions or requests for help using these tools against unauthorized
  targets will be closed without response.
- General bugs with no security impact (functional issues, UI glitches,
  missing features) — file those as a normal [GitHub issue](https://github.com/flintdevices/flint/issues)
  instead.

## Reporting a Vulnerability

**Do not open a public GitHub issue for a security vulnerability.**

Report it privately through GitHub's
[Security Advisories](https://github.com/flintdevices/flint/security/advisories/new)
("Report a vulnerability" under the repository's Security tab). This opens a
private discussion with the maintainers and lets us coordinate a fix and a
disclosure timeline with you before any details become public.

Please include:

- The affected component (tool id, HAL module, web UI, etc.) and, if known,
  the file/function
- Steps to reproduce, or a proof of concept
- The impact you believe this has
- Target this was found on (emulator / CardputerZero / RPi 3B) and the flint
  version or commit

## Response

We aim to acknowledge new reports within 7 days. Confirmed vulnerabilities
will be fixed and a new release published; we will credit the reporter in the
release notes unless you ask us not to.
