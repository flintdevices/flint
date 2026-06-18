# Claudegotchi OpenCode Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend Claudegotchi's install script to also configure OpenCode hooks via a native plugin and optional hooks.json compatibility file.

**Architecture:** The install.sh.tmpl template gains two new heredoc blocks: one generating an OpenCode JS plugin at `~/.claudegotchi/opencode-plugin.js`, and another generating `~/.config/opencode/hooks.json` for community plugin compatibility. A python block patches `~/.config/opencode/opencode.json` to register the plugin. The plugin reuses existing `send-status.sh` and `permission-hook.py` scripts via Bun's `$` shell API.

**Tech Stack:** JavaScript (ESM module for OpenCode plugin), Bash (install script template), Python (flint web server + tool UI)

## Global Constraints

- Plugin must be valid ESM JavaScript (OpenCode plugin format)
- Must reuse existing `~/.claudegotchi/send-status.sh` and `~/.claudegotchi/permission-hook.py` without modification
- IP/hostname/port placeholders must use same `__IP__`, `__HOSTNAME__`, `__PORT__`, `__APPROVAL_PORT__` convention as existing template
- OpenCode plugin directory: `~/.config/opencode/plugins/` (global) — plugin placed at `~/.claudegotchi/opencode-plugin.js` and symlinked/copied
- Config file: `~/.config/opencode/opencode.json`
- All modifications to install.sh.tmpl must be idempotent (safe to re-run)
- `make test` and `make lint` must pass clean

---

### Task 1: Add OpenCode plugin block to install.sh.tmpl

**Files:**
- Modify: `flint/web/claudegotchi/install.sh.tmpl`

