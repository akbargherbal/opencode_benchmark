#!/usr/bin/env python3
"""Read OpenCode chats straight out of its SQLite database.

    python bench/sessiondb.py                      # recent sessions
    python bench/sessiondb.py --here               # sessions in this directory
    python bench/sessiondb.py ses_abc123           # one transcript
    python bench/sessiondb.py --title fix-bug      # newest title match
    python bench/sessiondb.py --json ses_abc123    # export-shaped JSON
    python bench/sessiondb.py --follow ses_abc123  # watch it live

OpenCode keeps the conversation in ``~/.local/share/opencode/opencode.db``:

    session_v2       one row per session (title, directory, model, cost, tokens)
    session_message  one row per turn (user / assistant / idle), ordered by seq
    session_part     one row per part of a turn: text, reasoning, tool, ...

That is the record the TUI renders, so the reasoning and the complete tool
input/output are all here.  Older sessions were written before the v2 tables
existed; their turns are in ``message`` and their parts in ``part``.  Both
layouts are read, so every session in the database is visible.

The database is opened read-only.  Nothing here writes to OpenCode's store.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

DEFAULT_DB = Path(
    os.environ.get("OPENCODE_DB", "~/.local/share/opencode/opencode.db")
).expanduser()

# Tool output is the bulkiest thing in a transcript.  Cut the middle out so the
# head (what the tool was asked to do) and the tail (the verdict) both survive.
OUTPUT_LIMIT = 4000


# --------------------------------------------------------------------------
# opening the database
# --------------------------------------------------------------------------


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Open the OpenCode database read-only."""
    path = Path(path).expanduser() if path else DEFAULT_DB
    if not path.exists():
        raise SystemExit(f"no OpenCode database at {path}")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error as exc:  # pragma: no cover - defensive
        raise SystemExit(f"could not open {path}: {exc}") from exc
    conn.row_factory = sqlite3.Row
    return conn


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "select 1 from sqlite_master where type = 'table' and name = ?", (name,)
    ).fetchone()
    return row is not None


def _session_table(conn: sqlite3.Connection) -> str:
    return "session_v2" if _has_table(conn, "session_v2") else "session"


# --------------------------------------------------------------------------
# finding a session
# --------------------------------------------------------------------------


def list_sessions(
    conn: sqlite3.Connection,
    directory: str | None = None,
    limit: int = 20,
    include_archived: bool = True,
) -> list[dict]:
    table = _session_table(conn)
    where, args = [], []
    if directory:
        where.append("(directory = ? or directory like ?)")
        args += [str(directory), str(directory).rstrip("/") + "/%"]
    if not include_archived and "time_archived" in _columns(conn, table):
        where.append("time_archived is null")
    clause = (" where " + " and ".join(where)) if where else ""
    rows = conn.execute(
        f"select * from {table}{clause} order by time_created desc limit ?",
        (*args, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"pragma table_info({table})")}


def resolve(conn: sqlite3.Connection, ref: str) -> dict | None:
    """Find a session by id, id prefix, title substring or slug."""
    table = _session_table(conn)
    ref = ref.strip()
    if not ref:
        return None

    row = conn.execute(f"select * from {table} where id = ?", (ref,)).fetchone()
    if row:
        return dict(row)

    if ref.startswith("ses_"):
        row = conn.execute(
            f"select * from {table} where id like ? order by time_created desc limit 1",
            (ref + "%",),
        ).fetchone()
        if row:
            return dict(row)

    row = conn.execute(
        f"select * from {table} where instr(lower(title), lower(?)) > 0 "
        "order by time_created desc limit 1",
        (ref,),
    ).fetchone()
    if row:
        return dict(row)

    if "slug" in _columns(conn, table):
        row = conn.execute(
            f"select * from {table} where slug = ? order by time_created desc limit 1",
            (ref,),
        ).fetchone()
        if row:
            return dict(row)
    return None


