import pixie


def test_key_constants_exported():
    assert pixie.UP == "UP"
    assert pixie.DOWN == "DOWN"
    assert pixie.LEFT == "LEFT"
    assert pixie.RIGHT == "RIGHT"
    assert pixie.OK == "OK"
    assert pixie.BACK == "BACK"
    assert pixie.TAB == "TAB"
    assert pixie.KEY1 == "KEY1"
    assert pixie.KEY5 == "KEY5"


def test_protocols_exported():
    assert hasattr(pixie, "RenderTarget")
    assert hasattr(pixie, "Capabilities")
    assert hasattr(pixie, "ThemeProvider")
    assert hasattr(pixie, "StatusProvider")
    assert hasattr(pixie, "ProcessRunner")


def test_mocks_exported():
    assert hasattr(pixie, "MockRenderTarget")
    assert hasattr(pixie, "MockCapabilities")
    assert hasattr(pixie, "MockThemeProvider")
    assert hasattr(pixie, "MockStatusProvider")
    assert hasattr(pixie, "MockProcessRunner")


def test_mocks_instantiable_from_top_level():
    caps = pixie.MockCapabilities()
    assert caps.display_width == 320
    runner = pixie.MockProcessRunner()
    assert callable(runner.run)
