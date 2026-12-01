#!/usr/bin/env python3
"""Run one task across many OpenCode models, one at a time by default.

    python bench/run.py fix-bug
    python bench/run.py fix-bug --models deepseek,gemini --thinking high
    python bench/run.py fix-bug --scope all --include-paid --jobs 2

Default selection is every free, tool-capable `opencode/*` chat model, run in
sequence so the shared background service stays responsive for normal use.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import api
import common as c


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Benchmark OpenCode models on a task, each in an isolated workspace.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("task", nargs="?", help="task name under bench/tasks, or a path")

    selection = parser.add_argument_group("model selection (default: free only)")
    selection.add_argument("--models", default="", help="comma-separated substrings, e.g. 'deepseek,gemini'")
    selection.add_argument("--provider", default="", help="comma-separated provider IDs, e.g. 'opencode,google'")
    selection.add_argument(
        "--scope",
        choices=["opencode", "all"],
        default="opencode",
        help="'opencode' limits to the opencode provider (default)",
    )
    selection.add_argument("--include-paid", action="store_true", help="include models that cost money")
    selection.add_argument(
        "--strict-models",
        action="store_true",
        help="fail instead of warning when a requested model is missing",
    )
    selection.add_argument(
        "--explain",
        action="store_true",
        help="show why each in-scope model was selected or dropped",
    )
    selection.add_argument(
        "--thinking",
        choices=["last", "max", "xhigh", "high", "medium", "low", "minimal", "none"],
        default=None,
        help="thinking level to request; 'last' = highest each model offers (default)",
    )
    selection.add_argument("--limit", type=int, default=0, help="stop after N models")

    run_group = parser.add_argument_group("run control")
    run_group.add_argument(
        "--jobs",
        type=int,
        default=1,
        help="concurrent runs; default 1 (sequential, keeps the service responsive)",
    )
    run_group.add_argument("--timeout", type=int, help="per-run timeout in seconds (overrides task.json)")
    run_group.add_argument("--agent", help="agent to run (overrides task.json)")
    run_group.add_argument("--tag", default="", help="suffix for the run directory name")
    run_group.add_argument("--run-id", help="explicit run directory name")
    run_group.add_argument("--no-grade", action="store_true", help="skip the grader command")
    run_group.add_argument("--list-models", action="store_true", help="print the resolved matrix and exit")
    run_group.add_argument("--dry-run", action="store_true", help="prepare workspaces but do not call models")
    return parser.parse_args(argv)


# --------------------------------------------------------------------------
# one run
# --------------------------------------------------------------------------


def write_event_log(path: Path, export: dict) -> None:
    """Flatten the server's chat into the JSONL log the run directory keeps."""
    with open(path, "w") as handle:
        for node in walk(export):
            session_id = (node.get("info") or {}).get("id")
            for message in node.get("messages") or []:
                for part in message.get("content") or []:
                    record = {
                        "type": part.get("type"),
                        "sessionID": session_id,
                        "messageID": message.get("id"),
                        "part": part,
                    }
                    handle.write(json.dumps(record) + "\n")
                if message.get("type") in ("user", "idle", "compaction"):
                    record = {
                        "type": message["type"],
                        "sessionID": session_id,
                        "message": message,
                    }
                    handle.write(json.dumps(record) + "\n")


def walk(export: dict):
    """Yield a session and every subagent session below it."""
    yield export
    for child in export.get("children") or []:
        yield from walk(child)


