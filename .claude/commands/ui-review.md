# /ui-review — Audit a tool screen for FLINT design system compliance

Review a tool's render code for design system violations, hardcoded values,
and missed widget reuse opportunities — then apply the fixes.

## Arguments

`$ARGUMENTS` — optional path to the tool file (e.g. `tools/wifi/evil_portal.py`).
If empty, ask the developer which file to audit.

## Execution flow

### Step 1 — Identify the target

If `$ARGUMENTS` is provided, confirm the file path and proceed.
If empty, ask:
> "Which tool file should I audit? (e.g. `tools/wifi/evil_portal.py`)"

Wait for the answer before proceeding.

### Step 2 — Invoke the ui-review skill

Say:
> "Loading ui-review to audit `<file>`."

Then invoke the `ui-review` skill. The skill drives all steps from there:
read context → checklist → summarize findings → apply fixes → verify.
