from __future__ import annotations

import asyncio
from typing import Callable


def parse_message(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if ":" not in line:
        return None
    tag, _, payload = line.partition(":")
    if tag == "TOOL":
        return ("tool", payload)
    if tag == "SESSION" and payload == "END":
        return ("session_end", "")
    return None


async def run_server(
    port: int,
    on_tool: Callable[[str], None],
    on_session_end: Callable[[], None],
    ready_event: asyncio.Event | None = None,
) -> None:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                parsed = parse_message(line.decode(errors="replace"))
                if parsed is None:
                    continue
                event_type, payload = parsed
                if event_type == "tool":
                    on_tool(payload)
                elif event_type == "session_end":
                    on_session_end()
        finally:
            writer.close()

    server = await asyncio.start_server(handle, "0.0.0.0", port)
    if ready_event is not None:
        ready_event.set()
    async with server:
        await server.serve_forever()
