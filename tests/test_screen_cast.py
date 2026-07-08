import io
from unittest.mock import AsyncMock

from PIL import Image

from flint.web.screen_cast import ScreenCast


def _jpeg_size(data: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(data)).size


def test_max_scale_with_no_clients_is_one():
    cast = ScreenCast()
    assert cast.max_scale() == 1


def test_max_scale_ignores_empty_buckets():
    cast = ScreenCast()
    ws = AsyncMock()
    cast.register(ws, scale=3)
    cast.unregister(ws)  # bucket 3 now empty
    assert cast.max_scale() == 1


def test_max_scale_returns_highest_registered_scale():
    cast = ScreenCast()
    cast.register(AsyncMock(), scale=2)
    cast.register(AsyncMock(), scale=4)
    assert cast.max_scale() == 4


async def test_broadcast_sends_render_as_is_when_client_scale_matches():
    cast = ScreenCast()
    ws = AsyncMock()
    cast.register(ws, scale=3)
    img = Image.new("RGB", (960, 510), "red")  # 320x170 rendered at scale=3

    await cast.broadcast(img, render_scale=3)

    ws.send.assert_awaited_once()
    (data,), _ = ws.send.call_args
    assert _jpeg_size(data) == (960, 510)


async def test_broadcast_downscales_for_client_wanting_smaller_scale():
    cast = ScreenCast()
    ws = AsyncMock()
    cast.register(ws, scale=1)
    img = Image.new("RGB", (960, 510), "blue")  # 320x170 rendered at scale=3

    await cast.broadcast(img, render_scale=3)

    (data,), _ = ws.send.call_args
    assert _jpeg_size(data) == (320, 170)


async def test_broadcast_upscales_for_client_wanting_larger_scale():
    cast = ScreenCast()
    ws = AsyncMock()
    cast.register(ws, scale=4)
    img = Image.new("RGB", (320, 170), "green")  # native, render_scale=1

    await cast.broadcast(img, render_scale=1)

    (data,), _ = ws.send.call_args
    assert _jpeg_size(data) == (1280, 680)
