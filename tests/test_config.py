import os
import importlib


def test_emulator_target(monkeypatch):
    monkeypatch.setenv("FLINT_TARGET", "emulator")
    import flint.config as cfg
    importlib.reload(cfg)
    assert cfg.FLINT_TARGET == "emulator"
    assert cfg.DISPLAY_WIDTH == 320
    assert cfg.DISPLAY_HEIGHT == 170


def test_flipperone_raises():
    from flint.core.errors import FlintHWUnavailableError
    import flint.config as cfg
    assert cfg.TARGET_FLIPPERONE == "flipperone"


def test_mock_hal_env(monkeypatch):
    monkeypatch.setenv("FLINT_MOCK_HAL", "1")
    import flint.config as cfg
    importlib.reload(cfg)
    assert cfg.USE_MOCK_HAL is True
