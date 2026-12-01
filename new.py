#!/usr/bin/env python3
"""Scaffold a benchmark task.

    python bench/new.py frontend
    python bench/new.py frontend --skill ~/.config/opencode/skills/my-skill

Creates bench/tasks/<name>/ with everything a sweep needs. Drop the skill in
`skill/`, the starting files in `seed/`, and write the assignment in `task.md`.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import common as c

TASK_MD = """# {title}

Describe the assignment here. This text is sent verbatim to every model, so
keep it self-contained: the model only sees this prompt and the workspace.

Deliverable:

- what to produce
- where to put it in the workspace

When you are done, reply with a short summary of what you built.
"""

TASK_JSON = """{{
  "name": "{name}",
  "thinking": "last",
  "timeout_seconds": 1800,
  "agent": "build",
  "allow_external": false,
  "git_init": true,
  "skills": [],
  "grade": null
}}
"""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Create a new benchmark task.")
    parser.add_argument("name", help="task name, e.g. frontend")
    parser.add_argument("--skill", help="existing skill directory to copy in as skill/")
    parser.add_argument("--force", action="store_true", help="overwrite an existing task")
    args = parser.parse_args(argv)

    task_dir = c.TASKS_DIR / args.name
    if task_dir.exists() and not args.force:
        print(f"task already exists: {task_dir}\nuse --force to overwrite", file=sys.stderr)
        return 1

    (task_dir / "seed").mkdir(parents=True, exist_ok=True)
    (task_dir / "seed" / ".gitkeep").touch()
    (task_dir / "skill").mkdir(parents=True, exist_ok=True)
    (task_dir / "task.json").write_text(TASK_JSON.format(name=args.name))
    (task_dir / "task.md").write_text(TASK_MD.format(title=args.name.replace("-", " ").title()))

    if args.skill:
        source = Path(args.skill).expanduser().resolve()
        if not (source / "SKILL.md").is_file():
            print(f"not a skill directory (no SKILL.md): {source}", file=sys.stderr)
            return 1
        shutil.copytree(source, task_dir / "skill", dirs_exist_ok=True)
        print(f"skill copied from {source}")

    print(f"\ncreated {task_dir}")
    print(
        f"""
next:
  1. {task_dir / 'skill'}          <- drop the skill here (SKILL.md inside)
  2. {task_dir / 'seed'}           <- optional starting files
  3. {task_dir / 'task.md'}        <- write the assignment
  4. {task_dir / 'task.json'}      <- thinking level, timeout, optional grader
  5. python bench/run.py {args.name} --list-models   # preview the model matrix
  6. python bench/run.py {args.name}                 # run it
  7. python bench/report.py                          # scorecard
"""
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