def run_one(task: dict, model: dict, variant: str | None, run_dir: Path) -> dict:
    spec = c.model_spec(model, variant)
    name = c.display_name(model)
    model_dir = run_dir / c.slug(model, variant)
    workspace = c.prepare_workspace(model_dir, task)

    title = f"{task['name']} | {name} | {variant or 'default'}"
    events_path = model_dir / "events.jsonl"
    stderr_path = model_dir / "stderr.log"
    export_path = model_dir / "export.json"

    # The backend is the OpenCode service, not a child process.  The workspace
    # is part of the session, so there is no PWD to line up and no stdout to
    # parse.
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    clock = time.time()
    session_id = None
    timed_out = False
    error = None
    export = None
    try:
        session = api.create_session(workspace, title, task["agent"], model, variant)
        session_id = session["id"]
        api.prompt(session_id, task["_prompt_with_skills"])
        timed_out = api.wait(session_id, task["timeout_seconds"])
    except api.ApiError as exc:
        error = str(exc)
    finally:
        if session_id:
            try:
                export = api.export_tree(session_id)
            except api.ApiError as exc:
                error = error or str(exc)

    duration = round(time.time() - clock, 1)

    if export:
        root = {key: value for key, value in export.items() if key != "children"}
        export_path.write_text(json.dumps(root, indent=2) + "\n")
        (model_dir / "tree.json").write_text(json.dumps(export, indent=2) + "\n")
        write_event_log(events_path, export)
    stderr_path.write_text(error + "\n" if error else "")

    result = {
        "model": name,
        "spec": spec,
        "variant": variant or "default",
        "title": title,
        "session_id": session_id,
        "exit_code": 1 if error else 0,
        "duration_s": duration,
        "timed_out": timed_out,
        "workspace": str(workspace),
        "events": str(events_path),
        "stderr": str(stderr_path),
        "started_at": started_at,
        "grade": None,
    }

    # Snapshot what the model changed before the grader runs and adds its own files.
    files_changed = c.changed_files(workspace)

    if task.get("grade") and not timed_out:
        result["grade"] = c.grade(task, workspace)

    result["files_changed"] = files_changed
    (model_dir / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def status_line(result: dict) -> str:
    if result["timed_out"]:
        return "TIMEOUT"
    grade = result.get("grade")
    if grade is not None:
        return "PASS" if grade["passed"] else "FAIL"
    return "ok" if result["exit_code"] == 0 else f"exit {result['exit_code']}"


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def main(argv=None) -> int:
    args = parse_args(argv)
    if not args.task and not args.list_models:
        print("error: a task is required (or pass --list-models)", file=sys.stderr)
        return 2

    task = c.load_task(args.task) if args.task else None
    thinking = args.thinking or (task.get("thinking") if task else None) or "last"

    patterns = [p for p in args.models.split(",") if p.strip()]
    if not patterns and task:
        patterns = list(task.get("models") or [])
    providers = [p for p in args.provider.split(",") if p.strip()]

    diagnostics: dict = {}
    models = c.select_models(
        scope=args.scope,
        free_only=not args.include_paid,
        patterns=patterns,
        providers=providers,
        diagnostics=diagnostics,
    )

    warnings = c.explain_patterns(patterns, models, diagnostics)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if warnings and args.strict_models:
        print("failing because --strict-models is set", file=sys.stderr)
        return 2

    if args.explain:
        chosen = {c.display_name(m) for m in models}
        rejected = diagnostics.get("rejected", {})
        print(f"{'model':<46} decision")
        print("-" * 70)
        for name in diagnostics.get("catalog", []):
            decision = "selected" if name in chosen else rejected.get(name, "filtered by pattern")
            print(f"{name:<46} {decision}")
        return 0

    if args.limit:
        models = models[: args.limit]
    if not models:
        print("no models matched the filter", file=sys.stderr)
        return 2

    plan = [(m, c.pick_variant(m, thinking)) for m in models]

    slugs = [c.slug(m, v) for m, v in plan]
    duplicates = sorted({s for s in slugs if slugs.count(s) > 1})
    if duplicates:
        print(f"duplicate workspace names, refusing to run: {duplicates}", file=sys.stderr)
        return 2

    if args.list_models:
        print(f"thinking  {thinking}")
        print()
        print(f"{'model':<40} {'variant':<9} {'context':>9}  workspace dir")
        print("-" * 110)
        for model, variant in plan:
            ctx = (model.get("limit") or {}).get("context", "?")
            print(f"{c.display_name(model):<40} {variant or 'default':<9} {ctx:>9}  {c.slug(model, variant)}")
        print(f"\n{len(plan)} model(s), price: {'free' if not args.include_paid else 'free + paid'}")
        return 0

    if args.timeout:
        task["timeout_seconds"] = args.timeout
    if args.agent:
        task["agent"] = args.agent
    if args.no_grade:
        task.pop("grade", None)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if args.run_id:
        run_id = args.run_id
    else:
        base = f"{stamp}-{task['name']}" + (f"-{args.tag}" if args.tag else "")
        run_id = base
        suffix = 2
        while (c.RUNS_DIR / run_id).exists():
            run_id = f"{base}-{suffix}"
            suffix += 1
    run_dir = c.RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    version = c.call([c.bench_bin(), "--version"]).stdout.strip()
    manifest = {
        "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "opencode": version,
        "cwd": str(Path.cwd()),
        "argv": argv if argv is not None else sys.argv[1:],
        "task": c.public_task({**task, "prompt": task["_prompt_with_skills"]}),
        "timeout_seconds": task["timeout_seconds"],
        "thinking": thinking,
        "models": [
            {
                "model": c.display_name(m),
                "spec": c.model_spec(m, v),
                "variant": v or "default",
                "dir": c.slug(m, v),
                "free": c.is_free(m),
            }
            for m, v in plan
        ],
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    print(f"task      {task['name']}  ({task['_dir']})")
    if task["skills"]:
        names = ", ".join(c.skill_name(Path(s)) for s in task["skills"])
        print(f"skill     {names}")
    print(
        f"thinking  {thinking}  |  models {len(plan)}  |  "
        f"timeout {task['timeout_seconds']}s  |  jobs {args.jobs}"
    )
    print(f"run dir   {run_dir}")
    print()

    if args.dry_run:
        for model, variant in plan:
            model_dir = run_dir / c.slug(model, variant)
            c.prepare_workspace(model_dir, task)
            print(f"  {c.model_spec(model, variant)}  ->  {model_dir / 'workspace'}")
        print("\ndry run: workspaces prepared, no models were called")
        return 0

    results: list[dict] = []
    started = time.time()

    if args.jobs <= 1:
        for index, (model, variant) in enumerate(plan, 1):
            label = c.display_name(model)
            print(f"[{index:>2}/{len(plan)}] {label} ... ", end="", flush=True)
            result = run_one(task, model, variant, run_dir)
            results.append(result)
            print(f"{status_line(result):<8} {result['duration_s']:>7.1f}s  {result['variant']}")
    else:
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futures = {
                pool.submit(run_one, task, model, variant, run_dir): (model, variant)
                for model, variant in plan
            }
            for future in as_completed(futures):
                model, _ = futures[future]
                result = future.result()
                results.append(result)
                print(f"{status_line(result):<8} {result['duration_s']:>7.1f}s  {c.display_name(model)}")

    elapsed = time.time() - started
    (run_dir / "summary.json").write_text(json.dumps(results, indent=2) + "\n")
    print(f"\nfinished in {elapsed:.1f}s")
    print(f"report:  python bench/report.py {run_id}")

    crashed = [r for r in results if r["timed_out"] or r["exit_code"] != 0]
    return 1 if crashed else 0


if __name__ == "__main__":
    raise SystemExit(main())
