# Tool Development: Guidelines & Best Practices

All offensive security tools in `flint-py` live in this directory and must adhere to the tool contract.

## Mandatory Contract

- **Decorator:** Every tool class MUST be decorated with `@flint_tool`.
- **Timing:** `init(self, ctx)` MUST return in less than 16ms. Any blocking or long-running operation (e.g., Wi-Fi scanning) MUST be executed in a separate thread.
- **Idempotency:** `deinit(self, ctx)` MUST be idempotent. It should be safe to call multiple times and should handle cases where `init()` was only partially successful.
- **Rendering:** `render(self, draw, img)` is called every frame. Keep drawing operations efficient.

## ShellTool (Wrapping CLI Utilities)

- If the tool wraps a Linux binary (e.g., `nmap`, `ping`), inherit from `ShellTool`.
- Provide a `tool_yaml` pointing to a YAML definition of parameters and binary arguments.
- Use `python tools/scripts/gen_yaml.py <binary>` to generate the initial YAML skeleton.
- Review and refine the `args_order` and types in the generated YAML.

## Category & Structure

- Place new tools in a relevant subdirectory (e.g., `tools/wifi/`, `tools/net/`, `tools/system/`).
- Create a new directory if a new category is justified.
- Follow the naming convention: `tools/<category>/<tool_id>.py`.

## UI Rules (Non-Negotiable)

These rules are enforced at review time. PRs that violate them are rejected.

- **Key hints:** Always use `render_key_hints(draw, img, hints)` from `flint.ui.key_hints`. Never write `"[OK] ..."` strings directly in `render()`.
- **Widgets:** Use `Button`, `TextInput`, `SelectField`, `Modal` from `flint.ui.widgets`. Do not implement these patterns inline.
- **Focus:** Use `FocusRing` from `flint.ui.focus` for any screen with more than one interactive element.
- **Device capabilities:** Check `ctx.capabilities.has_keyboard` before assuming keyboard input. Pass it to `TextInput.render()` and `TextInput.on_key()`.
- **Drawing primitives:** Import `draw_button`, `draw_badge`, `draw_card`, `draw_alert` from `flint.ui.primitives`. Never from `flint.display.theme`.
- **Color tokens:** Import colors and `TEXT_SIZE` from `flint.display.theme` only.
- **Layer graph:** Tools import from `flint.ui.*`, `flint.display.*`, `flint.hal.*`, `flint.core.*`. Never import from `flint.shell.*` except `ShellTool`.

## Verification

- Run `make test` to trigger the registry validation, which automatically checks if your tool adheres to the contract.
- Run `make lint` to ensure type safety and code quality.
