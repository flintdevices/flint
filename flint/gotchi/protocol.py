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
    on_tool: Callable[[str, str], None],       # (conn_id, tool_name)
    on_session_end: Callable[[str], None],     # (conn_id)
    ready_event: asyncio.Event | None = None,
) -> None:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peername = writer.get_extra_info("peername")
        conn_id = f"{peername[0]}:{peername[1]}" if peername else "unknown"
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
                    on_tool(conn_id, payload)
                elif event_type == "session_end":
                    on_session_end(conn_id)
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(handle, "0.0.0.0", port, reuse_address=True)
    if ready_event is not None:
        ready_event.set()
    async with server:
        await server.serve_forever()


GOTCHI_APPROVAL_PORT = 7802


def parse_approval_message(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if ":" not in line:
        return None
    tag, _, payload = line.partition(":")
    if tag == "STATUS":
        return ("status", payload)
    if tag == "MESSAGE":
        return ("message", payload)
    return None


async def run_approval_server(
    port: int,
    on_request: Callable[[str], None],
    on_done: Callable[[], None],
    approval_event: asyncio.Event,
    approval_result: list[str],
    ready_event: asyncio.Event | None = None,
) -> None:
    lock = asyncio.Lock()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            context = ""
            while True:
                line = await reader.readline()
                if not line:
                    break
                parsed = parse_approval_message(line.decode(errors="replace"))
                if parsed and parsed[0] == "message":
                    context = parsed[1]
                    break

            async with lock:
                approval_event.clear()
                approval_result.clear()
                on_request(context)

                async def _detect_disconnect() -> None:
                    try:
                        while True:
                            chunk = await reader.read(1024)
                            if not chunk:
                                return
                    except ConnectionError:
                        pass

                wait_task = asyncio.create_task(approval_event.wait())
                disconnect_task = asyncio.create_task(_detect_disconnect())

                done, pending = await asyncio.wait(
                    [wait_task, disconnect_task],
                    timeout=60.0,
                    return_when=asyncio.FIRST_COMPLETED,
                )

                for task in pending:
                    task.cancel()
                for task in pending:
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass

                user_responded = wait_task in done

                result = approval_result[0] if approval_result and user_responded else ""
                if result:
                    try:
                        writer.write(f"BUTTON:{result}\n".encode())
                        await writer.drain()
                    except ConnectionError:
                        pass
                on_done()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(handle, "0.0.0.0", port, reuse_address=True)
    if ready_event is not None:
        ready_event.set()
    async with server:
        await server.serve_forever()
