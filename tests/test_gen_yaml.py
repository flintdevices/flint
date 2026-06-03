from tools.scripts.gen_yaml import parse_help, parse_usage, build_yaml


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


# ---------------------------------------------------------------------------
# parse_usage tests
# ---------------------------------------------------------------------------

TRACEPATH_HELP = """\
Usage: tracepath [options] <destination>
 -b  print both name and ip
 -l LENGTH  use packet of given length
 -m HOPS    use maximum <hops>
 -n         no dns name resolution
 -p PORT    use destination PORT
"""

NC_HELP = """\
usage: nc [options] [destination] [port]
 -l  listen for an incoming connection
 -v  verbose
 -z  zero-I/O mode (scan)
"""

NMAP_HELP = """\
Usage: nmap [Scan Type(s)] [Options] {target specification}
 -p <port ranges>  Only scan specified ports
 -sV               Determine service/version info
"""

DIG_HELP = """\
Usage: dig [@server] [domain] [q-type] [q-class] {q-opt}
 -b address   Set source IP address
"""

CURL_MULTI_USAGE_HELP = """\
Usage: curl [options...] <url>
       curl [options...] -T <file> <url>
 -X, --request <method>   Specify request command
 -d, --data <data>        HTTP POST data
"""

WGET_HELP = """\
Usage: wget [OPTION]... [URL]...
 -q, --quiet          Turn off wget output
 -O, --output-document=FILE  Write output to FILE
"""

WHOIS_HELP = """\
Usage: whois [OPTION]... OBJECT...
 -h HOST  Connect to server HOST
 -p PORT  Connect to port PORT
"""


def test_parse_usage_extracts_required_positional():
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    keys = [p["key"] for p in positionals]
    assert "destination" in keys


def test_parse_usage_required_from_angle_brackets():
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    dest = next(p for p in positionals if p["key"] == "destination")
    assert dest["required"] is True


def test_parse_usage_optional_from_square_brackets():
    positionals = parse_usage(NC_HELP, "nc")
    dest = next(p for p in positionals if p["key"] == "destination")
    assert dest["required"] is False


def test_parse_usage_extracts_multiple_positionals():
    positionals = parse_usage(NC_HELP, "nc")
    keys = [p["key"] for p in positionals]
    assert "destination" in keys
    assert "port" in keys


def test_parse_usage_infers_int_for_port():
    positionals = parse_usage(NC_HELP, "nc")
    port = next(p for p in positionals if p["key"] == "port")
    assert port["type"] == "int"


def test_parse_usage_infers_host_for_destination():
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    dest = next(p for p in positionals if p["key"] == "destination")
    assert dest["type"] == "host"


def test_parse_usage_filters_generic_tokens():
    # [OPTION]... and [Scan Type(s)] should not appear as positionals
    positionals = parse_usage(WGET_HELP, "wget")
    keys = [p["key"] for p in positionals]
    assert "option" not in keys
    assert "options" not in keys


def test_parse_usage_curly_braces_required():
    positionals = parse_usage(NMAP_HELP, "nmap")
    target = next((p for p in positionals if p["key"] == "target_specification"), None)
    assert target is not None
    assert target["required"] is True


def test_parse_usage_deduplicates_across_multiple_usage_lines():
    positionals = parse_usage(CURL_MULTI_USAGE_HELP, "curl")
    url_entries = [p for p in positionals if p["key"] == "url"]
    assert len(url_entries) == 1


def test_parse_usage_uppercase_bare_token_required():
    positionals = parse_usage(WHOIS_HELP, "whois")
    keys = [p["key"] for p in positionals]
    assert "object" in keys
    obj = next(p for p in positionals if p["key"] == "object")
    assert obj["required"] is True


def test_parse_usage_excludes_flags():
    # No token starting with '-' should appear as a positional
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    for p in positionals:
        assert not p["key"].startswith("-")


# ---------------------------------------------------------------------------
# parse_help + positionals integration tests
# ---------------------------------------------------------------------------

def test_parse_help_with_positionals_appends_to_params():
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    params = parse_help(TRACEPATH_HELP, positionals=positionals)
    keys = [p["key"] for p in params]
    assert "destination" in keys


def test_parse_help_positionals_have_empty_flags():
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    params = parse_help(TRACEPATH_HELP, positionals=positionals)
    dest = next(p for p in params if p["key"] == "destination")
    assert dest["flags"] == []


def test_parse_help_positionals_come_after_flags():
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    params = parse_help(TRACEPATH_HELP, positionals=positionals)
    keys = [p["key"] for p in params]
    dest_idx = keys.index("destination")
    # All flag params come before destination
    flag_params = [p for p in params if p["flags"]]
    last_flag_idx = max(keys.index(p["key"]) for p in flag_params)
    assert dest_idx > last_flag_idx


def test_parse_help_deduplicates_positional_vs_flag():
    # If a flag param already has key 'port', the positional [port] should be dropped
    positionals = parse_usage(NC_HELP, "nc")
    # Inject a fake 'port' flag param via modified help
    nc_with_port_flag = NC_HELP + " -p PORT    use port PORT\n"
    params = parse_help(nc_with_port_flag, positionals=positionals)
    port_entries = [p for p in params if p["key"] == "port"]
    assert len(port_entries) == 1


def test_build_yaml_positionals_at_end_of_args_order():
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    params = parse_help(TRACEPATH_HELP, positionals=positionals)
    result = build_yaml("tracepath", "Tracepath", "Network", params)
    args_order = result["args_order"]
    assert args_order[-1] == "destination"


def test_build_yaml_positionals_have_no_flag_in_args_order():
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    params = parse_help(TRACEPATH_HELP, positionals=positionals)
    result = build_yaml("tracepath", "Tracepath", "Network", params)
    args_order = result["args_order"]
    # destination should appear exactly once as bare key, not preceded by a flag
    dest_indices = [i for i, t in enumerate(args_order) if t == "destination"]
    assert len(dest_indices) == 1
    idx = dest_indices[0]
    if idx > 0:
        assert not args_order[idx - 1].startswith("-")


def test_build_yaml_positional_required_propagated():
    positionals = parse_usage(TRACEPATH_HELP, "tracepath")
    params = parse_help(TRACEPATH_HELP, positionals=positionals)
    result = build_yaml("tracepath", "Tracepath", "Network", params)
    assert result["params"]["destination"]["required"] is True
