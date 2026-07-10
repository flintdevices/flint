from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from flint.cli.client import FlintCliClient, FlintCliError
from flint.cli.format import format_event

_TOKEN_PATH = Path.home() / ".config" / "flint" / "token"


def _read_token() -> str | None:
    try:
        return _TOKEN_PATH.read_text().strip()
    except OSError:
        return None


def _write_token(token: str) -> None:
    _TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    _TOKEN_PATH.write_text(token)
    os.chmod(_TOKEN_PATH, 0o600)


def _host_port(args: argparse.Namespace) -> tuple[str, int]:
    host = args.host or os.environ.get("FLINT_CLI_HOST", "127.0.0.1")
    port = args.port or int(os.environ.get("FLINT_CLI_PORT", "8080"))
    return host, port


async def _cmd_login(args: argparse.Namespace) -> int:
    host, port = _host_port(args)
    client = FlintCliClient(host, port)
    try:
        token = await client.login(args.username, args.password)
    except FlintCliError as e:
        print(str(e), file=sys.stderr)
        return 1
    _write_token(token)
    print("login successful")
    return 0


def _build_tools_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="flint-cli tools", add_help=False)
    parser.add_argument("--shell", action="store_true",
                         help="also list shell-binary-wrapped tools (nmap, ping, ...)")
    return parser


async def _cmd_tools(args: argparse.Namespace, command_args: list[str]) -> int:
    tools_args = _build_tools_parser().parse_args(command_args)
    host, port = _host_port(args)
    client = FlintCliClient(host, port, token=_read_token())
    try:
        schemas = await client.fetch_schema(include_shell=tools_args.shell)
    except FlintCliError as e:
        print(str(e), file=sys.stderr)
        return 1
    for s in schemas:
        print(s["id"])
    return 0


def _build_tool_parser(tool_id: str, params: list[dict]) -> argparse.ArgumentParser:
    """Build a flag parser for one tool, from its /api/cli/tools schema entry."""
    parser = argparse.ArgumentParser(prog=f"flint-cli {tool_id}", add_help=False)
    for p in params:
        flag = f"--{p['key']}"
        if p["type"] == "bool":
            # default=None (not p["default"]) so an omitted flag is dropped by
            # _cmd_run_tool's `if v is not None` filter, letting the server-side
            # schema default apply instead of always forcing False.
            parser.add_argument(flag, action=argparse.BooleanOptionalAction, default=None)
        elif p["type"] == "int":
            parser.add_argument(flag, type=int, default=p.get("default"))
        elif p.get("choices"):
            parser.add_argument(flag, choices=p["choices"], default=p.get("default"))
        else:
            parser.add_argument(flag, default=p.get("default"))
    return parser


async def _cmd_run_tool(tool_id: str, command_args: list[str], args: argparse.Namespace) -> int:
    host, port = _host_port(args)
    client = FlintCliClient(host, port, token=_read_token())
    try:
        schemas = await client.fetch_schema(include_shell=True)
    except FlintCliError as e:
        print(str(e), file=sys.stderr)
        return 1

    schema = next((s for s in schemas if s["id"] == tool_id), None)
    if schema is None:
        print(f"tool '{tool_id}' has no CLI support yet", file=sys.stderr)
        print("available: " + ", ".join(s["id"] for s in schemas), file=sys.stderr)
        return 1

    tool_parser = _build_tool_parser(tool_id, schema["params"])
    tool_ns = tool_parser.parse_args(command_args)
    tool_args = {k: v for k, v in vars(tool_ns).items() if v is not None}

    try:
        async for event in client.run(tool_id, tool_args):
            line = format_event(event, as_json=args.json)
            if line is not None:
                print(line)
            if event.get("type") == "error":
                return 1
            if event.get("type") == "exit":
                return int(event.get("code", 0))
    except FlintCliError as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


def _build_parser() -> argparse.ArgumentParser:
    """Top-level parser: global flags (must precede the command) + an unrestricted
    command name + its raw remainder, since tool commands are discovered dynamically
    from the server's schema rather than known ahead of time."""
    parser = argparse.ArgumentParser(prog="flint-cli", add_help=False)
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("command", nargs="?")
    parser.add_argument("command_args", nargs=argparse.REMAINDER, default=[])
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "login":
        username, password, *_rest = args.command_args + [None, None]
        args.username, args.password = username, password
        return asyncio.run(_cmd_login(args))
    if args.command == "tools":
        return asyncio.run(_cmd_tools(args, args.command_args))
    if args.command:
        return asyncio.run(_cmd_run_tool(args.command, args.command_args, args))

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
