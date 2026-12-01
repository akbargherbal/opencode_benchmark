"""Tests for bench/run.py."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

import common as c
import run as r


@pytest.fixture
def version_call(monkeypatch):
    """Stub `opencode --version` so main() does not touch the service."""

    def fake_call(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, stdout="opencode v2.4.1\n", stderr="")

    monkeypatch.setattr(c, "call", fake_call)
    return fake_call


# --------------------------------------------------------------------------
# argument parsing and status labels
# --------------------------------------------------------------------------


def test_parse_args_defaults_are_sequential_and_free():
    args = r.parse_args(["fix-bug"])

    assert args.jobs == 1
    assert args.scope == "opencode"
    assert args.thinking is None
    assert args.include_paid is False
    assert args.models == ""
    assert args.no_grade is False


def test_parse_args_thinking_choices():
    args = r.parse_args(["fix-bug", "--thinking", "xhigh", "--jobs", "3"])
    assert args.thinking == "xhigh"
    assert args.jobs == 3


@pytest.mark.parametrize(
    "result,expected",
    [
        ({"timed_out": True}, "TIMEOUT"),
        ({"timed_out": False, "exit_code": 0, "grade": {"passed": True}}, "PASS"),
        ({"timed_out": False, "exit_code": 0, "grade": {"passed": False}}, "FAIL"),
        ({"timed_out": False, "exit_code": 0, "grade": None}, "ok"),
        ({"timed_out": False, "exit_code": 7, "grade": None}, "exit 7"),
    ],
)
def test_status_line(result, expected):
    assert r.status_line(result) == expected


# --------------------------------------------------------------------------
# model planning
# --------------------------------------------------------------------------


def test_list_models_prints_workspace_dirs(monkeypatch, capsys, make_task, make_model):
    directory = make_task()
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])

    assert r.main([str(directory), "--list-models"]) == 0

    out = capsys.readouterr().out
    assert "opencode-deepseek-v4.1-flash-free--max" in out
    assert "thinking  last" in out


def test_task_json_thinking_is_the_default(monkeypatch, capsys, make_task, make_model):
    directory = make_task(task_json={"thinking": "high"})
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])

    r.main([str(directory), "--list-models"])
    assert "--high" in capsys.readouterr().out


def test_cli_thinking_overrides_task_json(monkeypatch, capsys, make_task, make_model):
    directory = make_task(task_json={"thinking": "high"})
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])

    r.main([str(directory), "--list-models", "--thinking", "none"])
    assert "--default" in capsys.readouterr().out


def test_task_json_models_are_passed_as_patterns(monkeypatch, make_task, make_model):
    directory = make_task(task_json={"models": ["deepseek"]})
    captured = {}

    def fake_select(**kwargs):
        captured.update(kwargs)
        return [make_model()]

    monkeypatch.setattr(c, "select_models", fake_select)
    r.main([str(directory), "--list-models"])

    assert captured["patterns"] == ["deepseek"]
    assert captured["scope"] == "opencode"
    assert captured["free_only"] is True


def test_duplicate_workspace_names_are_refused(monkeypatch, capsys, make_task, make_model):
    directory = make_task()
    duplicate = make_model()
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [duplicate, duplicate])

    assert r.main([str(directory), "--list-models"]) == 2
    assert "duplicate workspace names" in capsys.readouterr().err


def test_no_models_exits_two(monkeypatch, capsys, make_task):
    directory = make_task()
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [])

    assert r.main([str(directory), "--list-models"]) == 2
    assert "no models matched" in capsys.readouterr().err


def test_missing_task_is_a_usage_error(capsys):
    assert r.main([]) == 2
    assert "task is required" in capsys.readouterr().err


# --------------------------------------------------------------------------
# main flow
# --------------------------------------------------------------------------


def test_dry_run_prepares_workspaces(monkeypatch, tmp_path, make_task, make_model, version_call):
    directory = make_task(seed={"a.txt": "x"})
    runs = tmp_path / "runs"
    monkeypatch.setattr(c, "RUNS_DIR", runs)
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: ["browse"])
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])

    assert r.main([str(directory), "--dry-run"]) == 0

    workspaces = list(runs.glob("*/opencode-deepseek-v4.1-flash-free--max/workspace"))
    assert len(workspaces) == 1
    assert (workspaces[0] / "a.txt").read_text() == "x"
    assert (runs / workspaces[0].parents[1].name / "manifest.json").exists()


def make_result(model="opencode/deepseek-v4.1-flash-free", exit_code=0, timed_out=False, passed=True):
    return {
        "model": model,
        "spec": "opencode/deepseek-v4.1-flash-free#max",
        "variant": "max",
        "title": "t",
        "session_id": "ses_1",
        "exit_code": exit_code,
        "duration_s": 1.0,
        "timed_out": timed_out,
        "workspace": "/tmp/ws",
        "events": "",
        "stderr": "",
        "started_at": "2026-01-01T00:00:00+00:00",
        "grade": {"passed": passed} if passed is not None else None,
        "files_changed": [],
    }


def test_main_runs_and_writes_summary(monkeypatch, tmp_path, make_task, make_model, version_call):
    directory = make_task()
    runs = tmp_path / "runs"
    monkeypatch.setattr(c, "RUNS_DIR", runs)
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])

    seen = []

    def fake_run_one(task, model, variant, run_dir):
        seen.append((c.display_name(model), variant, run_dir))
        return make_result()

    monkeypatch.setattr(r, "run_one", fake_run_one)

    assert r.main([str(directory)]) == 0
    assert len(seen) == 1
    assert seen[0][1] == "max"

    summaries = list(runs.glob("*/summary.json"))
    assert len(summaries) == 1
    assert json.loads(summaries[0].read_text())[0]["session_id"] == "ses_1"


def test_main_returns_one_when_a_run_crashed(monkeypatch, tmp_path, make_task, make_model, version_call):
    directory = make_task()
    monkeypatch.setattr(c, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])
    monkeypatch.setattr(r, "run_one", lambda *a: make_result(exit_code=9, passed=None))

    assert r.main([str(directory)]) == 1


def test_main_parallel_branch(monkeypatch, tmp_path, make_task, make_model, version_call):
    directory = make_task()
    monkeypatch.setattr(c, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(
        c,
        "select_models",
        lambda **kwargs: [make_model(id="a"), make_model(id="b")],
    )
    monkeypatch.setattr(r, "run_one", lambda task, model, variant, run_dir: make_result(model=model["id"]))

    assert r.main([str(directory), "--jobs", "2"]) == 0
    summary = json.loads(next((tmp_path / "runs").glob("*/summary.json")).read_text())
    assert len(summary) == 2


def test_run_ids_do_not_collide_within_the_same_second(
    monkeypatch, tmp_path, make_task, make_model, version_call
):
    class FrozenDatetime(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 1, 1, 12, 0, 0, tzinfo=tz)

    directory = make_task()
    runs = tmp_path / "runs"
    monkeypatch.setattr(c, "RUNS_DIR", runs)
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: [])
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])
    monkeypatch.setattr(r, "datetime", FrozenDatetime)

    assert r.main([str(directory), "--dry-run"]) == 0
    assert r.main([str(directory), "--dry-run"]) == 0

    names = sorted(p.name for p in runs.iterdir())
    assert names == ["20260101-120000-demo", "20260101-120000-demo-2"]


# --------------------------------------------------------------------------
# a single run
# --------------------------------------------------------------------------


@pytest.fixture
def captured_run(monkeypatch):
    captured = {}

    def fake_run_streaming(cmd, cwd, stdout_path, stderr_path, timeout, env=None):
        captured.update(cmd=cmd, cwd=Path(cwd), env=env, timeout=timeout)
        Path(stdout_path).write_text('{"type":"step_start","sessionID":"ses_abc"}\n')
        return 0, 1.2, False

    monkeypatch.setattr(c, "run_streaming", fake_run_streaming)
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: ["browse"])
    return captured


def test_run_one_sets_pwd_to_the_workspace(monkeypatch, tmp_path, make_task, make_model, captured_run):
    task = c.load_task(str(make_task(seed={"a.txt": "x"})))
    model = make_model()

    result = r.run_one(task, model, "high", tmp_path / "run")

    assert captured_run["env"]["PWD"] == str(captured_run["cwd"])
    assert captured_run["cwd"].name == "workspace"
    assert "opencode-deepseek-v4.1-flash-free--high" in str(captured_run["cwd"])
    assert result["session_id"] == "ses_abc"
    assert (captured_run["cwd"].parent / "result.json").exists()


def test_run_one_uses_expected_cli_flags(tmp_path, make_task, make_model, captured_run):
    task = c.load_task(str(make_task()))
    r.run_one(task, make_model(), "high", tmp_path / "run")

    cmd = captured_run["cmd"]
    assert cmd[:2] == [c.bench_bin(), "run"]
    assert cmd[cmd.index("--model") + 1] == "opencode/deepseek-v4.1-flash-free#high"
    assert cmd[cmd.index("--agent") + 1] == "build"
    assert "--auto" in cmd
    assert "--archived" in cmd
    assert cmd[cmd.index("--format") + 1] == "json"


def test_run_one_sends_the_announced_prompt(tmp_path, make_task, make_model, captured_run):
    directory = make_task(skill="---\nname: frontend\n---\n", prompt="# Build it\n")
    task = c.load_task(str(directory))

    r.run_one(task, make_model(), "high", tmp_path / "run")

    prompt = captured_run["cmd"][2]
    assert prompt.startswith("The skill `frontend` is installed")
    assert prompt.endswith("# Build it\n")


def test_run_one_grades_when_not_timed_out(monkeypatch, tmp_path, make_task, make_model, captured_run):
    directory = make_task(task_json={"grade": {"command": ["true"], "copy": []}})
    task = c.load_task(str(directory))
    called = {}

    def fake_grade(task_arg, workspace):
        called["workspace"] = workspace
        return {"passed": True, "exit_code": 0, "stdout": "", "stderr": ""}

    monkeypatch.setattr(c, "grade", fake_grade)

    result = r.run_one(task, make_model(), "high", tmp_path / "run")
    assert result["grade"]["passed"] is True
    assert called["workspace"] == captured_run["cwd"]


def test_run_one_skips_grading_on_timeout(monkeypatch, tmp_path, make_task, make_model):
    directory = make_task(task_json={"grade": {"command": ["true"], "copy": []}})
    task = c.load_task(str(directory))
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: [])
    monkeypatch.setattr(
        c,
        "run_streaming",
        lambda *a, **k: (9, 0.5, True),
    )
    monkeypatch.setattr(c, "grade", lambda *a: pytest.fail("grader should not run"))

    result = r.run_one(task, make_model(), None, tmp_path / "run")
    assert result["timed_out"] is True
    assert result["grade"] is None


def test_run_one_records_changed_files_before_grading(
    monkeypatch, tmp_path, make_task, make_model, captured_run
):
    directory = make_task(task_json={"grade": {"command": ["true"], "copy": []}})
    task = c.load_task(str(directory))
    order = []

    monkeypatch.setattr(c, "changed_files", lambda ws: order.append("changed") or ["a.txt"])
    monkeypatch.setattr(c, "grade", lambda *a: order.append("grade") or {"passed": True})

    result = r.run_one(task, make_model(), "high", tmp_path / "run")
    assert order == ["changed", "grade"]
    assert result["files_changed"] == ["a.txt"]


# --------------------------------------------------------------------------
# CLI overrides
# --------------------------------------------------------------------------


def test_cli_overrides_task_settings(monkeypatch, tmp_path, make_task, make_model, version_call):
    directory = make_task(
        task_json={"grade": {"command": ["true"], "copy": []}, "timeout_seconds": 10}
    )
    runs = tmp_path / "runs"
    monkeypatch.setattr(c, "RUNS_DIR", runs)
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: [])
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])

    assert (
        r.main(
            [str(directory), "--dry-run", "--timeout", "42", "--agent", "plan", "--no-grade"]
        )
        == 0
    )

    manifest = json.loads(next(runs.glob("*/manifest.json")).read_text())
    assert manifest["timeout_seconds"] == 42
    assert manifest["task"]["agent"] == "plan"
    assert "grade" not in manifest["task"]


def test_explicit_run_id_is_used(monkeypatch, tmp_path, make_task, make_model, version_call):
    directory = make_task()
    runs = tmp_path / "runs"
    monkeypatch.setattr(c, "RUNS_DIR", runs)
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: [])
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])

    assert r.main([str(directory), "--dry-run", "--run-id", "custom-run"]) == 0
    assert (runs / "custom-run" / "manifest.json").exists()


def test_limit_truncates_the_plan(monkeypatch, capsys, make_task, make_model):
    directory = make_task()
    monkeypatch.setattr(
        c, "select_models", lambda **kwargs: [make_model(id="aaa"), make_model(id="bbb")]
    )

    assert r.main([str(directory), "--list-models", "--limit", "1"]) == 0

    out = capsys.readouterr().out
    assert "opencode/aaa" in out
    assert "opencode/bbb" not in out


def test_task_with_skill_is_announced_in_the_plan(
    monkeypatch, capsys, tmp_path, make_task, make_model, version_call
):
    directory = make_task(skill="---\nname: frontend\n---\n")
    monkeypatch.setattr(c, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: [])
    monkeypatch.setattr(c, "select_models", lambda **kwargs: [make_model()])

    assert r.main([str(directory), "--dry-run"]) == 0
    assert "skill     frontend" in capsys.readouterr().out


# --------------------------------------------------------------------------
# missing models
# --------------------------------------------------------------------------


def fill_diagnostics(kwargs):
    diagnostics = kwargs.get("diagnostics")
    if diagnostics is not None:
        diagnostics["catalog"] = [
            "opencode/deepseek-v4.1-flash-free",
            "opencode/flint-40b-free",
        ]
        diagnostics["rejected"] = {"opencode/flint-40b-free": "paid"}


def test_missing_requested_model_warns(monkeypatch, capsys, make_task, make_model):
    directory = make_task(task_json={"models": ["deepseek", "flint", "nosuchmodel"]})

    def fake_select(**kwargs):
        fill_diagnostics(kwargs)
        return [make_model()]

    monkeypatch.setattr(c, "select_models", fake_select)

    assert r.main([str(directory), "--list-models"]) == 0

    err = capsys.readouterr().err
    assert "'flint' excluded: paid" in err
    assert "'nosuchmodel' is not in this catalog" in err


def test_strict_models_turns_a_warning_into_a_failure(
    monkeypatch, capsys, make_task, make_model
):
    directory = make_task(task_json={"models": ["flint"]})

    def fake_select(**kwargs):
        fill_diagnostics(kwargs)
        return [make_model()]

    monkeypatch.setattr(c, "select_models", fake_select)

    assert r.main([str(directory), "--list-models", "--strict-models"]) == 2
    assert "--strict-models" in capsys.readouterr().err


def test_explain_lists_the_reason_for_each_model(
    monkeypatch, capsys, make_task, make_model
):
    directory = make_task(task_json={"models": ["deepseek"]})

    def fake_select(**kwargs):
        fill_diagnostics(kwargs)
        return [make_model()]

    monkeypatch.setattr(c, "select_models", fake_select)

    assert r.main([str(directory), "--explain"]) == 0

    out = capsys.readouterr().out
    assert "opencode/deepseek-v4.1-flash-free" in out
    assert "selected" in out
    assert "opencode/flint-40b-free" in out
    assert "paid" in out
