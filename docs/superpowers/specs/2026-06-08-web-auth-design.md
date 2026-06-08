# Web UI Authentication — Design Spec

**Issue:** #20
**Date:** 2026-06-08
**Status:** Approved for implementation

---

## Summary

Add username/password authentication to the Flint web UI. Any device on the same network can currently control the device, open a terminal, or read loot files without restriction. This spec covers credential management (via the web server tool on-device), session tokens, per-endpoint enforcement, and brute-force protection.

---

## Architecture

```
┌─────────────────────────────────────────────┐
│               FlintWebServer                │
│                                             │
│  process_request() ──► AuthMiddleware       │
│       │                     │               │
│       │          public?    │  protected?   │
│       ▼                     ▼               │
│   /api/auth/*          check token          │
│   /login.html          (header or cookie)   │
│   app.css / app.js          │               │
│   xterm.*              401 / 4401           │
│                             │               │
│                         existing handlers   │
└─────────────────────────────────────────────┘

AuthManager (flint/web/auth.py)
  ├── credential: PBKDF2-HMAC-SHA256 hash, stored via hal.storage_set
  ├── sessions:   dict { token → expires_at }  (in-memory, 24h TTL)
  └── rate_limit: dict { ip → (fail_count, lockout_until) }  (in-memory)
```

---

## Components

### `flint/web/auth.py` — `AuthManager`

Owns all authentication state. Thread-safe (single `threading.Lock`).

**Credential storage:**
- Hash format: `pbkdf2$<salt_b64>$<hash_b64>` stored as a single string
- Algorithm: `hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)`
- Salt: `os.urandom(16)`, regenerated on every `set_credential()` call
- Stored via `hal.storage_set(None, "web_server", "credential", value)`
- Username stored separately: `hal.storage_set(None, "web_server", "username", value)`

**Session tokens:**
- Generated with `secrets.token_hex(32)`
- Stored in `self._sessions: dict[str, float]` → `{token: expires_at}`
- TTL: 24 hours from issuance
- Expired tokens are lazily purged on each `verify_token()` call

**Rate limiting:**
- `self._rate: dict[str, tuple[int, float]]` → `{ip: (fail_count, lockout_until)}`
- 5 consecutive failures → lockout for 300 seconds (5 minutes)
- Counter resets on successful login
- In-memory only — a server restart clears all lockouts

**Public API:**
```python
class AuthManager:
    def __init__(self, hal): ...
    def is_configured(self) -> bool: ...
    def set_credential(self, username: str, password: str) -> None: ...
    def verify_credential(self, ip: str, username: str, password: str) -> str | None:
        # Returns token on success, None on failure. Raises RateLimitError on lockout.
    def verify_token(self, token: str) -> bool: ...
    def revoke_token(self, token: str) -> None: ...
    def reload(self) -> None:  # re-reads from HAL (called after tool saves credentials)
        ...
```

**Errors:**
```python
class RateLimitError(Exception):
    retry_after: int  # seconds until lockout expires
```

---

### Middleware — `process_request()` in `FlintWebServer`

Public paths (no token required):
- `GET /login.html`
- `POST /api/auth/setup`
- `POST /api/auth/login`
- `GET /app.css`, `GET /app.js`, `GET /xterm.*`

All other paths require a valid token. Token lookup order:
1. `Authorization: Bearer <token>` header
2. `Cookie: session=<token>`

If token is missing or invalid:
- HTTP: return `401 Unauthorized` with JSON `{"error": "unauthorized"}`
- WebSocket upgrades: return HTTP `401` (websockets library closes with 4401 on the client side)

If no credential is configured yet:
- `GET /` redirects to `/login.html?setup=1`
- All `/api/*` except `/api/auth/setup` return `403 Forbidden` with `{"error": "setup_required"}`

---

### New HTTP endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/api/auth/setup` | No | Configure username+password. Returns `201` + token. Fails with `409` if already configured. |
| `POST` | `/api/auth/login` | No | Verify credentials, return token. Returns `200 { "token": "..." }` or `401`. Rate-limited per IP. |
| `POST` | `/api/auth/logout` | Yes | Revoke current token. Returns `204`. |

Request body for setup and login:
```json
{ "username": "admin", "password": "s3cr3t" }
```

---

### HTML/JS/CSS split

Current `index.html` (794 lines) is split into:

| File | Content | Served at |
|------|---------|-----------|
| `flint/web/index.html` | HTML structure only (~50 lines) | `GET /` |
| `flint/web/app.css` | All styles | `GET /app.css` |
| `flint/web/app.js` | All JavaScript (device, terminal, sysmon) | `GET /app.js` |
| `flint/web/login.html` | Login + setup modal, self-contained | `GET /login.html` |

