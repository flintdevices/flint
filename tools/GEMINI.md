# Tool Development: Guidelines & Best Practices

All security research tools in `flint` live in this directory and must adhere to the tool contract.
These tools are intended for authorized security testing, penetration testing on networks you own or have explicit written permission to test, and educational research.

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

## Verification

- Run `make test` to trigger the registry validation, which automatically checks if your tool adheres to the contract.
- Run `make lint` to ensure type safety and code quality.
