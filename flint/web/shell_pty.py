import asyncio
import os
import pty
import signal
import struct
import fcntl
import termios
import logging

logger = logging.getLogger(__name__)

_DEFAULT_COLS = 80
_DEFAULT_ROWS = 24


class ShellSession:
    """Manages a single PTY subprocess attached to a WebSocket connection."""

    def __init__(self, ws):
        self._ws = ws
        self._pid: int = 0
        self._fd: int = -1
        self._reader: asyncio.StreamReader | None = None
        self._write_transport = None
        self._read_task: asyncio.Task | None = None

    async def start(self, cols: int = _DEFAULT_COLS, rows: int = _DEFAULT_ROWS) -> None:
        loop = asyncio.get_running_loop()
        pid, fd = pty.fork()
        if pid == 0:
            # child
            os.execvpe("/bin/bash", ["/bin/bash", "-i"], {
                **os.environ,
                "TERM": "xterm-256color",
            })
            os._exit(1)

        self._pid = pid
        self._fd = fd
        self._resize(cols, rows)

        # Wrap the PTY fd in an asyncio pipe so we can read it without blocking.
        self._reader = asyncio.StreamReader()
        protocol = asyncio.StreamReaderProtocol(self._reader)
        transport, _ = await loop.connect_read_pipe(lambda: protocol, os.fdopen(fd, "rb", 0))
        self._write_transport = transport

        self._read_task = asyncio.create_task(self._relay_output())

    def resize(self, cols: int, rows: int) -> None:
        if self._fd >= 0:
            self._resize(cols, rows)

    def _resize(self, cols: int, rows: int) -> None:
        try:
            win = struct.pack("HHHH", rows, cols, 0, 0)
            fcntl.ioctl(self._fd, termios.TIOCSWINSZ, win)
        except OSError:
            pass

    async def send_input(self, data: bytes) -> None:
        if self._fd >= 0:
            try:
                await asyncio.get_running_loop().run_in_executor(
                    None, os.write, self._fd, data
                )
            except OSError:
                pass

    async def _relay_output(self) -> None:
        try:
            reader = self._reader
            if reader is None:
                return
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                await self._ws.send(chunk)
        except Exception:
            pass
        finally:
            await self._ws.close()

    async def close(self) -> None:
        if self._read_task:
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                pass
            self._read_task = None

        if self._write_transport:
            try:
                self._write_transport.close()
            except Exception:
                pass
            self._write_transport = None

        if self._pid:
            try:
                os.kill(self._pid, signal.SIGTERM)
                await asyncio.get_running_loop().run_in_executor(None, os.waitpid, self._pid, 0)
            except ChildProcessError:
                pass
            except OSError:
                pass
            self._pid = 0

        if self._fd >= 0:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = -1
