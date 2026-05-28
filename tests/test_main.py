import os
os.environ["FLINT_MOCK_HAL"] = "1"
os.environ["FLINT_TARGET"] = "emulator"

from flint.main import build_context


def test_build_context_returns_context():
    from flint.core.context import FlintContext
    ctx = build_context()
    assert isinstance(ctx, FlintContext)
    assert ctx.hal is not None
