import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.ui.nav_stack import NavStack


def test_flint_context_has_nav_field():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    assert ctx.nav is stack


def test_flint_context_nav_defaults_to_none():
    ctx = FlintContext(hal=get_hal())
    assert ctx.nav is None
