import os
os.environ["FLINT_MOCK_HAL"] = "1"

import asyncio
from flint.input.remote_input import RemoteInput


def test_remote_input_empty():
    inp = RemoteInput()
    key = inp.get_key()
    assert key is None


def test_remote_input_push_pop():
    inp = RemoteInput()
    inp.push("UP")
    key = inp.get_key()
    assert key == "UP"
    assert inp.get_key() is None


def test_remote_input_fifo_order():
    inp = RemoteInput()
    inp.push("UP")
    inp.push("DOWN")
    assert inp.get_key() == "UP"
    assert inp.get_key() == "DOWN"
