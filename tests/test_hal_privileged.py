"""Helper-path centralization."""
from flint.hal.real._privileged import HELPER_DIR, helper


def test_helper_dir_matches_packaging_install_location():
    assert HELPER_DIR == "/usr/lib/flint/helpers"


def test_helper_builds_absolute_path():
    assert helper("flint-ap-up") == "/usr/lib/flint/helpers/flint-ap-up"