**Interfaces:**
- Consumes: `__IP__`, `__HOSTNAME__`, `__PORT__` (7801), `__APPROVAL_PORT__` (7802) placeholders
- Produces: `~/.claudegotchi/opencode-plugin.js` (generated on user's PC)

- [ ] **Step 1: Read current install.sh.tmpl**

Read the current file to identify insertion points.

- [ ] **Step 2: Add plugin heredoc block before the Claude Code settings.json block**

Add a heredoc block that generates `~/.claudegotchi/opencode-plugin.js`:

```bash
# --- opencode-plugin.js -------------------------------------------------
# OpenCode native plugin. Fires send-status.sh on tool execute and
# session end. Uses Bun's $ shell API (provided by OpenCode runtime).
cat > "$HOOK_DIR/opencode-plugin.js" <<'OPENCODEEOF'
export const ClaudegotchiPlugin = async ({ $ }) => {
  return {
    "tool.execute.before": async (input) => {
      await $`~/.claudegotchi/send-status.sh TOOL:${input.tool} &`
    },
    "session.deleted": async () => {
      await $`~/.claudegotchi/send-status.sh SESSION:END &`
    },
    "permission.asked": async (input) => {
      // Best-effort: forward permission context to device.
      // If OpenCode does not support programmatic response,
      // this is a no-op (no harm done).
      const ctx = JSON.stringify(input)
      await $`echo ${ctx} | python3 ~/.claudegotchi/permission-hook.py &`
    }
  }
}
OPENCODEEOF

sed -i "s|__IP__|$GOTCHI_FALLBACK_IP|g; s|__HOSTNAME__|$GOTCHI_HOSTNAME|g; s|__PORT__|$GOTCHI_PORT|g; s|__APPROVAL_PORT__|$GOTCHI_APPROVAL_PORT|g" "$HOOK_DIR/opencode-plugin.js"
chmod +x "$HOOK_DIR/opencode-plugin.js"
```

- [ ] **Step 3: Add OpenCode config patch block after the plugin block**

Add a python block that configures OpenCode to load the plugin:

```bash
# --- OpenCode config ----------------------------------------------------
OPENCODE_CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
mkdir -p "$OPENCODE_CONFIG_DIR/plugins"

# Symlink plugin into OpenCode's plugin directory
ln -sf "$HOOK_DIR/opencode-plugin.js" "$OPENCODE_CONFIG_DIR/plugins/claudegotchi.js"

# Update opencode.json to include the plugin
python3 - <<'OPENCONFIGEOF'
import json, os, pathlib

config_dir = pathlib.Path(os.environ.get('XDG_CONFIG_HOME', os.path.expanduser('~/.config'))) / 'opencode'
config_path = config_dir / 'opencode.json'
config_dir.mkdir(parents=True, exist_ok=True)

data = json.loads(config_path.read_text()) if config_path.exists() else {}

plugins = data.setdefault('plugins', [])
plugin_path = 'plugins/claudegotchi'
if plugin_path not in plugins:
    plugins.append(plugin_path)

config_path.write_text(json.dumps(data, indent=2))
print("OpenCode plugin registered in " + str(config_path))
OPENCONFIGEOF
```

- [ ] **Step 4: Place both blocks in install.sh.tmpl**

Insert the plugin heredoc block after the `permission-hook.py` block (after line ~162) and the OpenCode config block after the `rm -f` cache line (after line ~165), before the Claude Code settings.json block.

- [ ] **Step 5: Verify template substitutions work**

Run the existing tests to ensure no regressions.

---

### Task 2: Add hooks.json generation for community plugin compatibility

**Files:**
- Modify: `flint/web/claudegotchi/install.sh.tmpl`

**Interfaces:**
- Consumes: same placeholders
- Produces: `~/.config/opencode/hooks.json` (optional, for `opencode-claude-hooks` plugin users)

- [ ] **Step 1: Add hooks.json block after opencode config**

Insert a block that generates `~/.config/opencode/hooks.json`:

```bash
# --- OpenCode hooks.json (compatibility) ---------------------------------
# For users who also install the opencode-claude-hooks community plugin,
# this file lets OpenCode read hooks in Claude Code format.
cat > "$OPENCODE_CONFIG_DIR/hooks.json" <<'HOOKSEOF'
{
  "hooks": {
    "PreToolUse": [
      { "hooks": [{ "type": "command", "command": "~/.claudegotchi/send-status.sh TOOL:$CLAUDE_TOOL_NAME" }] }
    ],
    "Stop": [
      { "hooks": [{ "type": "command", "command": "~/.claudegotchi/send-status.sh SESSION:END" }] }
    ],
    "PermissionRequest": [
      { "hooks": [{ "type": "command", "command": "python3 ~/.claudegotchi/permission-hook.py" }] }
    ]
  }
}
HOOKSEOF
```

- [ ] **Step 2: Verify the full install.sh.tmpl is valid**

---

### Task 3: Update install.html.tmpl

**Files:**
- Modify: `flint/web/claudegotchi/install.html.tmpl`

**Interfaces:**
- Consumes: `{ip}`, `{hostname}` format placeholders

- [ ] **Step 1: Update HTML title and description**

Change "Claude Code hooks" to "Claude Code + OpenCode hooks" and add a sentence about OpenCode support.

---

### Task 4: Update ClaudegotchiTool UI for multi-client display

**Files:**
- Modify: `tools/companion/claudegotchi.py`
- Modify (possibly): `flint/gotchi/runtime.py`

**Interfaces:**
- Consumes: `GotchiRuntime.connected` property
- Produces: Updated status display showing both Claude Code and OpenCode

- [ ] **Step 1: Update Status screen to show both clients**

In `_render_status`, change the SERVICE row to show "Claude Code + OpenCode" when connected, or add a new CLIENT row showing tool names.

- [ ] **Step 2: Verify rendering still works**

---

### Task 5: Verify with make test and make lint

- [ ] **Step 1: Run make lint**

Run: `make lint`
Expected: clean exit

- [ ] **Step 2: Run make test**

Run: `make test`
Expected: all tests pass
