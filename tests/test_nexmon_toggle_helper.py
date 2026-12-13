from __future__ import annotations

import os
import subprocess
import time

import pytest


@pytest.fixture
def helper(tmp_path):
    compiler = os.environ.get("CC", "cc")
    fake_nexutil = tmp_path / "nexutil"
    fake_nexutil.write_text(
        "#!/usr/bin/env python3\n"
        "import fcntl, os, sys, time\n"
        "args_file = os.environ.get('NEXUTIL_ARGS_FILE')\n"
        "if args_file:\n"
        "    with open(args_file, 'w') as stream:\n"
        "        stream.write('\\n'.join(sys.argv[1:]))\n"
        "if os.environ.get('NEXUTIL_FLOOD') == '1':\n"
        "    flags = fcntl.fcntl(1, fcntl.F_GETFL)\n"
        "    fcntl.fcntl(1, fcntl.F_SETFL, flags | os.O_NONBLOCK)\n"
        "    payload = b'x' * 65536\n"
        "    for _ in range(8):\n"
        "        if os.fork() == 0:\n"
        "            break\n"
        "    while True:\n"
        "        try:\n"
        "            os.write(1, payload)\n"
        "        except BlockingIOError:\n"
        "            pass\n"
        "        except BrokenPipeError:\n"
        "            os._exit(0)\n"
        "time.sleep(float(os.environ.get('NEXUTIL_SLEEP', '0')))\n"
        "if '-m' in sys.argv:\n"
        "    sys.stdout.write('monitor: 0\\n')\n"
        "else:\n"
        "    sys.stdout.buffer.write(b'\\x00\\x00\\x00\\x00\\x00\\x00')\n"
    )
    fake_nexutil.chmod(0o755)
    output = tmp_path / "flint-nexmon-toggle"
    define = f'-DNEXUTIL="{fake_nexutil}"'
    compile_result = subprocess.run(
        [
            compiler,
            "-Wall",
            "-Wextra",
            "-O2",
            define,
            "-o",
            str(output),
            "packaging/helpers/flint-nexmon-toggle.c",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert compile_result.stderr == ""
    return output, fake_nexutil


def test_channel_action_passes_attached_chanspec_argument(helper, tmp_path):
    binary, _fake_nexutil = helper
    args_file = tmp_path / "args.txt"
    env = {**os.environ, "NEXUTIL_ARGS_FILE": str(args_file)}

    result = subprocess.run(
        [str(binary), "channel", "6"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert args_file.read_text().splitlines() == ["-I", "wlan0", "-k6/20"]


@pytest.mark.parametrize("action", ["status", "on", "rssi-mac"])
def test_blocking_nexutil_action_returns_timeout(helper, action):
    binary, _fake_nexutil = helper
    env = {**os.environ, "NEXUTIL_SLEEP": "6"}
    started = time.monotonic()

    try:
        result = subprocess.run(
            [str(binary), action],
            capture_output=True,
            text=True,
            env=env,
            timeout=5.5,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("Nexmon helper did not enforce its internal execution deadline")

    assert time.monotonic() - started < 5
    assert result.returncode != 0
    assert "timed out" in result.stderr.lower()


def test_continuous_capture_output_cannot_extend_deadline(helper):
    binary, _fake_nexutil = helper
    env = {**os.environ, "NEXUTIL_FLOOD": "1"}
    started = time.monotonic()

    try:
        result = subprocess.run(
            [str(binary), "status"],
            capture_output=True,
            text=True,
            env=env,
            timeout=5.5,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("continuous nexutil output bypassed the helper deadline")

    assert time.monotonic() - started < 5
    assert result.returncode != 0
    assert "timed out" in result.stderr.lower()


def test_capture_drain_checks_deadline_after_each_read(tmp_path):
    compiler = os.environ.get("CC", "cc")
    shim_header = tmp_path / "capture_shim.h"
    shim_header.write_text(
        "#include <poll.h>\n"
        "#include <stddef.h>\n"
        "#include <sys/types.h>\n"
        "long long fake_now_ms(void);\n"
        "int fake_poll(struct pollfd *fds, nfds_t count, int timeout);\n"
        "ssize_t fake_read(int fd, void *buffer, size_t length);\n"
    )
    shim = tmp_path / "capture_shim.c"
    shim.write_text(
        '#include "capture_shim.h"\n'
        "static long long ticks;\n"
        "long long fake_now_ms(void) { return ticks++; }\n"
        "int fake_poll(struct pollfd *fds, nfds_t count, int timeout) {\n"
        "    (void) count; (void) timeout; fds[0].revents = POLLIN; return 1;\n"
        "}\n"
        "ssize_t fake_read(int fd, void *buffer, size_t length) {\n"
        "    (void) fd; if (length == 0) return 0; ((char *)buffer)[0] = 'x'; return 1;\n"
        "}\n"
    )
    binary = tmp_path / "flint-nexmon-toggle-drain-test"
    subprocess.run(
        [
            compiler,
            "-Wall",
            "-Wextra",
            "-O2",
            "-include",
            str(shim_header),
            '-DNEXUTIL="/bin/true"',
            "-DNEXMON_TIMEOUT_MS=30",
            "-DNEXMON_POLL=fake_poll",
            "-DNEXMON_READ=fake_read",
            "-DNEXMON_NOW_MS=fake_now_ms",
            "-o",
            str(binary),
            "packaging/helpers/flint-nexmon-toggle.c",
            str(shim),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    result = subprocess.run(
        [str(binary), "status"],
        capture_output=True,
        text=True,
        timeout=1.5,
        check=False,
    )

    assert result.returncode != 0
    assert "timed out" in result.stderr.lower()
