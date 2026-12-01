"""Shared pytest configuration and fixtures for the bench harness."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

# Task fixtures and run artifacts contain their own throwaway test files.
collect_ignore = ["tasks", "runs"]

import pytest  # noqa: E402


@pytest.fixture
def make_model():
    """Build a catalog entry shaped like `GET /api/model`."""

    def _make(**overrides):
        model = {
            "id": "deepseek-v4.1-flash-free",
            "providerID": "opencode",
            "type": "chat",
            "status": "active",
            "enabled": True,
            "cost": [{"input": 0, "output": 0}],
            "capabilities": {"tools": True},
            "variants": [{"id": "low"}, {"id": "high"}, {"id": "max"}],
            "limit": {"context": 200000},
        }
        model.update(overrides)
        return model

    return _make


@pytest.fixture
def make_task(tmp_path):
    """Create a task directory on disk and return its path."""

    def _make(name="demo", prompt="# Do it\n", task_json=None, seed=None, skill=None):
        directory = tmp_path / "tasks" / name
        directory.mkdir(parents=True)
        (directory / "task.md").write_text(prompt)

        if task_json is not None:
            (directory / "task.json").write_text(json.dumps(task_json))

        if seed:
            for rel, content in seed.items():
                target = directory / "seed" / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content)

        if skill is not None:
            (directory / "skill").mkdir()
            (directory / "skill" / "SKILL.md").write_text(skill)

        return directory

    return _make
