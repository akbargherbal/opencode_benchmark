"""Tests for bench/report.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import report as rp


def export_payload(outcome="succeeded", cost=0.0):
    return {
        "info": {
            "id": "ses_1",
            "cost": cost,
            "tokens": {"input": 100, "output": 20, "reasoning": 5, "cache": {"read": 10}},
            "outcome": outcome,
            "time": {"created": 1000, "updated": 5000},
        },
        "messages": [
            {"type": "user", "text": "hi", "time": {"created": 1000}},
            {
                "type": "assistant",
                "time": {"created": 1100, "firstToken": 1500},
                "content": [
                    {"type": "reasoning", "text": "thinking"},
                    {"type": "tool", "name": "read", "state": {"status": "completed"}},
                ],
            },
            {
                "type": "assistant",
                "time": {"created": 2000},
                "content": [
                    {"type": "tool", "name": "shell", "state": {"status": "error"}},
                    {"type": "text", "text": "done"},
                ],
            },
            {"type": "idle", "outcome": "succeeded"},
        ],
    }


def result_payload(model="opencode/deepseek--high", passed=True):
    return {
        "model": model,
        "variant": "high",
        "session_id": "ses_1",
        "exit_code": 0,
        "duration_s": 9.9,
        "timed_out": False,
        "workspace": "/tmp/ws",
        "events": "",
        "stderr": "",
        "title": "t",
        "spec": "x",
        "started_at": "2026-01-01T00:00:00+00:00",
        "grade": {"passed": passed, "exit_code": 0, "stdout": "", "stderr": ""},
        "files_changed": ["a.txt"],
    }


def test_summarise_reads_metrics_from_the_session():
    row = rp.summarise(export_payload(), result_payload())

    assert row["model"] == "opencode/deepseek--high"
    assert row["grade"] == "PASS"
    assert row["outcome"] == "succeeded"
    assert row["duration_s"] == 4.0
    assert row["ttft_s"] == 0.5
    assert row["steps"] == 2
    assert row["tools"] == 2
    assert row["tool_failures"] == 1
    assert row["tokens_in"] == 100
    assert row["tokens_out"] == 20
    assert row["cost_usd"] == 0.0
    assert row["files_changed"] == 1


@pytest.mark.parametrize("passed,expected", [(True, "PASS"), (False, "FAIL")])
def test_summarise_grade_labels(passed, expected):
    assert rp.summarise(export_payload(), result_payload(passed=passed))["grade"] == expected


def test_summarise_without_grade_uses_dash():
    result = result_payload()
    result["grade"] = None
    assert rp.summarise(export_payload(), result)["grade"] == "-"


def test_summarise_without_export_falls_back_to_result():
    result = result_payload()
    result["timed_out"] = True
    row = rp.summarise(None, result)

    assert row["outcome"] == "timeout"
    assert row["duration_s"] == 9.9
    assert row["ttft_s"] is None
    assert row["tokens_in"] == 0


def test_render_table_includes_rows_and_handles_missing_values():
    rows = [
        rp.summarise(export_payload(), result_payload()),
        rp.summarise(None, result_payload(model="opencode/slow--max", passed=False)),
    ]
    table = rp.render_table(rows)

    assert "model" in table
    assert "PASS" in table and "FAIL" in table
    assert "opencode/deepseek--high" in table
    assert table.count("\n") == 3  # header, rule, two rows


def test_render_transcript():
    text = rp.render_transcript(export_payload())

    assert "## user" in text
    assert "hi" in text
    assert "### tool · shell · error" in text
    assert "done" in text


def test_summarise_includes_subagents_and_compaction():
    payload = export_payload()
    payload["messages"].append(
        {"type": "compaction", "reason": "auto", "status": "completed", "summary": "so far"}
    )
    payload["children"] = [
        {
            "info": {
                "id": "ses_kid",
                "cost": 0.25,
                "tokens": {"input": 50, "output": 10},
                "time": {"created": 3000, "updated": 4000},
            },
            "messages": [
                {
                    "type": "assistant",
                    "content": [{"type": "tool", "name": "read", "state": {"status": "completed"}}],
                }
            ],
            "children": [],
        }
    ]

    row = rp.summarise(payload, result_payload())

    assert row["sessions"] == 2
    assert row["compactions"] == 1
    assert row["steps"] == 3
    assert row["tools"] == 3
    assert row["tokens_in"] == 150
    assert row["tokens_out"] == 30
    assert row["cost_usd"] == 0.25


def build_run(tmp_path, passed=True, write_export=True):
    run = tmp_path / "runs" / "20260101-120000-demo"
    subject = run / "opencode-model--high"
    (subject / "workspace").mkdir(parents=True)
    (subject / "result.json").write_text(json.dumps(result_payload(passed=passed)))
    if write_export:
        (subject / "export.json").write_text(json.dumps(export_payload()))
    return run


def test_main_writes_report_files(tmp_path, capsys):
    run = build_run(tmp_path)

    assert rp.main([str(run)]) == 0

    assert (run / "report.md").exists()
    assert (run / "report.json").exists()
    assert (run / "report.csv").exists()
    assert "1/1 passed" in capsys.readouterr().out

    rows = json.loads((run / "report.json").read_text())
    assert rows[0]["grade"] == "PASS"

    csv_text = (run / "report.csv").read_text()
    assert csv_text.splitlines()[0].startswith("model,variant,grade")


def test_main_no_export_uses_result_only(tmp_path, capsys):
    run = build_run(tmp_path, write_export=False)

    assert rp.main([str(run), "--no-export"]) == 0
    assert "PASS" in capsys.readouterr().out


def test_main_transcript_for_matching_model(tmp_path, capsys):
    run = build_run(tmp_path)

    assert rp.main([str(run), "--transcript", "opencode-model"]) == 0
    assert "done" in capsys.readouterr().out


def test_main_transcript_for_unknown_model(tmp_path, capsys):
    run = build_run(tmp_path)

    assert rp.main([str(run), "--transcript", "nope"]) == 1
    assert "no model matching" in capsys.readouterr().err


def test_main_without_results(tmp_path, capsys):
    run = tmp_path / "runs" / "empty"
    (run / "not-a-subject").mkdir(parents=True)

    assert rp.main([str(run)]) == 1
    assert "no results" in capsys.readouterr().err


def test_main_handles_missing_export(tmp_path, monkeypatch, capsys):
    run = build_run(tmp_path, write_export=False)
    monkeypatch.setattr(rp, "fetch_export", lambda *a: None)

    assert rp.main([str(run)]) == 0
    assert "?" in capsys.readouterr().out


def test_main_caches_a_fetched_export(tmp_path, monkeypatch):
    run = build_run(tmp_path, write_export=False)
    monkeypatch.setattr(rp, "fetch_export", lambda session_id: export_payload())

    assert rp.main([str(run)]) == 0

    subject = next(p for p in run.iterdir() if p.is_dir())
    assert (subject / "export.json").exists()
    assert json.loads((subject / "export.json").read_text())["info"]["id"] == "ses_1"


def test_transcript_without_an_export_errors(tmp_path, capsys):
    run = build_run(tmp_path, write_export=False)

    assert rp.main([str(run), "--no-export", "--transcript", "opencode-model"]) == 1
    assert "no export available" in capsys.readouterr().err
