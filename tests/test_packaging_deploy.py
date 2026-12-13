from __future__ import annotations

import subprocess
from pathlib import Path


def test_make_deploy_rebuilds_helpers_and_runs_postinst():
    repo = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["make", "-n", "deploy", "HOST=pi@cpz"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    output = result.stdout
    assert "fetch-nexmon-artifacts" in output or "github.com/flintdevices/nexmon/releases/download/" in output
    assert "rsync -az --exclude='__pycache__' -e ssh packaging/" in output
    assert "packaging/deploy.sh" in output
    assert "APPLaunch.service" in output
    assert "dpkg-deb" not in output
    assert "apt-get" not in output

    deploy_script = (repo / "packaging/deploy.sh").read_text()
    wrapper = (repo / "packaging/flint.wrapper").read_text()
    assert 'FLINT_DISPLAY_BACKEND="${FLINT_DISPLAY_BACKEND:-framebuffer}"' in wrapper
    assert '"$STAGE"/packaging/helpers/*.c' in deploy_script
    assert "-Wall -Wextra -O2 -static" in deploy_script
    assert '"$STAGE/packaging/postinst"' in deploy_script
    assert "--force-reinstall /opt/flint" in deploy_script
    assert 'chmod 0755 "$HELPERS_DIR"\n' in deploy_script

    assert "mktemp -d /var/tmp/flint-deploy.XXXXXX" in output
    assert 'trap \\"rm -rf \\$stage\\" EXIT' in output
    assert "chown -R root:root" in output
    assert "chmod -R a-w" in output
    assert "systemctl --user is-active --quiet APPLaunch.service" in output
    assert "systemctl --user stop APPLaunch.service 2>/dev/null || true" not in output
    assert output.index("trap 'if [") < output.index("systemctl --user stop APPLaunch.service")
    assert "rsync -a --safe-links --delete /tmp/flint_sync/" in output
    assert "chown -R root:root" in output
    assert "chmod -R a-w" in output


def test_make_deploy_without_host_fails_before_fetching_nexmon():
    repo = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["make", "deploy"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "Usage: make deploy HOST=pi@<ip>" in result.stdout
    assert "curl -fL" not in result.stdout


def test_make_deploy_fast_remains_a_source_only_target():
    repo = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["make", "-n", "deploy-fast", "HOST=pi@cpz"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "/tmp/flint_sync/tools/" in result.stdout
    assert "packaging/deploy.sh" not in result.stdout
    assert "github.com/flintdevices/nexmon/releases/download/" not in result.stdout
    assert "chmod 0755 /usr/lib/flint/helpers" in result.stdout
