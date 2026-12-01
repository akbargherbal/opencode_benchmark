#!/usr/bin/env python3
"""Drive OpenCode through its server API.

The benchmark used to spawn ``opencode run``, scrape its JSON stdout and then
call ``opencode session export``.  That made the harness its own little client
with its own event format.  OpenCode is a client-server application: sessions,
messages and tool execution belong to the background service, and every client
(TUI, `run`, this harness) is supposed to talk to it over the API.

So this module is the backend:

    POST /api/session                            create the session
    POST /api/session/{id}/prompt                send the task
    POST /api/experimental/session/{id}/wait     block until the agent is idle
    POST /api/session/{id}/interrupt             stop a timed-out run
    GET  /api/experimental/session/{id}/export   the chat, exactly as the
                                                 server records it
    PATCH /api/session/{id}                      archive it

Every call goes through `opencode api`, which handles service discovery and
authentication the same way the TUI does.  No stdout scraping, no PWD tricks:
the workspace is part of the session, sent as `location.directory`.
"""

from __future__ import annotations

import json
import subprocess

import common as c
import sessiondb


class ApiError(RuntimeError):
    """The OpenCode server refused a request."""


def _run(args, timeout=None):
    return c.call(args, timeout=timeout)


def api(method: str, path: str, body=None, params=None, timeout=None) -> dict:
    """Call one server endpoint and return its decoded JSON (possibly empty)."""
    cmd = [c.bench_bin(), "api", method, path]
    if body is not None:
        cmd += ["--data", json.dumps(body)]
    for key, value in (params or {}).items():
        cmd += ["--param", f"{key}={value}"]

    proc = _run(cmd, timeout=timeout)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise ApiError(f"{method.upper()} {path} failed ({proc.returncode}): {detail[:800]}")
    text = (proc.stdout or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ApiError(f"{method.upper()} {path} returned non-JSON: {text[:400]}") from exc


def create_session(
    directory,
    title: str,
    agent: str,
    model: dict,
    variant: str | None = None,
    permissions=None,
) -> dict:
    """Create a session in `directory`, archived like `opencode run --archived`."""
    reference = {
        "providerID": model["providerID"],
        "id": model["id"],
    }
    if variant:
        reference["variant"] = variant

    payload = {
        "title": title,
        "agent": agent,
        "model": reference,
        "location": {"directory": str(directory)},
        # What `--auto` does: append allow-all to the session ruleset.  A
        # configured `deny` still wins, so the workspace guard rails stay.
        "permissions": permissions
        if permissions is not None
        else [{"action": "*", "resource": "*", "effect": "allow"}],
    }
    session = api("post", "/api/session", payload)["data"]
    try:
        api("patch", f"/api/session/{session['id']}", {"archived": True})
    except ApiError:
        # Archiving is cosmetic; never lose a run because of it.
        pass
    return session


def prompt(session_id: str, text: str) -> dict:
    return api("post", f"/api/session/{session_id}/prompt", {"text": text})["data"]


def wait(session_id: str, timeout: float) -> bool:
    """Block until idle.  Returns True when the timeout fired."""
    try:
        api("post", f"/api/experimental/session/{session_id}/wait", timeout=timeout)
        return False
    except subprocess.TimeoutExpired:
        try:
            interrupt(session_id)
        except ApiError:
            pass
        return True


def interrupt(session_id: str) -> dict:
    return api("post", f"/api/session/{session_id}/interrupt")


def export(session_id: str) -> dict:
    """The session in the same shape `opencode session export` printed."""
    return api("get", f"/api/experimental/session/{session_id}/export")["data"]


def export_tree(session_id: str, _index=None, _seen=None) -> dict:
    """The session plus the subagent sessions it spawned, recursively.

    OpenCode exposes an export for one session, not the tree.  Child ids come
    from the database (`parent_id`); each child's chat still comes from the
    server, so the tree is assembled without inventing any content.
    """
    index = _index if _index is not None else sessiondb.child_index()
    seen = _seen if _seen is not None else set()
    seen.add(session_id)

    node = export(session_id)
    node["children"] = []
    for child_id in index.get(session_id, []):
        if child_id in seen:
            continue
        try:
            node["children"].append(export_tree(child_id, index, seen))
        except ApiError as exc:
            node["children"].append(
                {
                    "info": {"id": child_id, "title": "unreadable subagent"},
                    "messages": [],
                    "children": [],
                    "error": str(exc),
                }
            )
    return node


def info(session_id: str) -> dict:
    return api("get", f"/api/session/{session_id}")["data"]
