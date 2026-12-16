# Network tools i18n migration — design

Issue: flintdevices/issues-internal#197
Status: approved

## Intent

Make the six network tools with dedicated UI in this scope usable in Brazilian
Portuguese, continuing the staged i18n rollout without changing tool behavior.

## Scope and constraints

- Migrate `tools/net/payload_gen.py`, `packet_sniffer.py`, `cctv_scanner.py`,
  `anomaly_detector.py`, `dns_spoof.py`, and `shell_tools/arp_scan.py`.
- Mark class metadata (`name`, `category`, and `help_text`) with `N_()` and
  translate displayed UI strings at their consumption sites with `tr()`.
- Preserve tool IDs, raw command/CLI output, network data, protocol names, and
  domain terms as specified by ADR-0042 and `docs/i18n.md`.
- Add these six files to `flint/lint/i18n_migrated.txt`; sync and translate the
  catalog entries in pt_BR; ensure action-bar labels fit 48 px.
- Do not migrate generic ShellTool wrappers, shell-tool YAML, parsers, or
  internal helpers. Do not alter tool behavior or the translation mechanism.

## Approaches

1. Migrate only the five first-level tool modules. This misses the issue's
   six-tool scope and leaves the dedicated ARP Scan UI untranslated.
2. Migrate those five modules plus `tools/net/shell_tools/arp_scan.py`.
   **Selected:** it matches the six-tool count and includes the only bespoke
   ShellTool UI without expanding into generic wrappers.
3. Migrate every network ShellTool and YAML file. This broadens the issue into
   the separate shell-tool YAML extraction effort.

## Verification

Run the i18n sync/check workflow, action-bar width tests, `make lint`, and
`make test`. Commit only the issue's design, six tool modules, migrated-file
list, and generated/translated catalogs; leave unrelated workspace files alone.
