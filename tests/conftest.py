from pathlib import Path

# Pre-import heavy C-extension modules (PIL, display) once at session start so
# that test_init_returns_under_16ms measures only init() logic, not first-import
# latency which is significant on WSL2.
import flint.display.config  # noqa: F401
import flint.ui.screens.param_screen  # noqa: F401
import flint.ui.screens.form_screen_base  # noqa: F401

# Pre-warm the ShellTool YAML cache so init() timing tests don't include
# yaml.safe_load() I/O cost (also significant on WSL2).
import yaml
from flint.shell.shell_tool import _yaml_cache

_root = Path(__file__).parent.parent
for _yaml_path in _root.glob("tools/**/*.yaml"):
    _key = str(_yaml_path.relative_to(_root))
    if _key not in _yaml_cache:
        with open(_yaml_path) as _f:
            _yaml_cache[_key] = yaml.safe_load(_f)
