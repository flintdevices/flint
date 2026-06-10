import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time

from flint.hal.factory import get_hal
from flint.hal.real.sys_ import RealSysHAL
from flint.hal.mock.sys_ import MockSysHAL


# ---------------------------------------------------------------------------
# RealSysHAL.spawn() tests
# ---------------------------------------------------------------------------

class TestRealSysHALSpawn:
    def setup_method(self):
        self.hal = RealSysHAL()

    def test_empty_argv_returns_minus_one(self):
        assert self.hal.spawn([], lambda _: None, lambda: False) == -1

    def test_echo_produces_line(self):
        lines: list[str] = []
        rc = self.hal.spawn(["echo", "hello"], lines.append, lambda: False)
        assert rc == 0
        assert any("hello" in line for line in lines)

    def test_exit_code_propagates(self):
        rc = self.hal.spawn(["sh", "-c", "exit 42"], lambda _: None, lambda: False)
        assert rc == 42

    def test_stop_flag_kills_process(self):
        collected: list[str] = []
        stop = threading.Event()

        def on_line(line: str) -> None:
            collected.append(line)
            stop.set()

        rc = self.hal.spawn(
            ["sh", "-c", "echo first; sleep 60"],
            on_line,
            stop.is_set,
        )
        assert rc != 0  # killed
        assert any("first" in line for line in collected)

    def test_multiline_output(self):
        lines: list[str] = []
        self.hal.spawn(["sh", "-c", "echo a; echo b; echo c"], lines.append, lambda: False)
        text = "".join(lines)
        assert "a" in text and "b" in text and "c" in text

    def test_nonexistent_binary_returns_minus_one(self):
        rc = self.hal.spawn(["__nonexistent__"], lambda _: None, lambda: False)
        assert rc == -1


# ---------------------------------------------------------------------------
# MockSysHAL.spawn() tests
# ---------------------------------------------------------------------------

class TestMockSysHALSpawn:
    def setup_method(self):
        self.hal = MockSysHAL()

    def test_empty_argv_returns_minus_one(self):
        assert self.hal.spawn([], lambda _: None, lambda: False) == -1

    def test_fixture_binary_returns_scripted_lines(self):
        lines: list[str] = []
        rc = self.hal.spawn(["nmap", "192.168.1.0/24"], lines.append, lambda: False)
        assert rc == 0
        assert any("Nmap" in line for line in lines)

    def test_fixture_airodump_returns_scripted_lines(self):
        lines: list[str] = []
        self.hal.spawn(["airodump-ng", "wlan0mon"], lines.append, lambda: False)
        assert any("BSSID" in line for line in lines)

    def test_stop_flag_stops_fixture_delivery(self):
        collected: list[str] = []
        stop = threading.Event()

        def on_line(line: str) -> None:
            collected.append(line)
            stop.set()

        rc = self.hal.spawn(["nmap", "target"], on_line, stop.is_set)
        assert rc == -1  # stopped
        assert len(collected) == 1  # only first line delivered

    def test_unknown_binary_runs_real_echo(self):
        lines: list[str] = []
        rc = self.hal.spawn(["echo", "mock_test"], lines.append, lambda: False)
        assert rc == 0
        assert any("mock_test" in line for line in lines)

    def test_ping_fixture(self):
        lines: list[str] = []
        self.hal.spawn(["ping", "8.8.8.8"], lines.append, lambda: False)
        assert any("PING" in line for line in lines)


# ---------------------------------------------------------------------------
# Integration: CompositeHAL delegates correctly
# ---------------------------------------------------------------------------

def test_composite_hal_delegates_sys_spawn():
    hal = get_hal()
    lines: list[str] = []
    hal.sys_spawn(["nmap", "target"], lines.append, lambda: False)
    assert any("Nmap" in line for line in lines)


# ---------------------------------------------------------------------------
# Integration: ShellTool uses sys_spawn via ctx
# ---------------------------------------------------------------------------

def test_shell_tool_run_uses_hal_spawn():
    from pathlib import Path
    from flint.shell.shell_tool import ShellTool
    from flint.core.tool import flint_tool
    from flint.core.context import FlintContext

    ECHO_YAML = Path(__file__).parent / "fixtures" / "echo_tool.yaml"

    @flint_tool
    class EchoSpawnTool(ShellTool):
        id = "echo_spawn_test"
        tool_yaml = str(ECHO_YAML)

    ctx = FlintContext(hal=get_hal())
    tool = EchoSpawnTool()
    tool.init(ctx)
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    time.sleep(0.3)
    assert len(tool._output_screens[0].lines) > 0
    tool.deinit(ctx)
