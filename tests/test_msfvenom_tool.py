import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from tools.net.shell_tools.msfvenom import MsfvenomTool


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    return MsfvenomTool()


# --- registry / contract ---

def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("msfvenom")
    assert t is not None
    assert t.name
    assert t.category == "Network"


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


# --- YAML params ---

def test_yaml_has_expected_params(tool, ctx):
    tool.init(ctx)
    keys = [p.key for p in tool._param_screen._params]
    for k in ("payload", "payload_custom", "lhost", "lport", "format", "encoder", "outfile"):
        assert k in keys


def test_payload_is_enum_with_choices(tool, ctx):
    tool.init(ctx)
    params = {p.key: p for p in tool._param_screen._params}
    assert params["payload"].type == "enum"
    assert len(params["payload"].choices) >= 2


def test_outfile_required(tool, ctx):
    tool.init(ctx)
    params = {p.key: p for p in tool._param_screen._params}
    assert params["outfile"].required is True


# --- argv building ---

def test_build_argv_first_token_is_msfvenom(tool, ctx):
    tool.init(ctx)
    argv = tool._build_argv()
    assert argv[0] == "msfvenom"


def test_build_argv_uses_payload_flag(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["payload"] = "linux/x64/meterpreter/reverse_tcp"
    argv = tool._build_argv()
    idx = argv.index("-p")
    assert argv[idx + 1] == "linux/x64/meterpreter/reverse_tcp"


def test_build_argv_custom_overrides_payload(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["payload"] = "linux/x64/meterpreter/reverse_tcp"
    tool._param_screen.values["payload_custom"] = "osx/x64/shell_reverse_tcp"
    argv = tool._build_argv()
    idx = argv.index("-p")
    assert argv[idx + 1] == "osx/x64/shell_reverse_tcp"


def test_build_argv_lhost_added_when_set(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["lhost"] = "10.0.0.5"
    argv = tool._build_argv()
    assert "LHOST=10.0.0.5" in argv


def test_build_argv_lhost_omitted_when_empty(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["lhost"] = ""
    argv = tool._build_argv()
    assert not any(a.startswith("LHOST=") for a in argv)


def test_build_argv_lport_always_present(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["lport"] = 4444
    argv = tool._build_argv()
    assert "LPORT=4444" in argv


def test_build_argv_encoder_added_when_set(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["encoder"] = "x86/shikata_ga_nai"
    argv = tool._build_argv()
    idx = argv.index("-e")
    assert argv[idx + 1] == "x86/shikata_ga_nai"


def test_build_argv_encoder_omitted_when_empty(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["encoder"] = ""
    argv = tool._build_argv()
    assert "-e" not in argv


def test_build_argv_includes_format_and_output(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["format"] = "elf"
    tool._param_screen.values["outfile"] = "/tmp/payload.bin"
    argv = tool._build_argv()
    fidx = argv.index("-f")
    assert argv[fidx + 1] == "elf"
    oidx = argv.index("-o")
    assert argv[oidx + 1] == "/tmp/payload.bin"
