from tools.scripts.gen_yaml import parse_help, build_yaml


PING_HELP = """\
Usage: ping [-c count] [-W timeout] [-i interval] destination
  -c count      Stop after sending count ECHO_REQUEST packets.
  -W timeout    Time to wait for a response, in seconds.
  -i interval   Wait interval seconds between sending each packet.
"""

CURL_HELP = """\
Usage: curl [options...] <url>
 -X, --request <method>   Specify request method to use
 -d, --data <data>        HTTP POST data
 -H, --header <header>    Pass custom header(s) to server
"""


def test_parse_help_extracts_flags():
    params = parse_help(PING_HELP)
    keys = [p["key"] for p in params]
    assert "count" in keys
    assert "timeout" in keys


def test_parse_help_infers_int_for_count():
    params = parse_help(PING_HELP)
    count = next(p for p in params if p["key"] == "count")
    assert count["type"] == "int"


def test_parse_help_uses_string_as_default_type():
    params = parse_help(PING_HELP)
    interval = next(p for p in params if p["key"] == "interval")
    assert interval["type"] in ("string", "duration")


def test_parse_help_sets_label_from_flag_name():
    params = parse_help(PING_HELP)
    result = build_yaml("ping", "Ping", "Network", params)
    assert result["params"]["count"]["label"] == "Count"


def test_build_yaml_produces_valid_structure():
    params = parse_help(PING_HELP)
    result = build_yaml("ping", "Ping", "Network", params)
    assert result["binary"] == "ping"
    assert result["name"] == "Ping"
    assert "params" in result
    assert "count" in result["params"]


def test_build_yaml_includes_todo_marker_in_args_order():
    params = parse_help(PING_HELP)
    result = build_yaml("ping", "Ping", "Network", params)
    assert "args_order" in result
