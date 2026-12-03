import os
os.environ["FLINT_MOCK_HAL"] = "1"

import json
from flint.core.hw_config import HwSlotConfig, HwConfig, HwConfigStore, default_for_profile


def test_hw_slot_config_defaults():
    slot = HwSlotConfig()
    assert slot.source == "none"
    assert slot.pins == {}


def test_hw_config_defaults():
    cfg = HwConfig()
    assert cfg.ir.source == "none"
    assert cfg.gps.source == "none"
    assert cfg.lora.source == "none"
    assert cfg.nfc.source == "none"
    assert cfg.rf.source == "none"


def test_hw_config_store_load_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    cfg = HwConfigStore.load()
    assert isinstance(cfg, HwConfig)
    assert cfg.ir.source == "none"


def test_hw_config_store_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    cfg = HwConfig(
        ir=HwSlotConfig(source="onboard", pins={}),
        gps=HwSlotConfig(source="external", pins={"uart_port": "/dev/ttyS0", "uart_baud": 9600}),
        lora=HwSlotConfig(source="none", pins={}),
        nfc=HwSlotConfig(source="none", pins={}),
        rf=HwSlotConfig(source="none", pins={}),
    )
    HwConfigStore.save(cfg)
    loaded = HwConfigStore.load()
    assert loaded.ir.source == "onboard"
    assert loaded.gps.source == "external"
    assert loaded.gps.pins["uart_port"] == "/dev/ttyS0"
    assert loaded.gps.pins["uart_baud"] == 9600


def test_hw_config_store_load_partial_json(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    (tmp_path / "hw_config.json").write_text(json.dumps({"ir": {"source": "onboard", "pins": {}}}))
    cfg = HwConfigStore.load()
    assert cfg.ir.source == "onboard"
    assert cfg.gps.source == "none"   # missing → default


def test_hw_config_store_load_corrupt_json(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    (tmp_path / "hw_config.json").write_text("not json{{")
    cfg = HwConfigStore.load()  # must not raise
    assert cfg.ir.source == "none"


def test_default_for_profile_none_profile():
    assert default_for_profile(None) == HwConfig()


def test_default_for_profile_onboard_when_board_has_pinmap():
    """ADR-0030: a slot defaults to "onboard" whenever the board profile
    defines a pinmap for it — this is what makes a fresh CardputerZero
    install land on IR=Onboard, RF/NFC=Cap CC1101, GPS/LoRa=Cap LoRa-1262
    instead of silently falling back to mocks."""
    from flint.hal.boards.cardputer import CARDPUTER_PROFILE
    cfg = default_for_profile(CARDPUTER_PROFILE)
    assert cfg.ir.source == "onboard"
    assert cfg.gps.source == "onboard"
    assert cfg.rf.source == "onboard"
    assert cfg.nfc.source == "onboard"
    assert cfg.lora.source == "onboard"


def test_default_for_profile_none_when_board_has_no_pinmap():
    from flint.hal.boards.profile import BoardProfile
    from flint.hal.capabilities import DeviceCapabilities
    profile = BoardProfile(
        capabilities=DeviceCapabilities(has_keyboard=False, display_width=1, display_height=1),
        ir_pins=None, gps_pins=None, rf_pins=None, nfc_pins=None, lora_pins=None,
    )
    cfg = default_for_profile(profile)
    assert cfg.ir.source == "none"
    assert cfg.rf.source == "none"
    assert cfg.nfc.source == "none"
    assert cfg.lora.source == "none"
    assert cfg.gps.source == "none"


def test_load_or_default_uses_board_defaults_on_first_run(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    from flint.hal.boards.cardputer import CARDPUTER_PROFILE
    cfg = HwConfigStore.load_or_default(CARDPUTER_PROFILE)
    assert cfg.ir.source == "onboard"
    assert cfg.rf.source == "onboard"


def test_load_or_default_prefers_saved_file_over_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    from flint.hal.boards.cardputer import CARDPUTER_PROFILE
    HwConfigStore.save(HwConfig(rf=HwSlotConfig(source="none")))
    cfg = HwConfigStore.load_or_default(CARDPUTER_PROFILE)
    assert cfg.rf.source == "none"  # explicit user choice beats the board default
