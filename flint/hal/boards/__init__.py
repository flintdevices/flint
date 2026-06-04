"""Board profile registry — single point of target → BoardProfile resolution."""
from flint.hal.boards.profile import BoardProfile

_REGISTRY: dict[str, BoardProfile] | None = None


def _get_registry() -> dict[str, "BoardProfile"]:
    global _REGISTRY
    if _REGISTRY is None:
        from flint.hal.boards.cardputer import CARDPUTER_PROFILE
        from flint.hal.boards.rpi3b import RPI3B_PROFILE
        from flint.config import TARGET_CARDPUTER, TARGET_EMULATOR, TARGET_FLIPPERONE, TARGET_RPI3B, DISPLAY_WIDTH, DISPLAY_HEIGHT
        from flint.hal.capabilities import DeviceCapabilities

        # Emulator and FlipperOne use Cardputer pinmap (emulator never hits real HW)
        emulator_profile = BoardProfile(
            capabilities=DeviceCapabilities(
                has_keyboard=True,
                display_width=DISPLAY_WIDTH,
                display_height=DISPLAY_HEIGHT,
            ),
            ir_pins=None,
            gps_pins=CARDPUTER_PROFILE.gps_pins,
            rf_pins=CARDPUTER_PROFILE.rf_pins,
            nfc_pins=CARDPUTER_PROFILE.nfc_pins,
            lora_pins=CARDPUTER_PROFILE.lora_pins,
        )
        flipper_profile = BoardProfile(
            capabilities=DeviceCapabilities(
                has_keyboard=False,
                display_width=DISPLAY_WIDTH,
                display_height=DISPLAY_HEIGHT,
            ),
            ir_pins=None,
            gps_pins=None,
            rf_pins=None,
            nfc_pins=None,
            lora_pins=None,
        )

        _REGISTRY = {
            TARGET_CARDPUTER:  CARDPUTER_PROFILE,
            TARGET_EMULATOR:   emulator_profile,
            TARGET_FLIPPERONE: flipper_profile,
            TARGET_RPI3B:      RPI3B_PROFILE,
        }
    return _REGISTRY


def select_board(target: str) -> BoardProfile:
    """Return the BoardProfile for *target*.

    Raises ValueError for unrecognised targets.
    """
    registry = _get_registry()
    if target not in registry:
        raise ValueError(
            f"Unknown board target: {target!r}. "
            f"Known targets: {sorted(registry)}"
        )
    return registry[target]
