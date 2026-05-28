# /port — Port a feature from a reference project to Flint

You are guiding a developer through porting a feature from ESP32Marauder, Bruce, or Raspyjack
into flint-py, enforcing all architecture constraints and TDD gates.

## CRITICAL CONSTRAINT

**NEVER read or write `docs/roadmap-features.md`.** That file is too large and wastes tokens.
The developer reads it themselves and pastes only what is needed. Enforce this in every step.
If you are about to read that file, stop and ask the developer to paste the relevant section instead.

## Arguments

`$ARGUMENTS` — optional feature id or name hint (e.g. `beacon_spam`, `arp_mitm`).
If empty, gather context from scratch.

## Execution flow

### Step 1 — Gather roadmap context (user provides, you never read the file)

Say exactly:
> "Please paste the roadmap table row(s) for the feature you want to port from
> `docs/roadmap-features.md`. Copy only the relevant section — I won't read the file directly."

Wait for the user to paste. Extract from the pasted content:
- Feature name and target file path (`Flint: where to fit`)
- Layer: `tool` / `hal` / `both` / `shell`
- Dependencies listed
- Complexity: 🟢 / 🟡 / 🔴
- Which origins apply: `[M]` / `[B]` / `[R]`

### Step 2 — Identify origins and get repo paths

For each origin that applies (`[M]` ESP32Marauder, `[B]` Bruce, `[R]` Raspyjack):

Ask: "What is the local path to your cloned [origin name] repository?"

Example: `/home/dev/repos/ESP32Marauder`

Do NOT proceed until you have a path for every applicable origin.
You will read source files directly from these paths in the skill.

### Step 3 — Invoke the porting skill

Once context is gathered, say:
> "Got it. Loading the port-to-flint skill to drive the implementation."

Then invoke the `port-to-flint` skill with the gathered context.
The skill takes over from here and drives all four phases of the port.