from pixie.process_runner import ProcessRunner, MockProcessRunner


def test_mock_process_runner_calls_on_line():
    received: list[str] = []
    runner = MockProcessRunner()
    rc = runner.run(["echo", "hello"], on_line=received.append, is_killed=lambda: False)
    assert rc == 0
    assert received == ["mock output"]


def test_mock_process_runner_respects_is_killed():
    received: list[str] = []
    runner = MockProcessRunner()
    rc = runner.run(["echo", "hello"], on_line=received.append, is_killed=lambda: True)
    # When killed before running, mock returns rc=1 and does not call on_line
    assert rc == 1
    assert received == []


def test_mock_satisfies_protocol():
    runner: ProcessRunner = MockProcessRunner()
    assert callable(runner.run)
