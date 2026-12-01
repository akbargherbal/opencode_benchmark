"""Tests for bench/sessiondb.py — reading chats out of OpenCode's database."""

from __future__ import annotations

import json
import sqlite3

import pytest

import sessiondb


SCHEMA = """
create table session_v2 (
  id text primary key, project_id text, parent_id text, title text,
  directory text, agent text, model text, cost real, tokens_input integer,
  tokens_output integer, tokens_reasoning integer, tokens_cache_read integer,
  tokens_cache_write integer, time_created integer, time_updated integer,
  time_archived integer, idle_outcome text
);
create table session_message (
  id text primary key, session_id text, type text, seq integer,
  time_created integer, time_updated integer, data text
);
create table session_part (
  message_id text, session_id text, ordinal integer, type text, call_id text,
  time_created integer, time_updated integer, data text,
  primary key (message_id, ordinal)
);
create table message (
  id text primary key, session_id text, time_created integer,
  time_updated integer, data text
);
create table part (
  id text primary key, message_id text, session_id text, time_created integer,
  time_updated integer, data text
);
"""


def make_db(tmp_path):
    path = tmp_path / "opencode.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.execute(
        "insert into session_v2 values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "ses_new", "proj", None, "fix the bug",
            "/tmp/ws", "build",
            json.dumps({"providerID": "opencode", "id": "model", "variant": "high"}),
            0.0, 100, 20, 5, 10, 0,
            1000, 2000, None, "succeeded",
        ),
    )
    conn.execute(
        "insert into session_message values (?,?,?,?,?,?,?)",
        ("msg_u", "ses_new", "user", 0, 1000, 1000,
         json.dumps({"time": {"created": 1000}, "text": "do it"})),
    )
    conn.execute(
        "insert into session_message values (?,?,?,?,?,?,?)",
        ("msg_a", "ses_new", "assistant", 1, 1100, 1200,
         json.dumps({
             "time": {"created": 1100, "firstToken": 1200, "completed": 2000},
             "tokens": {"input": 100, "output": 20},
         })),
    )
    parts = [
        (0, "reasoning", {"type": "reasoning", "text": "two bugs"}),
        (1, "text", {"type": "text", "text": "fixing"}),
        (2, "tool", {"type": "tool", "id": "call_1", "name": "read",
                     "state": {"status": "completed", "input": {"path": "a.py"},
                               "content": [{"type": "text", "text": "contents"}]},
                     "time": {"created": 1100, "ran": 1150, "completed": 1160}}),
    ]
    for ordinal, kind, data in parts:
        conn.execute(
            "insert into session_part values (?,?,?,?,?,?,?,?)",
            ("msg_a", "ses_new", ordinal, kind, None, 1100, 1100, json.dumps(data)),
        )
    conn.execute(
        "insert into session_message values (?,?,?,?,?,?,?)",
        ("msg_i", "ses_new", "idle", 2, 2000, 2000,
         json.dumps({"time": {"created": 2000}, "outcome": "succeeded"})),
    )

    conn.execute(
        "insert into session_v2 values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("ses_kid", "proj", "ses_new", "sub task", "/tmp/ws", "general", None,
         0.0, 7, 2, 0, 0, 0, 1500, 1800, None, "succeeded"),
    )
    conn.execute(
        "insert into session_message values (?,?,?,?,?,?,?)",
        ("msg_k", "ses_kid", "compaction", 0, 1600, 1600,
         json.dumps({"time": {"created": 1600}, "reason": "auto",
                     "status": "completed", "summary": "kept the goal"})),
    )
    conn.execute(
        "insert into session_message values (?,?,?,?,?,?,?)",
        ("msg_k2", "ses_kid", "assistant", 1, 1700, 1800,
         json.dumps({"time": {"created": 1700}})),
    )
    conn.execute(
        "insert into session_part values (?,?,?,?,?,?,?,?)",
        ("msg_k2", "ses_kid", 0, "text", None, 1700, 1700,
         json.dumps({"type": "text", "text": "kid says done"})),
    )

    # A migrated-away session: turns exist in both tables, parts only legacy.
    conn.execute(
        "insert into session_v2 values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("ses_old", "proj", None, "old session", "/tmp/old", "build", None,
         0.0, 3, 1, 0, 0, 0, 500, 900, None, "succeeded"),
    )
    conn.execute(
        "insert into session_message values (?,?,?,?,?,?,?)",
        ("msg_old", "ses_old", "assistant", 0, 500, 900,
         json.dumps({"time": {"created": 500}})),
    )
    conn.execute(
        "insert into message values (?,?,?,?,?)",
        ("msg_old", "ses_old", 500, 900, json.dumps({"role": "assistant"})),
    )
    conn.execute(
        "insert into part values (?,?,?,?,?,?)",
        ("prt_1", "msg_old", "ses_old", 600, 600,
         json.dumps({"type": "tool", "tool": "shell", "callID": "c1",
                     "state": {"status": "completed", "input": {"command": "ls"},
                               "output": "a.py"}})),
    )
    conn.commit()
    conn.close()
    return path


