"""HAL factory — single entry point for get_hal().

MockHAL is kept as a callable for backwards compatibility with tests that
import it directly (tests/test_capabilities.py).
"""
from flint.hal.base import FlintHAL
from flint.hal.composite import CompositeHAL
from flint.hal.assembly import build_mock_subhals, mock_caps
from flint.config import USE_MOCK_HAL, FLINT_TARGET


def MockHAL() -> CompositeHAL:
    """Construct a fully-mocked CompositeHAL.

    Reads FLINT_TARGET from this module's namespace so tests can monkeypatch it.
    """
    import flint.hal.factory as _self
    caps = mock_caps(_self.FLINT_TARGET)
    return CompositeHAL(**build_mock_subhals(), caps=caps)


def get_hal() -> FlintHAL:
    if USE_MOCK_HAL:
        return MockHAL()
    from flint.hal.boards import select_board
    profile = select_board(FLINT_TARGET)
    from flint.hal.assembly import build_real_subhals, build_real_caps
    subhals = build_real_subhals(profile)
    caps = build_real_caps(subhals["wifi"], profile)
    return CompositeHAL(**subhals, caps=caps)