def children(conn: sqlite3.Connection, session_id: str) -> list[dict]:
    table = _session_table(conn)
    rows = conn.execute(
        f"select * from {table} where parent_id = ? order by time_created",
        (session_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def child_index(path: str | Path | None = None) -> dict[str, list[str]]:
    """Map every parent session id to its child ids, newest last."""
    try:
        conn = connect(path)
    except SystemExit:
        return {}
    try:
        table = _session_table(conn)
        rows = conn.execute(
            f"select id, parent_id from {table} where parent_id is not null "
            "order by time_created"
        ).fetchall()
    finally:
        conn.close()
    index: dict[str, list[str]] = {}
    for row in rows:
        index.setdefault(row["parent_id"], []).append(row["id"])
    return index


# --------------------------------------------------------------------------
# loading a chat
# --------------------------------------------------------------------------


def _json(text: str | None) -> dict:
    if not text:
        return {}
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _load_parts(conn: sqlite3.Connection, session_id: str) -> dict[str, list[dict]]:
    """Parts keyed by message id.

    Newer writes land in ``session_part``; sessions that have not been migrated
    only have rows in ``part``.  Mixing is possible, so a message falls back to
    the legacy rows whenever the new table has nothing for it.
    """
    grouped: dict[str, list[dict]] = {}
    if _has_table(conn, "session_part"):
        rows = conn.execute(
            "select message_id, ordinal, data from session_part "
            "where session_id = ? order by message_id, ordinal",
            (session_id,),
        ).fetchall()
        for row in rows:
            part = _json(row["data"])
            if part:
                grouped.setdefault(row["message_id"], []).append(part)

    if _has_table(conn, "part"):
        legacy = conn.execute(
            "select message_id, data from part where session_id = ? "
            "order by message_id, time_created, id",
            (session_id,),
        ).fetchall()
        for row in legacy:
            if row["message_id"] in grouped:
                continue
            part = _json(row["data"])
            if part:
                grouped.setdefault(row["message_id"], []).append(part)

    return {message_id: _normalise_parts(parts) for message_id, parts in grouped.items()}


def _normalise_parts(parts: list[dict]) -> list[dict]:
    """Give legacy and current part rows one shape."""
    out = []
    for part in parts:
        kind = part.get("type")
        if kind == "tool":
            state = part.get("state") or {}
            out.append(
                {
                    **part,
                    "type": "tool",
                    "name": part.get("name") or part.get("tool") or "tool",
                    "state": state,
                    "id": part.get("id") or part.get("callID"),
                }
            )
        elif kind in ("text", "reasoning"):
            out.append({**part, "type": kind, "text": part.get("text") or ""})
        else:
            out.append(part)
    return out


def _load_new_messages(conn: sqlite3.Connection, session_id: str) -> list[dict]:
    rows = conn.execute(
        "select id, type, seq, data from session_message "
        "where session_id = ? order by seq",
        (session_id,),
    ).fetchall()
    messages = []
    for row in rows:
        data = _json(row["data"])
        kind = row["type"]
        if kind not in ("user", "assistant", "idle", "compaction"):
            continue
        message = {"id": row["id"], "type": kind, **data}
        message["type"] = kind
        messages.append(message)
    return messages


def _load_legacy_messages(conn: sqlite3.Connection, session_id: str) -> list[dict]:
    rows = conn.execute(
        "select id, data from message where session_id = ? order by time_created, id",
        (session_id,),
    ).fetchall()
    messages = []
    for row in rows:
        data = _json(row["data"])
        role = data.get("role")
        if role not in ("user", "assistant"):
            continue
        messages.append({"id": row["id"], "type": role, **data})
    return messages


def load(conn: sqlite3.Connection, session_id: str) -> dict:
    """Return one session in the shape `opencode session export` used."""
    table = _session_table(conn)
    row = conn.execute(f"select * from {table} where id = ?", (session_id,)).fetchone()
    if row is None:
        raise LookupError(f"no session {session_id}")

    session = dict(row)
    parts = _load_parts(conn, session_id)

    messages = _load_new_messages(conn, session_id) if _has_table(conn, "session_message") else []
    if not messages:
        messages = _load_legacy_messages(conn, session_id)

    outcome = session.get("idle_outcome")
    rendered = []
    for message in messages:
        mid = message["id"]
        content = parts.get(mid, [])
        kind = message["type"]
        if kind == "user":
            text = message.get("text")
            if not text:
                text = "\n".join(
                    p.get("text", "") for p in content if p.get("type") == "text"
                )
            rendered.append(
                {
                    "id": mid,
                    "type": "user",
                    "time": message.get("time") or {},
                    "text": text or "",
                    "files": message.get("files") or [],
                }
            )
        elif kind == "assistant":
            rendered.append({**message, "id": mid, "type": "assistant", "content": content})
        elif kind == "idle":
            outcome = message.get("outcome") or outcome
            rendered.append(
                {"id": mid, "type": "idle", "time": message.get("time") or {},
                 "outcome": outcome}
            )
        elif kind == "compaction":
            rendered.append({**message, "id": mid, "type": "compaction", "content": content})

    created = session.get("time_created")
    updated = session.get("time_updated") or created
    info = {
        "id": session["id"],
        "projectID": session.get("project_id"),
        "title": session.get("title") or "",
        "agent": session.get("agent"),
        "model": _json(session.get("model")) or None,
        "cost": session.get("cost") or 0.0,
        "tokens": {
            "input": session.get("tokens_input") or 0,
            "output": session.get("tokens_output") or 0,
            "reasoning": session.get("tokens_reasoning") or 0,
            "cache": {
                "read": session.get("tokens_cache_read") or 0,
                "write": session.get("tokens_cache_write") or 0,
            },
        },
        "outcome": outcome,
        "time": {
            "created": created,
            "updated": updated,
            "archived": session.get("time_archived"),
        },
        "location": {"directory": session.get("directory")},
    }
    if session.get("parent_id"):
        info["parentID"] = session["parent_id"]
    return {"info": info, "messages": rendered}


def load_tree(conn: sqlite3.Connection, session_id: str, _seen=None) -> dict:
    """One session plus the subagent sessions it spawned, recursively."""
    seen = _seen if _seen is not None else set()
    seen.add(session_id)
    export = load(conn, session_id)
    export["children"] = [
        load_tree(conn, child["id"], seen)
        for child in children(conn, session_id)
        if child["id"] not in seen
    ]
    return export


def load_session(session_id: str, path: str | Path | None = None) -> dict | None:
    """Load one session by id from the database, or None if it is not there."""
    try:
        conn = connect(path)
    except SystemExit:
        return None
    try:
        return load(conn, session_id)
    except LookupError:
        return None
    finally:
        conn.close()


def load_session_tree(session_id: str, path: str | Path | None = None) -> dict | None:
    """Load a session and its subagent sessions from the database."""
    try:
        conn = connect(path)
    except SystemExit:
        return None
    try:
        return load_tree(conn, session_id)
    except LookupError:
        return None
    finally:
        conn.close()


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------


def _ms(value) -> float:
    return (value or 0) / 1000.0


def _when(ms: int | None) -> str:
    if not ms:
        return "?"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ms / 1000))


