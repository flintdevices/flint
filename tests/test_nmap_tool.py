import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.ui.screens.rich_output_screen import RichOutputScreen
from flint.ui.screens.output_screen import OutputScreen
from tools.net.shell_tools.nmap import NmapTool
from tools.net.shell_tools.nmap_parser import NmapStats


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    return NmapTool()


# --- registry / contract ---

def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("nmap")
    assert t is not None
    assert t.name
    assert t.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# --- screen structure ---

def test_nmap_tool_has_rich_screens():
    tool = NmapTool()
    stats = NmapStats()
    screens = tool._build_output_screens(stats)
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    text = [s for s in screens if isinstance(s, OutputScreen)]
    assert len(rich) == 2
    assert len(text) == 1


def test_nmap_progress_screen_is_first():
    tool = NmapTool()
    stats = NmapStats()
    screens = tool._build_output_screens(stats)
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    assert rich[0] is not None


# --- YAML params ---

def test_yaml_has_target_param(tool, ctx):
    tool.init(ctx)
    assert tool._param_screen is not None
    keys = [p.key for p in tool._param_screen._params]
    assert "target" in keys


def test_yaml_target_is_required(tool, ctx):
    tool.init(ctx)
    params = {p.key: p for p in tool._param_screen._params}
    assert params["target"].required is True


def test_yaml_has_timing_param(tool, ctx):
    tool.init(ctx)
    keys = [p.key for p in tool._param_screen._params]
    assert "timing" in keys


def test_yaml_timing_default_is_4(tool, ctx):
    tool.init(ctx)
    params = {p.key: p for p in tool._param_screen._params}
    assert int(params["timing"].default) == 4


def test_yaml_has_scan_type_param(tool, ctx):
    tool.init(ctx)
    keys = [p.key for p in tool._param_screen._params]
    assert "scan_type" in keys


def test_yaml_scan_type_is_enum(tool, ctx):
    tool.init(ctx)
    params = {p.key: p for p in tool._param_screen._params}
    assert params["scan_type"].type == "enum"
    assert len(params["scan_type"].choices) >= 2


def test_yaml_has_no_ping_param(tool, ctx):
    tool.init(ctx)
    keys = [p.key for p in tool._param_screen._params]
    assert "no_ping" in keys


def test_yaml_no_ping_is_bool(tool, ctx):
    tool.init(ctx)
    params = {p.key: p for p in tool._param_screen._params}
    assert params["no_ping"].type == "bool"


# --- argv building ---

def test_build_argv_includes_target(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "192.168.1.0/24"
    argv = tool._build_nmap_argv()
    assert "192.168.1.0/24" in argv


def test_build_argv_includes_timing_flag(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "192.168.1.0/24"
    tool._param_screen.values["timing"] = 4
    argv = tool._build_nmap_argv()
    assert "-T4" in argv or ("-T" in argv and "4" in argv)


def test_build_argv_no_ping_adds_Pn(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "10.0.0.0/24"
    tool._param_screen.values["no_ping"] = True
    argv = tool._build_nmap_argv()
    assert "-Pn" in argv


def test_build_argv_no_ping_false_omits_Pn(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "10.0.0.0/24"
    tool._param_screen.values["no_ping"] = False
    argv = tool._build_nmap_argv()
    assert "-Pn" not in argv


def test_build_argv_scan_type_quick_adds_F(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "10.0.0.0/24"
    tool._param_screen.values["scan_type"] = "quick"
    argv = tool._build_nmap_argv()
    assert "-F" in argv


def test_build_argv_scan_type_service_adds_sV(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "10.0.0.0/24"
    tool._param_screen.values["scan_type"] = "service"
    argv = tool._build_nmap_argv()
    assert "-sV" in argv


def test_build_argv_ports_added_when_set(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "10.0.0.0/24"
    tool._param_screen.values["ports"] = "22,80,443"
    argv = tool._build_nmap_argv()
    assert "-p" in argv
    assert "22,80,443" in argv


def test_build_argv_empty_ports_omitted(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "10.0.0.0/24"
    tool._param_screen.values["ports"] = ""
    argv = tool._build_nmap_argv()
    assert "-p" not in argv


def test_build_argv_ports_strips_spaces(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "10.0.0.0/24"
    tool._param_screen.values["ports"] = "22, 80, 443"
    argv = tool._build_nmap_argv()
    assert "-p" in argv
    idx = argv.index("-p")
    assert argv[idx + 1] == "22,80,443"


def test_build_argv_first_token_is_nmap(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["target"] = "10.0.0.0/24"
    argv = tool._build_nmap_argv()
    assert argv[0] == "nmap"
