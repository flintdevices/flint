from __future__ import annotations
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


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


def default_for_profile(profile: Any = None) -> HwConfig:
    """Board-agnostic first-run defaults: a slot defaults to "onboard" when the
    board profile defines a pinmap for it, "none" otherwise.

    This makes "onboard" mean "the board's known/named hardware for this slot"
    (e.g. CardputerZero's Cap CC1101, Cap LoRa-1262) rather than literally
    soldered-on silicon — so a fresh install lands on the board's intended
    hardware instead of silently falling back to mocks (ADR-0030).
    """
    def _slot(pins_present: bool) -> HwSlotConfig:
        return HwSlotConfig(source="onboard" if pins_present else "none")

    if profile is None:
        return HwConfig()
    return HwConfig(
        ir=_slot(getattr(profile, "ir_pins", None) is not None),
        gps=_slot(getattr(profile, "gps_pins", None) is not None),
        lora=_slot(getattr(profile, "lora_pins", None) is not None),
        nfc=_slot(getattr(profile, "nfc_pins", None) is not None),
        rf=_slot(getattr(profile, "rf_pins", None) is not None),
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
    def load_or_default(profile: Any = None) -> HwConfig:
        """Like load(), but on first run (no config file yet) computes
        per-slot defaults from the board profile instead of returning the
        all-"none" HwConfig(). Used by both the settings UI and HAL assembly
        so they always agree on what "not yet configured" means."""
        if not _config_path().exists():
            return default_for_profile(profile)
        return HwConfigStore.load()

    @staticmethod
    def save(config: HwConfig) -> None:
        path = _config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(config), indent=2))
