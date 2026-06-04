import os
os.environ["FLINT_MOCK_HAL"] = "1"

import json
import pytest
from pathlib import Path
from flint.core.hw_config import HwSlotConfig, HwConfig, HwConfigStore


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
