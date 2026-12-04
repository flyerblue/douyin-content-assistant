"""CLI 客户端：参数拼装、错误分类、真实子进程（脚本替身）、路径探测。"""

import json
import subprocess
import sys

import pytest

from douyin_content_assistant.douyin.client import (
    DouyinCli,
    DouyinCliError,
    cli_available,
    python_runner,
    resolve_cli_path,
    script_runner,
)

from .conftest import fixture_responses


def test_favorites_builds_expected_argv():
    runner = python_runner(fixture_responses())
    cli = DouyinCli("fake-cli", runner=runner)
    items = cli.favorites(count=3)
    assert len(items) == 3
    assert runner.calls[0] == ["fake-cli", "user", "favorites", "--count", "3"]


def test_comments_passes_seconds_range():
    runner = python_runner(fixture_responses())
    cli = DouyinCli("fake-cli", runner=runner)
    cli.comments(1000, 2000, count=5)
    assert runner.calls[0] == ["fake-cli", "history", "comment", "--start-time", "1000", "--end-time", "2000", "--count", "5"]


def test_api_error_raises_with_log_id():
    payload = {"ok": False, "error": {"code": "INVALID_ARGUMENT", "message": "range"}, "data": {"log_id": "LOG1"}}
    cli = DouyinCli("x", runner=lambda argv: subprocess.CompletedProcess(argv, 0, stdout=json.dumps(payload), stderr=""))
    with pytest.raises(DouyinCliError) as exc:
        cli.likes()
    assert exc.value.kind == "API"
    assert "INVALID_ARGUMENT" in str(exc.value)
    assert exc.value.log_id == "LOG1"


def test_non_json_and_nonzero_exit_are_process_errors():
    bad_json = DouyinCli("x", runner=lambda argv: subprocess.CompletedProcess(argv, 0, stdout="oops", stderr=""))
    with pytest.raises(DouyinCliError) as exc:
        bad_json.favorites()
    assert exc.value.kind == "PROCESS"

    nonzero = DouyinCli("x", runner=lambda argv: subprocess.CompletedProcess(argv, 2, stdout="", stderr="boom"))
    with pytest.raises(DouyinCliError) as exc:
        nonzero.favorites()
    assert exc.value.kind == "PROCESS"
    assert "boom" in str(exc.value)


def test_missing_executable_is_not_found():
    def missing(argv):
        raise FileNotFoundError(argv)

    with pytest.raises(DouyinCliError) as exc:
        DouyinCli("nowhere", runner=missing).video_text("1")
    assert exc.value.kind == "NOT_FOUND"


def test_real_subprocess_via_script_runner(tmp_path):
    """用 python 脚本冒充 CLI：证明真实子进程路径能跑通并解析。"""
    script = tmp_path / "fake_cli.py"
    script.write_text(
        "import json,sys\n"
        "args = sys.argv[1:]\n"
        "assert args[:2] == ['user', 'favorites'], args\n"
        "print(json.dumps({'ok': True, 'data': {'data': {'Items': []}}}))\n",
        encoding="utf-8",
    )
    cli = DouyinCli(str(script), runner=script_runner(script))
    assert cli.favorites(2) == []


def test_resolve_cli_path_prefers_existing_file(tmp_path):
    exe = tmp_path / "douyin-open-cli.exe"
    exe.write_text("")
    assert resolve_cli_path(str(exe)) == str(exe)
    assert resolve_cli_path("does-not-exist") == "does-not-exist"
    assert cli_available(str(exe)) is True
    assert cli_available(str(tmp_path / "missing")) is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 安装目录探测")
def test_resolve_cli_path_checks_localappdata(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    exe = tmp_path / "douyin-open-cli" / "bin" / "douyin-open-cli.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.setattr("shutil.which", lambda _: None)
    assert resolve_cli_path("") == str(exe)
