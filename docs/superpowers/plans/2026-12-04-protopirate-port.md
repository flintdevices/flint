# ProtoPirate → flint Port: Roadmap Plan

> **For agentic workers:** This is a **roadmap-level plan**, not a bite-sized
> executable plan. It decomposes a ~38.5k-line Flipper Zero firmware app into
> ~30 independently-portable GitHub issues. Each issue, when picked up, is
> implemented through the **`port-to-flint`** skill (Understand → HAL →
> Tool → Verify, with TDD gates) — that is where the bite-sized, no-placeholder
> plan for *that one issue* gets written, against the actual origin source
> (which this document does not reproduce). Do not treat this document as
> something to execute directly with `executing-plans` or
> `subagent-driven-development`.

**Goal:** Port ProtoPirate's automotive rolling-code Sub-GHz toolkit
(decode, encode/emulate, PSA key bruteforce, and supporting UX) from the
Flipper Zero firmware app at `~/git/ProtoPirate` into flint's existing
`tools/rf/` Sub-GHz stack.

**Architecture:** ProtoPirate is built on Flipper's own `lib/subghz` stack
(decoder/encoder blocks, `SubGhzWorker`, CC1101 via `lib/subghz/devices`)
plus a parallel hand-rolled CC1101 register driver for its "Remote Analyzer"
feature. flint's `tools/rf/subghz.py` + `flint/hal/real/rf.py` already cover
the OOK async-serial capture/replay path and a static-code protocol registry
(`tools/rf/protocols.py`, issue #216/#235). This port extends that registry
to rolling-code protocols, adds the crypto primitives they need, adds FSK to
the HAL for the FM-registry protocols, and does **not** duplicate a second
CC1101 driver for Remote Analyzer — any capability gap it reveals becomes a
`RealRfHAL` method, per the HAL layer-isolation rule.

**Tech stack:** Python 3.13, PIL/Pillow rendering (pixie), CC1101 over SPI
(`flint/hal/real/rf.py`), pytest, mock-first HAL (`FLINT_MOCK_HAL=1`).

**Scope decisions (resolved with the user, 2026-12-04):**
- Rolling-code policy: **decode + encode/emulate + PSA key bruteforce** are
  all in scope (supersedes the "decode-only" option left open in issue #216 —
  that issue's comment must be closed out with this decision when Phase 1
  starts).
- FSK: in scope as an explicit HAL phase (0.1), flagged as needing real-
  hardware validation before merge, not deferred indefinitely.
- Third-party keystore/model-DB assets (`assets/keystore/encrypted/*`,
  `assets/models_db/models.txt`): **not in this git repo** (fetched
  externally by the original project). Keystore (OEM key material) is
  **not** to be bundled in flint — provenance/licensing unclear. Model DB
  (make/model → frequency/preset, no keys) is low-risk and may be bundled
  once sourced. Both need a sourcing decision before Phase 5 starts; tracked
  as its own issue, not assumed here.

---

## Dependency graph

```
0.1 FSK HAL ──────────────┬──> Phase 2 (all FM protocols)
0.2 Crypto primitives ────┼──> 1B,1C,1D (AM) and most of Phase 2 (FM)
0.3 Rolling-code registry ─┴──> every protocol issue in Phase 1 & 2
0.4 User keystore storage ────> StarLine, VAG, PSA, Kia V6 (anything needing a key to encode)

Phase 1 (AM, OOK) ──────────────────────────────┐
Phase 2 (FM, FSK, needs 0.1) ────────────────────┼──> Phase 3 (PSA bruteforce, needs PSA decode from 1C/2)
                                                  └──> Phase 4 (Protocol Receiver / Sub Decode extend to use the full registry)

Phase 4 Timing Tuner ──> useful immediately once any protocol lands (debug aid), not blocked on Phase 3
Phase 4 Remote Analyzer investigation ──> independent, no dependency
Phase 5 (asset sourcing) ──> independent, blocks only "ship keys/models with the app" not the code itself
```

---

## GitHub issues created (flintdevices/flint, 2026-12-04)

All 41 issues from this plan were opened on 2026-12-04. Numbers below are
referenced by the "Depends on" columns throughout this document (e.g. "0.2"
= #243).

| Plan ref | Issue | Title |
|---|---|---|
| 0.1 | [#242](https://github.com/flintdevices/flint/issues/242) | FSK register images for CC1101 (RealRfHAL) |
| 0.2 | [#243](https://github.com/flintdevices/flint/issues/243) | Shared crypto primitives (KeeLoq, AES-128, XTEA, AUT64, HITAG2) |
| 0.3 | [#244](https://github.com/flintdevices/flint/issues/244) | Rolling-code protocol registry extension |
| 0.4 | [#245](https://github.com/flintdevices/flint/issues/245) | User-supplied keystore storage |
| 1A | [#246](https://github.com/flintdevices/flint/issues/246) | Chrysler V0 |
| 1A | [#247](https://github.com/flintdevices/flint/issues/247) | Ford V0 |
| 1A | [#248](https://github.com/flintdevices/flint/issues/248) | Honda V1 |
| 1A | [#249](https://github.com/flintdevices/flint/issues/249) | Kia V1 |
| 1A | [#250](https://github.com/flintdevices/flint/issues/250) | Mazda V0 (AM variant) |
| 1A | [#251](https://github.com/flintdevices/flint/issues/251) | Subaru (PPM) |
| 1B | [#252](https://github.com/flintdevices/flint/issues/252) | StarLine (KeeLoq) |
| 1C | [#253](https://github.com/flintdevices/flint/issues/253) | VAG (AUT64/XTEA) |
| 1C | [#254](https://github.com/flintdevices/flint/issues/254) | PSA — AM variant |
| 1D | [#255](https://github.com/flintdevices/flint/issues/255) | Fiat V1 (HITAG2) |
| 1D | [#256](https://github.com/flintdevices/flint/issues/256) | Renault V1 (HITAG2) |
| 1E | [#257](https://github.com/flintdevices/flint/issues/257) | Fiat V0 (static-emu only) |
| 1E | [#258](https://github.com/flintdevices/flint/issues/258) | Fiat V2 (decode-only) |
| 1E | [#259](https://github.com/flintdevices/flint/issues/259) | Ford V3 — AM variant (decode-only) |
| 1E | [#260](https://github.com/flintdevices/flint/issues/260) | Renault V0 (replay) |
| 2 | [#261](https://github.com/flintdevices/flint/issues/261) | Kia V0 / Suzuki V0 / Honda V0 / Mitsubishi V0 (shared decoder) |
| 2 | [#262](https://github.com/flintdevices/flint/issues/262) | Kia V2 |
| 2 | [#263](https://github.com/flintdevices/flint/issues/263) | Kia V3/V4 (KeeLoq) |
| 2 | [#264](https://github.com/flintdevices/flint/issues/264) | Kia V5 |
| 2 | [#265](https://github.com/flintdevices/flint/issues/265) | Kia V6 (AES-128) |
| 2 | [#266](https://github.com/flintdevices/flint/issues/266) | Kia V7 |
| 2 | [#267](https://github.com/flintdevices/flint/issues/267) | Ford V1 |
| 2 | [#268](https://github.com/flintdevices/flint/issues/268) | Ford V2 (simple replay, decode+encode) |
| 2 | [#269](https://github.com/flintdevices/flint/issues/269) | Ford V3 — FM variant (decode-only) |
| 2 | [#270](https://github.com/flintdevices/flint/issues/270) | Honda Static |
| 2 | [#271](https://github.com/flintdevices/flint/issues/271) | Honda V2 |
| 2 | [#272](https://github.com/flintdevices/flint/issues/272) | Mazda V0 — FM variant |
| 2 | [#273](https://github.com/flintdevices/flint/issues/273) | PSA — FM variant |
| 2 | [#274](https://github.com/flintdevices/flint/issues/274) | Scher-Khan (magic code, decode-only) |
| 3 | [#275](https://github.com/flintdevices/flint/issues/275) | PSA key bruteforce engine |
| 3 | [#276](https://github.com/flintdevices/flint/issues/276) | PSA bruteforce UI |
| 4 | [#277](https://github.com/flintdevices/flint/issues/277) | Protocol Receiver radar + frequency hopping |
| 4 | [#278](https://github.com/flintdevices/flint/issues/278) | Extend Saved Decode to the rolling-code registry |
| 4 | [#279](https://github.com/flintdevices/flint/issues/279) | Timing Tuner |
| 4 | [#280](https://github.com/flintdevices/flint/issues/280) | Car models database (frequency/preset by make/model) |
| 4 | [#281](https://github.com/flintdevices/flint/issues/281) | Remote Analyzer capability investigation |
| 5 | [#282](https://github.com/flintdevices/flint/issues/282) | Source and license-check ProtoPirate's models DB and keystore assets |

---

## Phase 0 — Foundations

| Issue title | Target | Depends on | Complexity | Notes |
|---|---|---|---|---|
| Sub-GHz: FSK register images for CC1101 (RealRfHAL) | `flint/hal/real/rf.py`, `flint/hal/mock/rf.py` | — | 🔴 | Add `_FSK_BASE`/`_FSK_RX`/`_FSK_TX` tuples parallel to the existing `_OOK_BASE` (lines 76-108 today). Reuses `_build_frames`, `record()`, `transmit()`, `_emit_durations` unchanged — only `MDMCFG2` (modulation format), `DEVIATN`, `MDMCFG4` differ per preset (FM238, FM476, F4, Honda1 — names taken from ProtoPirate's own preset table). **Gate: must be validated on a real Cap CC1101** before merge (same bar as the OOK path and the ST25R3916 work — see `flint/hal/CLAUDE.md`). |
| Sub-GHz: shared crypto primitives (KeeLoq, AES-128, XTEA, AUT64, HITAG2) | new `tools/rf/crypto/` package | — | 🔴 | Port once, from: `protocols/keeloq_common.h` (KeeLoq), `protocols/psa_crypto.c` (XTEA), `protocols/aut64.c` (454 lines, AUT64), `protocols/kia_v6.c`'s AES-128 usage, Fiat V1/Renault V1's HITAG2. Decide AES-128 source: pure-Python port (~150 lines, no new dependency) vs `pycryptodome` (new dependency — avoid unless pure-Python proves too slow on-device). |
| Sub-GHz: rolling-code protocol registry extension | `tools/rf/protocols.py` | — | 🟡 | Today: `decode(data)->dict \| None`, `encode(protocol,key,bits,te)->str \| None` for static codes only (`_Protocol` dataclass). Add a parallel `_RollingProtocol` dataclass/registry entry that also carries `serial`, `counter`, `encrypted` fields and (when the protocol supports it) an `encode_with_key` entry point gated by the Phase 0 keystore. Do not touch the static registry's existing entries. |
| Sub-GHz: user-supplied keystore storage | `ctx.hal.storage_get/set`, no new HAL method needed | — | 🟢 | Same pattern as existing wordlist import. A protocol's `encode_with_key` reads a user-imported key via storage, never a bundled OEM secret. |

## Phase 1 — AM registry (OOK), no FSK dependency

| Issue title | Origin file(s) | Depends on | Complexity | Encode? |
|---|---|---|---|---|
| Sub-GHz: Chrysler V0 | `protocols/chrysler_v0.c` | — | 🟡 | yes |
| Sub-GHz: Ford V0 | `protocols/ford_v0.c` | — | 🟡 | yes |
| Sub-GHz: Honda V1 | `protocols/honda_v1.c` | — | 🟡 | yes |
| Sub-GHz: Kia V1 | `protocols/kia_v1.c` (493 lines) | — | 🟡 | yes |
| Sub-GHz: Mazda V0 (AM) | `protocols/mazda_v0.c` | — | 🟡 | yes |
| Sub-GHz: Subaru (PPM) | `protocols/subaru.c` | — | 🟡 | yes |
| Sub-GHz: StarLine (KeeLoq) | `protocols/star_line.c` | 0.2 (KeeLoq) | 🔴 | yes |
| Sub-GHz: VAG (AUT64/XTEA) | `protocols/vag.c` | 0.2 (AUT64) | 🔴 | yes |
| Sub-GHz: PSA — AM variant | `protocols/psa.c`, `protocols/psa_crypto.c` | 0.2 (XTEA) | 🔴 | yes |
| Sub-GHz: Fiat V1 (HITAG2) | `protocols/fiat_v1.c` | 0.2 (HITAG2) | 🔴 | yes |
| Sub-GHz: Renault V1 (HITAG2) | `protocols/renault_v1.c` | 0.2 (HITAG2) | 🔴 | yes |
| Sub-GHz: Fiat V0 (decode-only, static emu) | `protocols/fiat_v0.c` | — | 🟡 | static-emu only, per origin |
| Sub-GHz: Fiat V2 (decode-only) | `protocols/fiat_v2.c` | — | 🟡 | no |
| Sub-GHz: Ford V3 — AM variant (decode-only) | `protocols/ford_v3.c` | — | 🟡 | no |
| Sub-GHz: Renault V0 (replay) | `protocols/renault_v0.c` | — | 🟡 | yes (replay-class) |

## Phase 2 — FM registry (FSK) — blocked on 0.1

| Issue title | Origin file(s) | Depends on | Complexity | Encode? |
|---|---|---|---|---|
| Sub-GHz: Kia V0 / Suzuki V0 / Honda V0 / Mitsubishi V0 (shared decoder) | `protocols/kia_v0.c` | 0.1 | 🟡 | yes |
| Sub-GHz: Kia V2 | `protocols/kia_v2.c` | 0.1 | 🟡 | yes |
| Sub-GHz: Kia V3/V4 (KeeLoq) | `protocols/kia_v3_v4.c` | 0.1, 0.2 (KeeLoq) | 🔴 | yes |
| Sub-GHz: Kia V5 | `protocols/kia_v5.c` | 0.1 | 🟡 | yes |
| Sub-GHz: Kia V6 (AES-128) | `protocols/kia_v6.c` (990 lines — largest single protocol file) | 0.1, 0.2 (AES-128) | 🔴 | yes |
| Sub-GHz: Kia V7 | `protocols/kia_v7.c` | 0.1 | 🟡 | yes |
| Sub-GHz: Ford V1 | `protocols/ford_v1.c` | 0.1 | 🟡 | yes |
| Sub-GHz: Ford V2 (decode-only, simple replay) | `protocols/ford_v2.c` | 0.1 | 🟡 | yes (replay-class) |
| Sub-GHz: Ford V3 — FM variant (decode-only) | `protocols/ford_v3.c` | 0.1 | 🟡 | no |
| Sub-GHz: Honda Static (decode-only) | `protocols/honda_static.c` | 0.1 | 🟡 | yes |
| Sub-GHz: Honda V2 | `protocols/honda_v2.c` | 0.1 | 🟡 | yes |
| Sub-GHz: Mazda V0 — FM variant | `protocols/mazda_v0.c` | 0.1 | 🟡 | yes |
| Sub-GHz: PSA — FM variant | `protocols/psa.c` | 0.1, 0.2 (XTEA) | 🔴 | yes |
| Sub-GHz: Scher-Khan (decode-only, magic code) | `protocols/scher_khan.c` | 0.1 | 🟢 | no |

## Phase 3 — PSA key bruteforce — blocked on PSA decode (1C or 2) + 0.2 (XTEA)

| Issue title | Origin file(s) | Complexity | Notes |
|---|---|---|---|
| Sub-GHz: PSA key bruteforce engine | `protocols/bruteforce_core.c` (7-line header, PSA-specific — not a generic engine despite the name), `protocols/psa_crypto_bf.c` (166 lines) | 🔴 | Worker-thread key-space search over captured ciphertext, following the `FlintTool` worker-thread pattern from `port-to-flint`. States: IDLE/RUNNING/FOUND/NOT_FOUND/CANCELLED (ported 1:1 from `BruteForceState` in `protocols/bruteforce_types.h`). |
| Sub-GHz: PSA bruteforce UI | new tool screen | 🟡 | `ProgressBar` + cancel, per `tools/CLAUDE.md` rich-visuals rules. |

## Phase 4 — UX features

| Issue title | Target | Depends on | Complexity | Notes |
|---|---|---|---|---|
| Sub-GHz: Protocol Receiver radar + frequency hopping | extend `tools/rf/subghz.py` "Read" | — | 🟡 | Reuses existing `RadarPulse`/`FreqDial`; add hopping across a frequency list. |
| Sub-GHz: extend Saved "Decode" to rolling-code registry | `tools/rf/subghz.py` | Phase 1/2 registry entries | 🟢 | The RAW-file "Decode" action (absorbed from issue #216) already exists for static codes; point it at the extended registry from 0.3. |
| Sub-GHz: Timing Tuner | new small tool | — | 🟢 | Compares measured Te (short/long/jitter) against `protocols/protocol_timings.h`'s table (name, te_short, te_long, te_delta, min_count_bit). Useful as a debugging aid for Phases 1-2 — consider doing this **early**, not last. |
| Sub-GHz: car models database (frequency/preset by make/model) | `tools/rf/assets/models_db.json` + `SelectField` UI | Phase 5 sourcing decision | 🟢 | Low-risk data (no keys) — port once sourced. |
| Sub-GHz: Remote Analyzer capability investigation | — (investigation only) | — | 🟡 | Read `helpers/RemoteAnalyzer/cc1101.c` + `protopirate_remote_analyzer_worker.c` and determine what it measures that `RealRfHAL.receive()`/`record()` do not. **Do not port it as a second CC1101 driver** — any real gap becomes a `RealRfHAL` method addition instead, per HAL layer-isolation. |

## Phase 5 — Asset sourcing (independent, not blocking code)

| Issue title | Notes |
|---|---|
| Sub-GHz: source and license-check ProtoPirate's models DB and keystore assets | Confirm provenance (README's "Important Security & Project Update" link to protopirate.net returned HTTP 403 on 2026-12-04 — needs manual check by the user). Model DB (`models_db/models.txt`): low-risk, bundle once sourced. Keystore (`keystore/encrypted/*`, OEM key material): do not bundle without a clear license/provenance answer. |

---

## Issue body template (used when creating the GitHub issues)

Each issue created from this plan follows the `port-to-flint` skill's Phase 1
expectations — Feature ID, name, target file, layer, dependencies,
complexity, origin — so that `/port` can pick it up directly:

```
**Origin:** ProtoPirate (~/git/ProtoPirate), not one of flint's existing M/B/R
origins — read source directly from the path above.
**Origin file(s):** <paths>
**Target file:** <flint path>
**Depends on:** <issue # or "none">
**Complexity:** 🟢/🟡/🔴
**Scope:** decode / decode+encode / decode+encode+bruteforce (per the
2026-12-04 scope decision — see docs/superpowers/plans/2026-12-04-protopirate-port.md)
```

---

## Self-review

- **Spec coverage:** every protocol in the README's AM/FM tables has a row in
  Phase 1 or 2. Every "Features" bullet (Protocol Receiver, Sub Decode,
  Timing Tuner) has a Phase 4 row. The code paths found but not in the
  README (generic `bruteforce_core`/`psa_crypto_bf`, `protopirate_models`,
  Remote Analyzer) each have a row too.
- **Not duplicated:** Remote Analyzer is explicitly marked "investigate, do
  not port as a second driver" rather than given its own HAL/tool issues.
- **Open items carried forward, not silently dropped:** issue #216's open
  rolling-code transmit-policy question is referenced and marked resolved by
  this plan's scope decision; the protopirate.net 403 and the keystore
  provenance question are both carried into Phase 5 rather than assumed.
