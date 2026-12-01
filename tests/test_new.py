"""Tests for bench/new.py."""

from __future__ import annotations

import json

import common as c
import new as n


def test_scaffolds_a_task(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "TASKS_DIR", tmp_path)

    assert n.main(["frontend"]) == 0

    directory = tmp_path / "frontend"
    assert (directory / "task.md").exists()
    assert (directory / "seed").is_dir()
    assert (directory / "skill").is_dir()

    config = json.loads((directory / "task.json").read_text())
    assert config["name"] == "frontend"
    assert config["thinking"] == "last"
    assert config["grade"] is None


def test_refuses_to_overwrite_without_force(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "TASKS_DIR", tmp_path)

    assert n.main(["frontend"]) == 0
    assert n.main(["frontend"]) == 1
    assert n.main(["frontend", "--force"]) == 0


def test_copies_a_skill(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "TASKS_DIR", tmp_path)
    skill = tmp_path / "my-skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: mine\n---\n")

    assert n.main(["frontend", "--skill", str(skill)]) == 0
    assert (tmp_path / "frontend" / "skill" / "SKILL.md").exists()


def test_rejects_a_directory_without_skilmd(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "TASKS_DIR", tmp_path)
    broken = tmp_path / "broken"
    broken.mkdir()

    assert n.main(["frontend", "--skill", str(broken)]) == 1