def _duration(message: dict) -> str:
    timing = message.get("time") or {}
    start = timing.get("created")
    end = timing.get("completed") or timing.get("streamed")
    if not start or not end or end < start:
        return ""
    return f"{_ms(end - start):.1f}s"


def _tokens(message: dict) -> str:
    tokens = message.get("tokens") or {}
    if not tokens:
        return ""
    return f"{tokens.get('input', 0)} in / {tokens.get('output', 0)} out"


def _tool_output(part: dict) -> str:
    state = part.get("state") or {}
    content = state.get("content")
    chunks = []
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text":
                    chunks.append(item.get("text") or "")
                elif item.get("type") == "file":
                    chunks.append(f"[file {item.get('filename') or item.get('path') or '?'}]")
    if chunks:
        return "\n".join(chunks).strip()

    output = state.get("output")
    if isinstance(output, str):
        return output.strip()
    if isinstance(output, (dict, list)):
        return json.dumps(output, indent=2)
    return ""


def _tool_input(part: dict) -> str:
    state = part.get("state") or {}
    value = state.get("input")
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, indent=2)


def _tool_time(part: dict) -> str:
    state = part.get("state") or {}
    timing = state.get("time") or part.get("time") or {}
    start = timing.get("start") or timing.get("created")
    end = timing.get("end") or timing.get("completed") or timing.get("ran")
    if not start or not end or end < start:
        return ""
    return f"{_ms(end - start):.2f}s"


