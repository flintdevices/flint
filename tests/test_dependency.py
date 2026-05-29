from __future__ import annotations

from unittest.mock import MagicMock, patch

from flint.core.dependency import Dependency, collect_deps


def _make_registry(*tool_deps_pairs):
    tools = []
    for deps in tool_deps_pairs:
        tool = MagicMock()
        tool.name = "tool"
        tool.dependencies = deps
        tools.append(tool)
    registry = MagicMock()
    registry.all.return_value = tools
    return registry


def test_collect_deps_all_present():
    dep = Dependency("nmap", required=True)
    registry = _make_registry([dep])
    with patch("shutil.which", return_value="/usr/bin/nmap"):
        missing_req, missing_opt = collect_deps(registry)
    assert missing_req == []
    assert missing_opt == []


def test_collect_deps_required_missing():
    dep = Dependency("nmap", required=True)
    registry = _make_registry([dep])
    with patch("shutil.which", return_value=None):
        missing_req, missing_opt = collect_deps(registry)
    assert len(missing_req) == 1
    assert missing_req[0].name == "nmap"
    assert missing_opt == []


def test_collect_deps_optional_missing():
    dep = Dependency("aircrack-ng", required=False)
    registry = _make_registry([dep])
    with patch("shutil.which", return_value=None):
        missing_req, missing_opt = collect_deps(registry)
    assert missing_req == []
    assert len(missing_opt) == 1
    assert missing_opt[0].name == "aircrack-ng"


def test_collect_deps_no_duplicates():
    dep = Dependency("nmap", required=True)
    registry = _make_registry([dep], [dep])
    with patch("shutil.which", return_value=None):
        missing_req, _ = collect_deps(registry)
    assert len(missing_req) == 1


def test_collect_deps_tool_without_attribute():
    tool = MagicMock(spec=[])
    tool.name = "tool"
    registry = MagicMock()
    registry.all.return_value = [tool]
    with patch("shutil.which", return_value=None):
        missing_req, missing_opt = collect_deps(registry)
    assert missing_req == []
    assert missing_opt == []


def test_collect_deps_custom_check_passes():
    dep = Dependency("mytool", required=True, check="mytool --version")
    registry = _make_registry([dep])
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        missing_req, _ = collect_deps(registry)
    assert missing_req == []


def test_collect_deps_custom_check_fails():
    dep = Dependency("mytool", required=True, check="mytool --version")
    registry = _make_registry([dep])
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1)
        missing_req, _ = collect_deps(registry)
    assert len(missing_req) == 1
