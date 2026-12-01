"""Tests for bench/common.py."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import common as c


# --------------------------------------------------------------------------
# model discovery and selection
# --------------------------------------------------------------------------


def test_is_free_requires_known_zero_cost():
    assert c.is_free({"cost": [{"input": 0, "output": 0}]}) is True
    assert c.is_free({"cost": [{"input": 0, "output": 0}, {"input": 0, "output": 0}]}) is True
    assert c.is_free({"cost": [{"input": 3, "output": 5}]}) is False
    assert c.is_free({"cost": [{"input": 0, "output": 9}]}) is False
    assert c.is_free({"cost": []}) is False
    assert c.is_free({}) is False


def test_select_models_defaults_to_free_tool_capable_opencode(monkeypatch, make_model):
    catalog = [
        make_model(),
        make_model(id="paid", cost=[{"input": 3, "output": 5}]),
        make_model(id="image", type="image"),
        make_model(id="notools", capabilities={"tools": False}),
        make_model(id="stale", status="deprecated"),
        make_model(id="off", enabled=False),
        make_model(id="gemini", providerID="google"),
    ]
    monkeypatch.setattr(c, "fetch_models", lambda: catalog)

    selected = c.select_models()
    assert [m["id"] for m in selected] == ["deepseek-v4.1-flash-free"]


def test_select_models_scope_all_includes_other_providers(monkeypatch, make_model):
    catalog = [make_model(), make_model(id="gemini", providerID="google")]
    monkeypatch.setattr(c, "fetch_models", lambda: catalog)

    ids = {m["id"] for m in c.select_models(scope="all")}
    assert ids == {"deepseek-v4.1-flash-free", "gemini"}


def test_select_models_include_paid(monkeypatch, make_model):
    catalog = [make_model(id="paid", cost=[{"input": 3, "output": 5}])]
    monkeypatch.setattr(c, "fetch_models", lambda: catalog)

    assert c.select_models() == []
    assert [m["id"] for m in c.select_models(free_only=False)] == ["paid"]


def test_select_models_patterns_and_providers(monkeypatch, make_model):
    catalog = [
        make_model(),
        make_model(id="gemini-3-flash", providerID="google"),
        make_model(id="gpt-6", providerID="openai"),
    ]
    monkeypatch.setattr(c, "fetch_models", lambda: catalog)

    assert [m["id"] for m in c.select_models(scope="all", patterns=["gem"])] == ["gemini-3-flash"]
    assert [m["id"] for m in c.select_models(scope="all", providers=["openai"])] == ["gpt-6"]
    # Patterns are matched case-insensitively against provider/model.
    assert [m["id"] for m in c.select_models(scope="all", patterns=["GEMINI"])] == ["gemini-3-flash"]


def test_select_models_sorted(monkeypatch, make_model):
    catalog = [make_model(id="b"), make_model(id="a")]
    monkeypatch.setattr(c, "fetch_models", lambda: catalog)
    assert [m["id"] for m in c.select_models()] == ["a", "b"]


def test_select_models_empty_catalog_is_an_error(monkeypatch):
    monkeypatch.setattr(c, "fetch_models", lambda: [])
    monkeypatch.setattr(c, "CATALOG_RETRY_DELAY", 0)
    with pytest.raises(SystemExit):
        c.select_models()


def test_select_models_recovers_from_a_transient_empty_catalog(monkeypatch, make_model):
    answers = iter([[], [make_model()]])
    monkeypatch.setattr(c, "fetch_models", lambda: next(answers))
    monkeypatch.setattr(c, "CATALOG_RETRY_DELAY", 0)

    assert [m["id"] for m in c.select_models()] == ["deepseek-v4.1-flash-free"]


# --------------------------------------------------------------------------
# variants and naming
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "variants,requested,expected",
    [
        ([], "last", None),
        ([], "high", None),
        ([{"id": "low"}, {"id": "high"}], "last", "high"),
        ([{"id": "low"}, {"id": "high"}], "high", "high"),
        ([{"id": "low"}, {"id": "high"}], "medium", "high"),
        ([{"id": "none"}, {"id": "high"}], "low", "high"),  # tie -> higher effort
        ([{"id": "low"}, {"id": "high"}], "none", None),
        ([{"id": "low"}, {"id": "high"}], "bogus", "high"),
        ([{"id": "thinking"}], "high", "thinking"),
        ([{"id": "minimal"}, {"id": "max"}], "xhigh", "max"),
    ],
)
def test_pick_variant(variants, requested, expected):
    assert c.pick_variant({"variants": variants}, requested) == expected


def test_pick_variant_ignores_blank_ids():
    model = {"variants": [{"id": ""}, {"id": "high"}]}
    assert c.pick_variant(model, "last") == "high"


def test_model_spec_and_display_name(make_model):
    model = make_model(providerID="huggingface", id="org/model")
    assert c.display_name(model) == "huggingface/org/model"
    assert c.model_spec(model, "high") == "huggingface/org/model#high"
    assert c.model_spec(model, None) == "huggingface/org/model"


def test_slug_includes_provider_model_and_variant(make_model):
    model = make_model()
    assert c.slug(model, "high") == "opencode-deepseek-v4.1-flash-free--high"
    assert c.slug(model, None) == "opencode-deepseek-v4.1-flash-free--default"


def test_slug_is_unique_per_variant(make_model):
    model = make_model()
    assert c.slug(model, "high") != c.slug(model, "max")


# --------------------------------------------------------------------------
# tasks
# --------------------------------------------------------------------------


def test_resolve_task_by_name_and_path(make_task, monkeypatch):
    directory = make_task(name="alpha")
    monkeypatch.setattr(c, "TASKS_DIR", directory.parent)

    assert c.resolve_task("alpha") == directory.resolve()
    assert c.resolve_task(str(directory)) == directory.resolve()

    with pytest.raises(SystemExit):
        c.resolve_task("does-not-exist")


def test_load_task_defaults(make_task):
    task = c.load_task(str(make_task()))

    assert task["name"] == "demo"
    assert task["timeout_seconds"] == 1800
    assert task["agent"] == "build"
    assert task["allow_external"] is False
    assert task["git_init"] is True
    assert task["thinking"] == "last"
    assert task["models"] == []
    assert task["skills"] == []
    assert task["_prompt"] == "# Do it\n"
    assert task["_prompt_with_skills"] == "# Do it\n"


def test_load_task_requires_task_md(tmp_path):
    directory = tmp_path / "empty"
    directory.mkdir()
    with pytest.raises(SystemExit):
        c.load_task(str(directory))


def test_load_task_rejects_leading_dash(make_task):
    with pytest.raises(SystemExit):
        c.load_task(str(make_task(prompt="--auto\n")))


def test_load_task_detects_drop_in_skill(make_task):
    directory = make_task(skill="---\nname: frontend\n---\nbody\n")
    task = c.load_task(str(directory))

    assert task["skills"] == [str((directory / "skill").resolve())]
    assert task["_prompt_with_skills"].startswith(
        "The skill `frontend` is installed in this workspace."
    )
    assert task["_prompt_with_skills"].endswith("# Do it\n")


def test_load_task_can_suppress_skill_announcement(make_task):
    directory = make_task(skill="---\nname: frontend\n---\n", task_json={"announce_skill": False})
    task = c.load_task(str(directory))

    assert task["_prompt_with_skills"] == "# Do it\n"


def test_load_task_dedupes_a_skill_declared_twice(make_task):
    directory = make_task(skill="---\nname: frontend\n---\n", task_json={"skills": ["skill"]})
    task = c.load_task(str(directory))

    assert task["skills"] == [str((directory / "skill").resolve())]
    assert task["_prompt_with_skills"].count("`frontend`") == 1


def test_load_task_accepts_a_plural_skills_folder(make_task):
    directory = make_task()
    for name in ("frontend", "backend"):
        bundle = directory / "skills" / name
        bundle.mkdir(parents=True)
        (bundle / "SKILL.md").write_text(f"---\nname: {name}\n---\n")

    task = c.load_task(str(directory))

    assert len(task["skills"]) == 2
    assert "`frontend`" in task["_prompt_with_skills"]
    assert "`backend`" in task["_prompt_with_skills"]


def test_load_task_rejects_an_empty_skills_folder(make_task):
    directory = make_task()
    (directory / "skills").mkdir()
    (directory / "skills" / "not-a-skill").mkdir()

    with pytest.raises(SystemExit):
        c.load_task(str(directory))


def test_load_task_prefers_singular_skill_folder(make_task):
    directory = make_task(skill="---\nname: frontend\n---\n")
    other = directory / "skills" / "backend"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text("---\nname: backend\n---\n")

    task = c.load_task(str(directory))
    assert [c.skill_name(Path(p)) for p in task["skills"]] == ["frontend"]


def test_load_task_resolves_declared_relative_skill(make_task):
    directory = make_task(task_json={"skills": ["../external-skill"]})
    external = directory.parent / "external-skill"
    external.mkdir()
    (external / "SKILL.md").write_text("---\nname: ext\n---\n")

    task = c.load_task(str(directory))
    assert task["skills"] == [str(external.resolve())]
    assert "`ext`" in task["_prompt_with_skills"]


def test_load_task_rejects_skill_without_skilmd(make_task):
    directory = make_task(task_json={"skills": ["../broken"]})
    broken = directory.parent / "broken"
    broken.mkdir()

    with pytest.raises(SystemExit):
        c.load_task(str(directory))


def test_skill_name_falls_back_to_directory(tmp_path):
    skill = tmp_path / "no-frontmatter"
    skill.mkdir()
    (skill / "SKILL.md").write_text("just text\n")
    assert c.skill_name(skill) == "no-frontmatter"


def test_public_task_drops_private_keys(make_task):
    task = c.load_task(str(make_task()))
    public = c.public_task(task)

    assert "_prompt" not in public
    assert "_dir" not in public
    assert public["name"] == "demo"


# --------------------------------------------------------------------------
# workspace preparation
# --------------------------------------------------------------------------


def test_prepare_workspace_copies_seed_skill_and_config(tmp_path, monkeypatch, make_task):
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: ["browse", "musescore"])
    directory = make_task(seed={"src/a.py": "print(1)\n"}, skill="---\nname: frontend\n---\n")
    task = c.load_task(str(directory))

    workspace = c.prepare_workspace(tmp_path / "subject", task)

    assert (workspace / "src" / "a.py").read_text() == "print(1)\n"
    assert (workspace / ".opencode" / "skills" / "frontend" / "SKILL.md").exists()
    assert (workspace / ".git").is_dir()

    config = json.loads((workspace / "opencode.json").read_text())
    assert config["mcp"]["servers"] == {
        "browse": {"enabled": False},
        "musescore": {"enabled": False},
    }
    assert {
        "action": "external_directory",
        "resource": "*",
        "effect": "deny",
    } in config["permissions"]


def test_prepare_workspace_without_seed(tmp_path, monkeypatch, make_task):
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: [])
    task = c.load_task(str(make_task()))

    workspace = c.prepare_workspace(tmp_path / "subject", task)
    assert workspace.is_dir()
    assert list(workspace.iterdir())  # opencode.json and .git at least


def test_write_bench_config_merges_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: ["browse"])
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "opencode.json").write_text(
        json.dumps(
            {
                "model": "x/y",
                "permissions": [{"action": "read", "resource": "*", "effect": "allow"}],
            }
        )
    )

    task = {"allow_external": True}
    c.write_bench_config(workspace, task)
    c.write_bench_config(workspace, task)

    config = json.loads((workspace / "opencode.json").read_text())
    assert config["model"] == "x/y"
    assert config["permissions"][0] == {"action": "read", "resource": "*", "effect": "allow"}
    external = [p for p in config["permissions"] if p["action"] == "external_directory"]
    assert len(external) == 1
    assert external[0]["effect"] == "allow"
    assert config["mcp"]["servers"]["browse"]["enabled"] is False


def test_changed_files_ignores_interpreter_caches(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("1")
    c.init_git(workspace)
    assert c.changed_files(workspace) == []

    (workspace / "a.txt").write_text("2")
    (workspace / "b.txt").write_text("3")
    cache = workspace / "__pycache__"
    cache.mkdir()
    (cache / "x.pyc").write_text("")

    changed = c.changed_files(workspace)
    assert "a.txt" in changed
    assert "b.txt" in changed
    assert not any("__pycache__" in path for path in changed)


def test_changed_files_without_git(tmp_path):
    assert c.changed_files(tmp_path) == []


def test_init_git_is_idempotent(tmp_path):
    c.init_git(tmp_path)
    head = (tmp_path / ".git" / "HEAD")
    assert head.exists()
    before = head.stat().st_mtime_ns
    c.init_git(tmp_path)
    assert head.stat().st_mtime_ns == before


# --------------------------------------------------------------------------
# event parsing and export
# --------------------------------------------------------------------------


def test_parse_session_id(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text('not json\n{"type":"step_start","sessionID":"ses_1"}\n')
    assert c.parse_session_id(events) == "ses_1"

    events.write_text('{"type":"step_start"}\n')
    assert c.parse_session_id(events) is None
    assert c.parse_session_id(tmp_path / "missing.jsonl") is None


def test_export_session_success_and_failure(monkeypatch, tmp_path):
    payload = {"info": {"id": "ses_1"}, "messages": []}
    monkeypatch.setattr(
        c,
        "call",
        lambda *a, **k: subprocess.CompletedProcess([], 0, stdout=json.dumps(payload), stderr=""),
    )
    assert c.export_session("ses_1", tmp_path) == payload

    monkeypatch.setattr(
        c,
        "call",
        lambda *a, **k: subprocess.CompletedProcess([], 1, stdout="", stderr="boom"),
    )
    assert c.export_session("ses_1", tmp_path) is None

    monkeypatch.setattr(
        c,
        "call",
        lambda *a, **k: subprocess.CompletedProcess([], 0, stdout="not json", stderr=""),
    )
    assert c.export_session("ses_1", tmp_path) is None


# --------------------------------------------------------------------------
# process control
# --------------------------------------------------------------------------


def test_run_streaming_captures_output(tmp_path):
    out = tmp_path / "out.txt"
    err = tmp_path / "err.txt"

    code, duration, timed_out = c.run_streaming(["bash", "-c", "echo hello"], tmp_path, out, err, 10)

    assert (code, timed_out) == (0, False)
    assert out.read_text() == "hello\n"
    assert duration >= 0


def test_run_streaming_hard_kills_on_timeout(tmp_path):
    out = tmp_path / "out.txt"
    err = tmp_path / "err.txt"

    code, duration, timed_out = c.run_streaming(["sleep", "30"], tmp_path, out, err, 0.4)

    assert timed_out is True
    assert code != 0
    assert duration < 15


def test_run_streaming_sigkills_a_process_that_ignores_sigterm(tmp_path):
    out = tmp_path / "out.txt"
    err = tmp_path / "err.txt"
    stubborn = "trap '' TERM; while true; do sleep 1; done"

    code, duration, timed_out = c.run_streaming(
        ["bash", "-c", stubborn], tmp_path, out, err, 0.3, grace=0.3
    )

    assert timed_out is True
    assert duration < 10


def test_terminate_ignores_an_already_dead_process():
    class Dead:
        pid = 999_999

    c._terminate(Dead())  # must not raise


# --------------------------------------------------------------------------
# grading
# --------------------------------------------------------------------------


def test_grade_passes_and_restores_pristine_files(tmp_path, make_task):
    directory = make_task(
        task_json={
            "grade": {
                "command": [
                    "python3",
                    "-c",
                    "import pathlib,sys; sys.exit(0 if pathlib.Path('check.txt').read_text() == 'pristine' else 1)",
                ],
                "copy": [{"from": "grader/check.txt", "to": "check.txt"}],
            }
        }
    )
    (directory / "grader").mkdir()
    (directory / "grader" / "check.txt").write_text("pristine")
    task = c.load_task(str(directory))

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "check.txt").write_text("tampered")

    result = c.grade(task, workspace)
    assert result["passed"] is True
    assert result["exit_code"] == 0
    assert (workspace / "check.txt").read_text() == "pristine"


def test_grade_reports_failure(tmp_path, make_task):
    directory = make_task(task_json={"grade": {"command": ["python3", "-c", "import sys; sys.exit(3)"], "copy": []}})
    task = c.load_task(str(directory))

    result = c.grade(task, tmp_path)
    assert result["passed"] is False
    assert result["exit_code"] == 3


def test_grade_timeout_is_a_failure(tmp_path, make_task):
    directory = make_task(
        task_json={"grade": {"command": ["sleep", "30"], "timeout_seconds": 0.3, "copy": []}}
    )
    task = c.load_task(str(directory))

    result = c.grade(task, tmp_path)
    assert result["passed"] is False
    assert "timed out" in result["stderr"]


def test_grade_supports_shell_strings(tmp_path, make_task):
    directory = make_task(task_json={"grade": {"command": "true", "copy": []}})
    task = c.load_task(str(directory))
    assert c.grade(task, tmp_path)["passed"] is True


def test_grade_absent_returns_none(make_task):
    task = c.load_task(str(make_task()))
    assert c.grade(task, Path("/tmp")) is None


# --------------------------------------------------------------------------
# run discovery
# --------------------------------------------------------------------------


def test_find_run_latest_and_named(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "RUNS_DIR", tmp_path)
    (tmp_path / "20260101-a").mkdir()
    (tmp_path / "20260102-b").mkdir()

    assert c.find_run(None).name == "20260102-b"
    assert c.find_run("20260101-a").name == "20260101-a"

    with pytest.raises(SystemExit):
        c.find_run("nope")


def test_find_run_without_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "RUNS_DIR", tmp_path)
    with pytest.raises(SystemExit):
        c.find_run(None)


# --------------------------------------------------------------------------
# catalog plumbing and defensive branches
# --------------------------------------------------------------------------


def test_fetch_models_parses_data_envelope(monkeypatch):
    monkeypatch.setattr(
        c,
        "call",
        lambda *a, **k: subprocess.CompletedProcess(
            [], 0, stdout=json.dumps({"data": [{"id": "x"}]}), stderr=""
        ),
    )
    assert c.fetch_models() == [{"id": "x"}]


def test_fetch_models_accepts_a_bare_list(monkeypatch):
    monkeypatch.setattr(
        c,
        "call",
        lambda *a, **k: subprocess.CompletedProcess([], 0, stdout=json.dumps([{"id": "y"}]), stderr=""),
    )
    assert c.fetch_models() == [{"id": "y"}]


def test_fetch_models_raises_on_bad_exit(monkeypatch):
    monkeypatch.setattr(
        c,
        "call",
        lambda *a, **k: subprocess.CompletedProcess([], 2, stdout="", stderr="service down"),
    )
    with pytest.raises(SystemExit):
        c.fetch_models()


def test_fetch_models_raises_on_bad_shape(monkeypatch):
    monkeypatch.setattr(
        c,
        "call",
        lambda *a, **k: subprocess.CompletedProcess([], 0, stdout=json.dumps({"data": {"no": 1}}), stderr=""),
    )
    with pytest.raises(SystemExit):
        c.fetch_models()


def test_fetch_mcp_names(monkeypatch):
    monkeypatch.setattr(
        c,
        "call",
        lambda *a, **k: subprocess.CompletedProcess(
            [], 0, stdout=json.dumps({"data": [{"name": "browse"}, {"name": "musescore"}, {}]}), stderr=""
        ),
    )
    assert c.fetch_mcp_names() == ["browse", "musescore"]


def test_fetch_mcp_names_swallows_errors(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("no service")

    monkeypatch.setattr(c, "call", boom)
    assert c.fetch_mcp_names() == []


def test_pick_variant_with_unknown_variant_ids():
    model = {"variants": [{"id": "weird"}, {"id": "other"}]}
    assert c.pick_variant(model, "high") == "other"


def test_explain_patterns_reports_a_missing_model():
    diagnostics = {
        "catalog": ["opencode/beam-free"],
        "rejected": {},
    }
    warnings = c.explain_patterns(["flint"], [], diagnostics)

    assert len(warnings) == 1
    assert "not in this catalog" in warnings[0]


def test_explain_patterns_reports_why_a_model_was_excluded():
    diagnostics = {
        "catalog": ["opencode/beam-free", "opencode/flint-40b-free"],
        "rejected": {"opencode/flint-40b-free": "paid"},
    }
    warnings = c.explain_patterns(["flint"], [], diagnostics)

    assert len(warnings) == 1
    assert "excluded: paid" in warnings[0]


def test_explain_patterns_is_quiet_for_selected_models(make_model):
    model = make_model()
    diagnostics = {"catalog": [c.display_name(model)], "rejected": {}}

    assert c.explain_patterns(["deepseek"], [model], diagnostics) == []


def test_explain_patterns_without_diagnostics():
    assert c.explain_patterns(["anything"], [], {}) == []


def test_write_bench_config_recovers_from_invalid_json(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "fetch_mcp_names", lambda: [])
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "opencode.json").write_text("{not json")

    c.write_bench_config(workspace, {"allow_external": False})

    config = json.loads((workspace / "opencode.json").read_text())
    assert config["permissions"][0]["action"] == "external_directory"


def test_init_git_swallows_git_failure(tmp_path, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("no git here")

    monkeypatch.setattr(c, "call", boom)
    c.init_git(tmp_path)
    assert not (tmp_path / ".git").exists()


def test_changed_files_returns_empty_on_git_error(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()

    def boom(*args, **kwargs):
        raise RuntimeError("git failed")

    monkeypatch.setattr(c, "call", boom)
    assert c.changed_files(tmp_path) == []


def test_parse_session_id_skips_blank_lines(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text("\n\n  \n{\"sessionID\":\"ses_9\"}\n")
    assert c.parse_session_id(events) == "ses_9"


def test_grade_accepts_string_copy_entries(tmp_path, make_task):
    directory = make_task(task_json={"grade": {"command": ["true"], "copy": ["grader/check.txt"]}})
    (directory / "grader").mkdir()
    (directory / "grader" / "check.txt").write_text("pristine")
    task = c.load_task(str(directory))

    workspace = tmp_path / "ws"
    workspace.mkdir()

    assert c.grade(task, workspace)["passed"] is True
    assert (workspace / "grader" / "check.txt").read_text() == "pristine"


def test_grade_restores_a_directory_copy(tmp_path, make_task):
    directory = make_task(
        task_json={"grade": {"command": ["true"], "copy": [{"from": "grader/tests", "to": "tests"}]}}
    )
    (directory / "grader" / "tests").mkdir(parents=True)
    (directory / "grader" / "tests" / "t.py").write_text("ok")
    task = c.load_task(str(directory))

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "tests").mkdir()
    (workspace / "tests" / "old.py").write_text("tampered")

    assert c.grade(task, workspace)["passed"] is True
    assert (workspace / "tests" / "t.py").read_text() == "ok"
    assert not (workspace / "tests" / "old.py").exists()
