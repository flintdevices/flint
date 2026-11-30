import pixie.keys as K


def test_directional_keys():
    assert K.UP == "UP"
    assert K.DOWN == "DOWN"
    assert K.LEFT == "LEFT"
    assert K.RIGHT == "RIGHT"


def test_action_keys():
    assert K.OK == "OK"
    assert K.BACK == "BACK"
    assert K.TAB == "TAB"


def test_function_keys():
    assert K.KEY1 == "KEY1"
    assert K.KEY2 == "KEY2"
    assert K.KEY3 == "KEY3"
    assert K.KEY4 == "KEY4"
    assert K.KEY5 == "KEY5"


def test_all_keys_are_strings():
    keys = [K.UP, K.DOWN, K.LEFT, K.RIGHT, K.OK, K.BACK, K.TAB,
            K.KEY1, K.KEY2, K.KEY3, K.KEY4, K.KEY5]
    for k in keys:
        assert isinstance(k, str)


def test_help_key_token():
    assert K.HELP == "HELP"


def test_f1_alias_removed():
    """ADR-0022: KEY1 is action slot 1 (physical key 4), no longer Help."""
    assert not hasattr(K, "F1")