def _clip(text: str, limit: int | None) -> str:
    if not limit or len(text) <= limit:
        return text
    half = limit // 2
    return (
        text[:half]
        + f"\n... [{len(text) - limit} chars omitted] ...\n"
        + text[-half:]
    )


def _indent(text: str, prefix: str = "  ") -> str:
    return "\n".join(prefix + line if line.strip() else prefix.rstrip() for line in text.splitlines())


def _render_tool(part: dict, limit: int | None) -> str:
    state = part.get("state") or {}
    status = state.get("status") or "?"
    took = _tool_time(part)
    head = f"### tool · {part.get('name')} · {status}"
    if took:
        head += f" · {took}"

    lines = [head]
    tool_input = _tool_input(part)
    if tool_input:
        if isinstance(state.get("input"), dict) and set(state["input"]) >= {"command"}:
            lines.append(f"\n```sh\n{state['input'].get('command')}\n```")
        else:
            lines.append(f"\n```json\n{_clip(tool_input, limit)}\n```")

    output = _tool_output(part)
    if output:
        lines.append(f"\n```text\n{_clip(output, limit)}\n```")
    error = state.get("error")
    if error:
        lines.append(f"\n```text\n{_clip(str(error), limit)}\n```")
    return "\n".join(lines)


def _render_compaction(message: dict, limit: int | None) -> str:
    head = "## context compacted"
    details = " · ".join(
        bit for bit in (message.get("reason"), message.get("status")) if bit
    )
    if details:
        head += f" · {details}"
    summary = message.get("summary") or ""
    if not summary:
        return head
    return head + "\n\n" + _indent(_clip(summary, limit), "> ")


def render(export: dict, full: bool = False, limit: int | None = OUTPUT_LIMIT) -> str:
    """Render one session as a readable chat."""
    info = export.get("info") or {}
    messages = export.get("messages") or []
    limit = None if full else limit

    model = info.get("model") or {}
    model_name = "/".join(
        bit for bit in (model.get("providerID"), model.get("id")) if bit
    ) or "unknown model"
    if model.get("variant"):
        model_name += f"#{model['variant']}"

    tokens = info.get("tokens") or {}
    timing = info.get("time") or {}
    headline = [
        f"# {info.get('title') or 'untitled'}",
        "",
        f"`{info.get('id')}`  ",
        f"{_when(timing.get('created'))} · {model_name} · "
        f"{info.get('outcome') or '?'} · "
        f"{tokens.get('input', 0)} in / {tokens.get('output', 0)} out",
    ]
    if info.get("location", {}).get("directory"):
        headline.append(f"\ndirectory: `{info['location']['directory']}`")

    chunks = ["\n".join(headline)]
    step = 0
    for message in messages:
        kind = message.get("type")
        if kind == "user":
            chunks.append(f"## user · {_when((message.get('time') or {}).get('created'))}\n\n"
                          f"{message.get('text', '')}")
        elif kind == "assistant":
            step += 1
            meta = " · ".join(
                bit for bit in (_duration(message), _tokens(message)) if bit
            )
            body = [f"## step {step}" + (f" · {meta}" if meta else "")]
            for part in message.get("content") or []:
                ptype = part.get("type")
                if ptype == "reasoning":
                    text = _clip(part.get("text", ""), limit)
                    body.append(_indent(text, "> "))
                elif ptype == "text":
                    body.append(_clip(part.get("text", ""), limit))
                elif ptype == "tool":
                    body.append(_render_tool(part, limit))
                elif ptype == "compaction":
                    body.append("_[context compacted]_")
            chunks.append("\n\n".join(b for b in body if b))
        elif kind == "idle":
            chunks.append(f"## idle · {message.get('outcome') or '?'}")
        elif kind == "compaction":
            chunks.append(_render_compaction(message, limit))

    for child in export.get("children") or []:
        text = render(child, full=full, limit=limit)
        first, _, rest = text.partition("\n")
        chunks.append("---\n\n## subagent" + first[1:] + "\n" + rest.rstrip())

    return "\n\n".join(chunks) + "\n"


