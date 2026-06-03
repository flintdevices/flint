# /shell-tool — Implement or review a shell tool in flint

Wraps a Linux CLI binary as a flint `ShellTool`. Detects whether the tool already exists and either creates it from scratch or reviews and improves the existing files.

## Arguments

`$ARGUMENTS` — binary name (e.g. `nmap`, `dig`, `arp-scan`). Required.

## Execution flow

### Step 1 — Load the skill

Use the `shell-tool-implementation` skill before doing anything.

### Step 2 — Detect mode

Check whether the tool already exists:

```
tools/<category>/shell_tools/<binary>.yaml
tools/<category>/shell_tools/<binary>.py
```

If neither file exists → **CREATE mode**.
If any file exists → **REVIEW mode**.

---

## CREATE mode

Follow the skill workflow exactly:

1. Run `python tools/scripts/gen_yaml.py <binary>` and pick the appropriate category.
2. Read the generated YAML and apply all refinement rules from the skill (prune, fix types, set defaults, fix args_order).
3. Read the generated Python stub and enhance if the tool needs custom argv logic or richer output.
4. Run `make test && make lint`. Fix any failures.
5. Report what was created and what manual review is still suggested.

---

## REVIEW mode

Audit the existing files against the skill's quality checklist:

**YAML audit:**
- [ ] Param count ≤ 12 (flag over-generated files)
- [ ] No `type: host`, `type: url`, `type: duration` remaining from generator
- [ ] All value params have sensible non-empty `default`
- [ ] Required params have `required: true`
- [ ] `args_order` matches actual param keys (no orphan entries, no missing entries)
- [ ] No flags with spaces in args_order (e.g. `"-d  --debug"` → fix to `"-d"`)
- [ ] `min`/`max` set on `int` params where appropriate

**Python audit:**
- [ ] Class inherits `ShellTool`, decorated with `@flint_tool`
- [ ] `tool_yaml` path is correct
- [ ] If complex argv is needed, `_start_run` / `_build_argv` override exists
- [ ] No direct `subprocess` calls outside the established pattern
- [ ] `display_parser` present if output benefits from filtering

After the audit: apply all fixes directly. Then run `make test && make lint`.

---

## Output

Always end with:
- Summary of what was created or fixed
- Any params still marked as needing manual review (e.g. `args_order` for tools with complex flag semantics)
- `make test` result