def test_load_normalises_the_new_tables(tmp_path):
    conn = sessiondb.connect(make_db(tmp_path))
    export = sessiondb.load(conn, "ses_new")

    assert export["info"]["title"] == "fix the bug"
    assert export["info"]["outcome"] == "succeeded"
    assert export["info"]["tokens"]["input"] == 100

    kinds = [m["type"] for m in export["messages"]]
    assert kinds == ["user", "assistant", "idle"]
    assert export["messages"][0]["text"] == "do it"

    content = export["messages"][1]["content"]
    assert [part["type"] for part in content] == ["reasoning", "text", "tool"]
    assert content[2]["name"] == "read"
    assert content[2]["state"]["status"] == "completed"


def test_load_falls_back_to_legacy_parts(tmp_path):
    conn = sessiondb.connect(make_db(tmp_path))
    export = sessiondb.load(conn, "ses_old")

    content = export["messages"][0]["content"]
    assert content[0]["type"] == "tool"
    assert content[0]["name"] == "shell"


def test_resolve_by_prefix_id_and_title(tmp_path):
    conn = sessiondb.connect(make_db(tmp_path))

    assert sessiondb.resolve(conn, "ses_new")["id"] == "ses_new"
    assert sessiondb.resolve(conn, "old sess")["id"] == "ses_old"
    assert sessiondb.resolve(conn, "ses_ol")["id"] == "ses_old"
    assert sessiondb.resolve(conn, "nothing like it") is None


def test_render_shows_reasoning_and_tool_output(tmp_path):
    conn = sessiondb.connect(make_db(tmp_path))
    text = sessiondb.render(sessiondb.load(conn, "ses_new"))

    assert "# fix the bug" in text
    assert "> two bugs" in text
    assert "### tool · read · completed" in text
    assert "contents" in text


def test_list_sessions_filters_by_directory(tmp_path):
    conn = sessiondb.connect(make_db(tmp_path))

    assert [s["id"] for s in sessiondb.list_sessions(conn, "/tmp/ws")] == ["ses_kid", "ses_new"]
    assert len(sessiondb.list_sessions(conn)) == 3


def test_connect_rejects_a_missing_database(tmp_path):
    with pytest.raises(SystemExit):
        sessiondb.connect(tmp_path / "nope.db")


def test_load_tree_includes_subagents(tmp_path):
    conn = sessiondb.connect(make_db(tmp_path))
    tree = sessiondb.load_tree(conn, "ses_new")

    assert [child["info"]["id"] for child in tree["children"]] == ["ses_kid"]
    assert tree["children"][0]["messages"][0]["summary"] == "kept the goal"


def test_render_shows_subagents_and_compaction(tmp_path):
    conn = sessiondb.connect(make_db(tmp_path))
    text = sessiondb.render(sessiondb.load_tree(conn, "ses_new"))

    assert "## subagent sub task" in text
    assert "## context compacted · auto · completed" in text
    assert "kept the goal" in text


def test_child_index_maps_parents(tmp_path):
    assert sessiondb.child_index(make_db(tmp_path)) == {"ses_new": ["ses_kid"]}