def summarise_text(conn: sqlite3.Connection, sessions: list[dict]) -> str:
    lines = [f"{'when':16}  {'session':34}  title"]
    for session in sessions:
        title = (session.get("title") or "").replace("\n", " ")[:70]
        directory = session.get("directory") or ""
        if len(directory) > 40:
            directory = "…" + directory[-39:]
        lines.append(
            f"{_when(session.get('time_created')):16}  {session['id']:34}  {title}"
        )
    return "\n".join(lines)


# --------------------------------------------------------------------------
# following a live session
# --------------------------------------------------------------------------


def follow(conn: sqlite3.Connection, session_id: str, interval: float = 1.0,
           limit: int | None = OUTPUT_LIMIT) -> None:
    """Print parts as they appear while a session is running."""
    seen: dict[tuple[str, int], str] = {}
    completed: set[tuple[str, int]] = set()
    printed: set[str] = set()

    while True:
        try:
            export = load(conn, session_id)
        except LookupError:
            time.sleep(interval)
            continue

        session = export["info"]
        if session_id not in printed:
            print(f"# {session.get('title') or session_id}", flush=True)
            print(f"`{session_id}` · watching\n", flush=True)
            printed.add(session_id)

        for message in export["messages"]:
            mid = message.get("id")
            if message.get("type") == "user" and (mid, -1) not in seen:
                seen[(mid, -1)] = "user"
                print(f"\n## user\n\n{message.get('text', '')}", flush=True)
            for index, part in enumerate(message.get("content") or []):
                key = (mid, index)
                ptype = part.get("type")
                if ptype in ("text", "reasoning"):
                    text = part.get("text") or ""
                    previous = seen.get(key, "")
                    if text != previous and text.startswith(previous):
                        delta = text[len(previous):]
                    elif text != previous:
                        delta = "\n" + text
                    else:
                        delta = ""
                    if delta:
                        if key not in seen:
                            print("\n> " if ptype == "reasoning" else "\n", end="", flush=True)
                        print(delta, end="", flush=True)
                    seen[key] = text
                elif ptype == "tool" and key not in completed:
                    state = part.get("state") or {}
                    if state.get("status") in ("completed", "error"):
                        completed.add(key)
                        print("\n\n" + _render_tool(part, limit), flush=True)
        time.sleep(interval)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Look at OpenCode chats in its database.")
    parser.add_argument("session", nargs="?", help="session id, prefix, or title substring")
    parser.add_argument("--db", help="database path (default: ~/.local/share/opencode/opencode.db)")
    parser.add_argument("--list", action="store_true", help="list recent sessions (default)")
    parser.add_argument("--here", action="store_true", help="only sessions in this directory")
    parser.add_argument("--title", metavar="TEXT", help="newest session whose title contains TEXT")
    parser.add_argument("--limit", type=int, default=20, help="how many sessions to list")
    parser.add_argument("--json", action="store_true", help="print the export-shaped JSON")
    parser.add_argument("--follow", action="store_true", help="watch a running session")
    parser.add_argument("--full", action="store_true", help="do not truncate long tool output")
    parser.add_argument("--archived", action="store_true", help="include archived sessions in listings")
    args = parser.parse_args(argv)

    conn = connect(args.db)
    ref = args.title or args.session

    if args.follow:
        if not ref:
            print("--follow needs a session", file=sys.stderr)
            return 2
        session = resolve(conn, ref)
        if not session:
            print(f"no session matching {ref!r}", file=sys.stderr)
            return 1
        try:
            follow(conn, session["id"])
        except KeyboardInterrupt:
            print()
        return 0

    if not ref:
        directory = os.getcwd() if args.here else None
        sessions = list_sessions(conn, directory=directory, limit=args.limit,
                                 include_archived=args.archived)
        print(summarise_text(conn, sessions))
        return 0

    session = resolve(conn, ref)
    if not session:
        print(f"no session matching {ref!r}", file=sys.stderr)
        return 1

    export = load_tree(conn, session["id"])
    if args.json:
        print(json.dumps(export, indent=2))
    else:
        print(render(export, full=args.full), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
