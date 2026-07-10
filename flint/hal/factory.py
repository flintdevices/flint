"""HAL factory — single entry point for get_hal()."""
from flint.hal.base import FlintHAL
from flint.hal.composite import CompositeHAL
from flint.hal.assembly import build_mock_subhals, mock_caps
from flint.config import USE_MOCK_HAL, FLINT_TARGET


def get_hal() -> FlintHAL:
    if USE_MOCK_HAL:
        return CompositeHAL(**build_mock_subhals(), caps=mock_caps(FLINT_TARGET))
    from flint.hal.boards import select_board
    profile = select_board(FLINT_TARGET)
    from flint.hal.assembly import build_real_subhals, build_real_caps
    subhals = build_real_subhals(profile)
    caps = build_real_caps(subhals["wifi"], profile)
    return CompositeHAL(**subhals, caps=caps)
