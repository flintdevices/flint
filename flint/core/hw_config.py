from __future__ import annotations
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path


def _config_path() -> Path:
    return Path.home() / ".flint" / "hw_config.json"


@dataclass
class HwSlotConfig:
    source: str = "none"   # "onboard" | "external" | "none"
    pins: dict = field(default_factory=dict)


@dataclass
class HwConfig:
    ir:   HwSlotConfig = field(default_factory=HwSlotConfig)
    gps:  HwSlotConfig = field(default_factory=HwSlotConfig)
    lora: HwSlotConfig = field(default_factory=HwSlotConfig)
    nfc:  HwSlotConfig = field(default_factory=HwSlotConfig)
    rf:   HwSlotConfig = field(default_factory=HwSlotConfig)


def _slot_from_dict(d: dict) -> HwSlotConfig:
    return HwSlotConfig(
        source=d.get("source", "none"),
        pins=d.get("pins", {}),
    )


class HwConfigStore:
    @staticmethod
    def load() -> HwConfig:
        try:
            data = json.loads(_config_path().read_text())
            return HwConfig(
                ir=_slot_from_dict(data.get("ir", {})),
                gps=_slot_from_dict(data.get("gps", {})),
                lora=_slot_from_dict(data.get("lora", {})),
                nfc=_slot_from_dict(data.get("nfc", {})),
                rf=_slot_from_dict(data.get("rf", {})),
            )
        except Exception:
            return HwConfig()

    @staticmethod
    def save(config: HwConfig) -> None:
        path = _config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(config), indent=2))
