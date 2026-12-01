"""Tests for bench/api.py — the server-side backend."""

from __future__ import annotations

import json
import subprocess

import pytest

import api


def completed(args, code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(args, code, stdout=stdout, stderr=stderr)


def test_api_builds_the_request_and_decodes_the_body(monkeypatch):
    seen = {}

    def fake_run(args, timeout=None):
        seen.update(args=args, timeout=timeout)
        return completed(args, stdout=json.dumps({"data": {"id": "ses_1"}}))

    monkeypatch.setattr(api, "_run", fake_run)

    payload = api.api(
        "post",
        "/api/session/ses_1/prompt",
        {"text": "hi"},
        params={"order": "asc"},
        timeout=42,
    )

    assert payload == {"data": {"id": "ses_1"}}
    assert seen["args"][:4] == [api.c.bench_bin(), "api", "post", "/api/session/ses_1/prompt"]
    assert "--data" in seen["args"]
    assert json.loads(seen["args"][seen["args"].index("--data") + 1]) == {"text": "hi"}
    assert seen["args"][seen["args"].index("--param") + 1] == "order=asc"
    assert seen["timeout"] == 42


def test_api_turns_a_failed_call_into_an_error(monkeypatch):
    monkeypatch.setattr(
        api, "_run", lambda *a, **k: completed([], 1, stderr="session not found")
    )

    with pytest.raises(api.ApiError, match="session not found"):
        api.export("ses_missing")


def test_api_rejects_non_json(monkeypatch):
    monkeypatch.setattr(api, "_run", lambda *a, **k: completed([], 0, stdout="<html>"))

    with pytest.raises(api.ApiError, match="non-JSON"):
        api.info("ses_1")


def test_create_session_sends_location_model_and_auto_permissions(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout=None):
        calls.append(args)
        if args[2] == "post":
            return completed(
                args,
                stdout=json.dumps({"data": {"id": "ses_new"}}),
            )
        return completed(args, stdout="")

    monkeypatch.setattr(api, "_run", fake_run)

    session = api.create_session(
        tmp_path,
        "title",
        "build",
        {"providerID": "opencode", "id": "model", "variants": []},
        "high",
    )

    assert session == {"id": "ses_new"}
    create = calls[0]
    body = json.loads(create[create.index("--data") + 1])
    assert body["location"] == {"directory": str(tmp_path)}
    assert body["model"] == {
        "providerID": "opencode",
        "id": "model",
        "variant": "high",
    }
    assert body["agent"] == "build"
    assert body["permissions"] == [{"action": "*", "resource": "*", "effect": "allow"}]

    archive = calls[1]
    assert archive[2] == "patch"
    assert archive[3] == "/api/session/ses_new"
    assert json.loads(archive[archive.index("--data") + 1]) == {"archived": True}


def test_wait_interrupts_when_the_timeout_expires(monkeypatch):
    calls = []

    def slow(args, timeout=None):
        calls.append(args)
        if "wait" in args[3]:
            raise subprocess.TimeoutExpired(args, timeout)
        return completed(args, stdout=json.dumps({"interrupted": True}))

    monkeypatch.setattr(api, "_run", slow)

    assert api.wait("ses_1", 30) is True
    assert any("interrupt" in call[3] for call in calls)


def test_wait_returns_false_when_the_agent_goes_idle(monkeypatch):
    monkeypatch.setattr(api, "_run", lambda *a, **k: completed([], stdout=""))

    assert api.wait("ses_1", 30) is False


def test_export_unwraps_the_session_payload(monkeypatch):
    payload = {"info": {"id": "ses_1"}, "messages": []}
    monkeypatch.setattr(
        api, "_run", lambda *a, **k: completed([], stdout=json.dumps({"data": payload}))
    )

    assert api.export("ses_1") == payload


def test_export_tree_reads_children_from_the_database(monkeypatch):
    monkeypatch.setattr(
        api.sessiondb, "child_index", lambda: {"ses_root": ["ses_kid"]}
    )
    monkeypatch.setattr(
        api, "export", lambda sid: {"info": {"id": sid}, "messages": []}
    )

    tree = api.export_tree("ses_root")

    assert tree["info"]["id"] == "ses_root"
    assert [child["info"]["id"] for child in tree["children"]] == ["ses_kid"]


def test_export_tree_records_an_unreadable_child(monkeypatch):
    monkeypatch.setattr(
        api.sessiondb, "child_index", lambda: {"ses_root": ["ses_kid"]}
    )

    def fake_export(sid):
        if sid == "ses_kid":
            raise api.ApiError("gone")
        return {"info": {"id": sid}, "messages": []}

    monkeypatch.setattr(api, "export", fake_export)

    tree = api.export_tree("ses_root")

    assert tree["children"][0]["error"] == "gone"
