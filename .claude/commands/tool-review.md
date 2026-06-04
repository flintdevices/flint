# /tool-review — Review functional correctness of a flint tool

Audits a tool's logic for bugs, missing flows, dead code, threading hazards,
and gaps between what the tool claims to do and what it actually implements.

## Arguments

`$ARGUMENTS` — optional path to the tool file (e.g. `tools/net/cctv_scanner.py`).
If empty, ask the developer which file to review.

## Execution flow

### Step 1 — Identify the target

If `$ARGUMENTS` is provided, use that path.
If empty, ask:
> "Which tool file should I review? (e.g. `tools/wifi/wifi_deauth.py`)"

Wait for the answer before proceeding.

### Step 2 — Invoke the tool-logic-review skill

Say:
> "Loading tool-logic-review to audit `<file>`."

Then invoke the `tool-logic-review` skill. The skill drives all steps from there:
read → understand purpose → work through checklist → report findings with file:line citations.
