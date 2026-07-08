from flint.cli.main import _build_parser, _build_tool_parser


def test_parses_login_subcommand():
    parser = _build_parser()
    args = parser.parse_args(["login", "admin", "secret"])
    assert args.command == "login"
    assert args.command_args == ["admin", "secret"]


def test_parses_tools_subcommand():
    parser = _build_parser()
    args = parser.parse_args(["tools"])
    assert args.command == "tools"
    assert args.command_args == []


def test_global_flags_must_precede_the_command():
    parser = _build_parser()
    args = parser.parse_args(["--json", "wifi_scan", "--iface", "wlan1"])
    assert args.json is True
    assert args.command == "wifi_scan"
    assert args.command_args == ["--iface", "wlan1"]


def test_build_tool_parser_parses_string_flag():
    params = [
        {"key": "domain", "label": "Domain", "type": "string", "default": "",
         "required": True, "min": None, "max": None, "choices": [], "description": ""},
    ]
    tool_parser = _build_tool_parser("dig", params)
    args = tool_parser.parse_args(["--domain", "example.com"])
    assert args.domain == "example.com"


def test_build_tool_parser_parses_bool_flag():
    params = [
        {"key": "verbose", "label": "Verbose", "type": "bool", "default": False,
         "required": False, "min": None, "max": None, "choices": [], "description": ""},
    ]
    tool_parser = _build_tool_parser("dig", params)
    args = tool_parser.parse_args(["--verbose"])
    assert args.verbose is True


def test_build_tool_parser_omitted_bool_flag_defers_to_server_default():
    """An omitted bool flag must stay None (filtered out of tool_args), not be
    forced to False — otherwise a schema default=True can never survive a run
    where the user doesn't explicitly pass the flag."""
    params = [
        {"key": "verbose", "label": "Verbose", "type": "bool", "default": True,
         "required": False, "min": None, "max": None, "choices": [], "description": ""},
    ]
    tool_parser = _build_tool_parser("dig", params)
    args = tool_parser.parse_args([])
    assert args.verbose is None


def test_build_tool_parser_no_prefixed_bool_flag_explicitly_disables():
    params = [
        {"key": "verbose", "label": "Verbose", "type": "bool", "default": True,
         "required": False, "min": None, "max": None, "choices": [], "description": ""},
    ]
    tool_parser = _build_tool_parser("dig", params)
    args = tool_parser.parse_args(["--no-verbose"])
    assert args.verbose is False


def test_build_tool_parser_enforces_choices():
    params = [
        {"key": "q_type", "label": "Query Type", "type": "enum", "default": "A",
         "required": False, "min": None, "max": None, "choices": ["A", "MX"], "description": ""},
    ]
    tool_parser = _build_tool_parser("dig", params)
    args = tool_parser.parse_args(["--q_type", "MX"])
    assert args.q_type == "MX"
