#!/usr/bin/env python3
"""Turn a benchmark run directory into a scorecard.

    python bench/report.py                 # latest run
    python bench/report.py 20261201-141500-fix-bug
    python bench/report.py --transcript deepseek

Reads each session back from the OpenCode server (`session.export`), falling
back to its database, so the numbers and the transcript come from OpenCode's
own record rather than from parsing stdout.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys

import api
import common as c
import sessiondb

COLUMNS = [
    ("model", "model"),
    ("variant", "variant"),
    ("grade", "grade"),
    ("outcome", "outcome"),
    ("duration_s", "dur s"),
    ("ttft_s", "ttft s"),
    ("steps", "steps"),
    ("tools", "tools"),
    ("tool_failures", "fails"),
    ("sessions", "sess"),
    ("compactions", "compact"),
    ("tokens_in", "in tok"),
    ("tokens_out", "out tok"),
    ("cost_usd", "cost"),
    ("files_changed", "files"),
]


def walk(export: dict):
    """Yield a session and its subagent sessions."""
    yield export
    for child in export.get("children") or []:
        yield from walk(child)


def summarise(export: dict | None, result: dict) -> dict:
    info = (export or {}).get("info") or {}
    nodes = list(walk(export)) if export else []
    messages = [m for node in nodes for m in (node.get("messages") or [])]

    created = (info.get("time") or {}).get("created")
    updated = (info.get("time") or {}).get("updated")
    duration = (
        round((updated - created) / 1000, 1)
        if created and updated
        else result.get("duration_s")
    )

    steps = tools = tool_failures = compactions = 0
    ttft = None
    for message in messages:
        if message.get("type") == "compaction":
            compactions += 1
            continue
        if message.get("type") != "assistant":
            continue
        steps += 1
        timing = message.get("time") or {}
        if ttft is None and timing.get("firstToken") and created:
            ttft = round((timing["firstToken"] - created) / 1000, 1)
        for part in message.get("content") or []:
            if part.get("type") == "tool":
                tools += 1
                if (part.get("state") or {}).get("status") == "error":
                    tool_failures += 1

    tokens_in = sum(((n.get("info") or {}).get("tokens") or {}).get("input", 0) for n in nodes)
    tokens_out = sum(((n.get("info") or {}).get("tokens") or {}).get("output", 0) for n in nodes)
    cost = sum(float((n.get("info") or {}).get("cost") or 0.0) for n in nodes)

    grade = result.get("grade")
    return {
        "model": result["model"],
        "variant": result.get("variant", "default"),
        "grade": "PASS" if grade and grade.get("passed") else ("FAIL" if grade else "-"),
        "outcome": info.get("outcome") or ("timeout" if result.get("timed_out") else "?"),
        "duration_s": duration,
        "ttft_s": ttft,
        "steps": steps,
        "tools": tools,
        "tool_failures": tool_failures,
        "sessions": len(nodes),
        "compactions": compactions,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": round(cost, 4),
        "files_changed": len(result.get("files_changed") or []),
        "session_id": result.get("session_id"),
    }


def render_table(rows: list[dict]) -> str:
    widths = {}
    for key, header in COLUMNS:
        widths[key] = max(
            len(header),
            *[
                len(f"{r[key]:.1f}" if key.endswith("_s") and r[key] is not None else str(r[key]))
                for r in rows
            ],
        )

    def cell(row, key):
        value = row[key]
        if key.endswith("_s"):
            return "-" if value is None else f"{value:.1f}"
        if key == "cost_usd":
            return "-" if value is None else f"${value:.4f}"
        text = str(value)
        return text if len(text) <= widths[key] else text[: widths[key] - 1] + "~"

    header = "  ".join(name.rjust(widths[key]) for key, name in COLUMNS)
    rule = "  ".join("-" * widths[key] for key, _ in COLUMNS)
    lines = [header, rule]
    for row in rows:
        lines.append("  ".join(cell(row, key).rjust(widths[key]) for key, _ in COLUMNS))
    return "\n".join(lines)


def render_transcript(export: dict) -> str:
    return sessiondb.render(export)


def fetch_export(session_id: str) -> dict | None:
    """Ask the server for the chat tree; fall back to its database."""
    try:
        return api.export_tree(session_id)
    except api.ApiError:
        return sessiondb.load_session_tree(session_id)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Scorecard for a benchmark run.")
    parser.add_argument("run", nargs="?", help="run directory or name (default: latest)")
    parser.add_argument("--no-export", action="store_true", help="use cached exports only")
    parser.add_argument("--transcript", metavar="MODEL", help="print one model's transcript")
    args = parser.parse_args(argv)

    run_dir = c.find_run(args.run)
    subjects = [p for p in sorted(run_dir.iterdir()) if (p / "result.json").exists()]
    if not subjects:
        print(f"no results in {run_dir}", file=sys.stderr)
        return 1

    exports: dict[str, dict | None] = {}
    rows = []
    for subject in subjects:
        result = json.loads((subject / "result.json").read_text())
        export = None
        cache = subject / "export.json"
        tree = subject / "tree.json"
        if tree.exists():
            export = json.loads(tree.read_text())
        elif cache.exists():
            export = json.loads(cache.read_text())
        elif result.get("session_id") and not args.no_export:
            export = fetch_export(result["session_id"])
            if export:
                root = {key: value for key, value in export.items() if key != "children"}
                cache.write_text(json.dumps(root, indent=2) + "\n")
                if export.get("children"):
                    tree.write_text(json.dumps(export, indent=2) + "\n")
        exports[subject.name] = export
        rows.append(summarise(export, result))

    if args.transcript:
        wanted = args.transcript.lower()
        match = next((name for name in exports if wanted in name.lower()), None)
        if not match:
            print(f"no model matching {args.transcript!r} in {run_dir}", file=sys.stderr)
            return 1
        export = exports[match]
        if not export:
            print("no export available for that model", file=sys.stderr)
            return 1
        print(render_transcript(export))
        return 0

    def sort_key(row):
        rank = {"PASS": 0, "FAIL": 1, "-": 2}[row["grade"]]
        return (rank, row["duration_s"] or 1e9)

    rows.sort(key=sort_key)

    table = render_table(rows)
    graded = [r for r in rows if r["grade"] != "-"]
    heading = f"# {run_dir.name}\n"
    if graded:
        passed = sum(1 for r in graded if r["grade"] == "PASS")
        heading += f"\n**{passed}/{len(graded)} passed**\n"
    print(heading)
    print(table)

    (run_dir / "report.md").write_text(heading + "\n```\n" + table + "\n```\n")
    (run_dir / "report.json").write_text(json.dumps(rows, indent=2) + "\n")
    with open(run_dir / "report.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[key for key, _ in COLUMNS] + ["session_id"])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k) for k in writer.fieldnames})

    print(f"\nwrote report.md, report.json, report.csv in {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