`login.html` has no external dependencies (no Google Fonts, no xterm). It uses inline styles and submits to `/api/auth/login` or `/api/auth/setup`.

`app.js` stores the session token in `localStorage` as `flint_session`. It injects `Authorization: Bearer <token>` on all `fetch()` calls and passes it as a query parameter on WebSocket URLs (`?token=<token>`) since the WebSocket API does not support custom headers. The server extracts it from the query string for WebSocket upgrades.

---

### `tools/system/web_server_tool.py` — credential configuration

The tool screen gains a credential configuration form shown when the server is **stopped**:

```
STATUS: STOPPED

USERNAME  [ admin_______]
PASSWORD  [ ************]
          [ SAVE ]

CREDENTIALS: NOT SET
PRESS [OK] TO START
```

- Three focusable elements: `TextInput` (username), `TextInput` (password, masked), `Button` (Save)
- `FocusRing` cycles through them with UP/DOWN; OK activates the focused element
- Save calls `auth_manager.set_credential(username, password)` — the `AuthManager` instance is shared between the tool and the server
- `render()` shows `CREDENTIALS: SET` / `CREDENTIALS: NOT SET` based on `auth_manager.is_configured()`
- When the server is **running**, the form is hidden; only IP, port, and credential status are shown

The `AuthManager` instance is created in `web_server_tool.py` and passed into `FlintWebServer` as a constructor argument. This means credentials saved via the tool are immediately live without a server restart.

---

### `FlintWebServer` constructor change

```python
class FlintWebServer:
    def __init__(
        self,
        registry: Registry,
        remote_input: RemoteInput,
        port: int = 8080,
        screen_cast: Optional[ScreenCast] = None,
        hal: Optional[FlintHAL] = None,
        auth: Optional[AuthManager] = None,  # NEW — None = no auth (backward-compat)
    ): ...
```

When `auth=None`, the server behaves exactly as today (no auth checks). This keeps existing tests passing without modification.

---

## Data flow — first-time setup

```
Browser → GET /           → server → credential not set → 302 /login.html?setup=1
Browser → GET /login.html → server → 200 (public)
User fills username+password, submits
Browser → POST /api/auth/setup { username, password }
Server  → AuthManager.set_credential() → hal.storage_set × 2
Server  → issue token → 201 { "token": "abc..." }
Browser → localStorage.setItem("flint_session", "abc...")
Browser → GET /           → 200 (token valid)
```

## Data flow — subsequent login

```
Browser → GET /          → token missing → 302 /login.html
Browser → POST /api/auth/login { username, password }
Server  → AuthManager.verify_credential(ip, username, password)
          → ok  → 200 { "token": "..." }
          → bad → 401, increment fail_count
          → 5th fail → RateLimitError → 429 { "error": "rate_limited", "retry_after": 300 }
Browser → store token, redirect /
```

---

## Error responses

| Situation | HTTP | Body |
|-----------|------|------|
| Missing/invalid token | 401 | `{"error": "unauthorized"}` |
| Setup not done | 403 | `{"error": "setup_required"}` |
| Already configured (re-setup) | 409 | `{"error": "already_configured"}` |
| Bad credentials | 401 | `{"error": "invalid_credentials"}` |
| Rate limited | 429 | `{"error": "rate_limited", "retry_after": N}` |

---

## Tests — `tests/test_web_auth.py`

- `test_setup_creates_credential` — POST /api/auth/setup returns 201 + token
- `test_setup_rejected_if_already_configured` — 409
- `test_login_success` — valid credentials return token
- `test_login_wrong_password` — 401
- `test_rate_limit_after_5_failures` — 429 on 6th attempt
- `test_protected_endpoint_without_token` — 401 on GET /api/status
- `test_protected_endpoint_with_valid_token` — 200
- `test_logout_invalidates_token` — token rejected after logout
- `test_no_auth_mode_backward_compat` — server with `auth=None` returns 200 on all endpoints
- `test_ws_screen_rejected_without_token` — WS close on missing token
- `test_first_visit_redirects_to_setup` — GET / returns 302 when not configured

Existing `test_web.py` and `test_web_terminal.py` pass without changes (they instantiate `FlintWebServer` without `auth=`).

---

## Security notes

- PBKDF2 with 100k iterations is adequate for an embedded device; bcrypt is not in stdlib and adds a dependency
- Tokens are in-memory only — a restart invalidates all sessions (acceptable for device context)
- WebSocket token via query string is logged in server access logs; acceptable given this is a LAN-only server with no TLS
- Rate limiting is per-IP; does not protect against distributed attacks (out of scope for this threat model)

---

## Out of scope

- TLS/HTTPS (separate concern, requires cert management)
- Recovery token for locked-out users (not implemented — restart clears lockout)
- Multiple user accounts
