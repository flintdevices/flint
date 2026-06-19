import subprocess
import sys
import os


def test_lint_imports_rejects_flint_import_in_pixie(tmp_path):
    """Verify that lint-imports catches a pixie module importing flint."""
    fake_pixie = tmp_path / "pixie"
    fake_pixie.mkdir()
    (fake_pixie / "__init__.py").write_text("")
    (fake_pixie / "bad_module.py").write_text("import flint\n")

    fake_flint = tmp_path / "flint"
    fake_flint.mkdir()
    (fake_flint / "__init__.py").write_text("")

    (tmp_path / "setup.cfg").write_text(
        "[importlinter]\n"
        "root_packages =\n"
        "    pixie\n"
        "    flint\n"
        "\n"
        "[importlinter:contract:1]\n"
        "name = pixie must not import flint\n"
        "type = forbidden\n"
        "source_modules = pixie\n"
        "forbidden_modules = flint\n"
    )

    result = subprocess.run(
        [sys.executable, "-m", "importlinter"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PYTHONPATH": str(tmp_path),
        },
    )
    assert result.returncode != 0, (
        f"Expected lint-imports to fail but it passed.\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )
