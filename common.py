"""Shared helpers for the OpenCode model benchmark harness.

Everything here is deliberately stdlib-only and drives the `opencode` CLI as a
subprocess. No server, no SDK, no database access.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
TASKS_DIR = BENCH_DIR / "tasks"
RUNS_DIR = Path(os.environ.get("OPENCODE_BENCH_RUNS", "~/.local/share/opencode-bench/runs")).expanduser()

# Declared variant ids, least to most effort. Used only to resolve a requested
# thinking level onto whatever a model actually offers.
VARIANT_ORDER = ["none", "minimal", "low", "medium", "high", "xhigh", "max", "thinking"]

# The catalog endpoint occasionally answers with an empty list while the
# service is reconnecting. One retry is enough to ride that out.
CATALOG_RETRY_DELAY = 1.5


def bench_bin() -> str:
    return os.environ.get("OPENCODE_BIN", "opencode")


def call(args, cwd=None, timeout=None, env=None):
    return subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env
    )


# --------------------------------------------------------------------------
# discovery
# --------------------------------------------------------------------------


def fetch_models() -> list[dict]:
    """Return the live model catalog from the running OpenCode service."""
    proc = call([bench_bin(), "api", "get", "/api/model"], timeout=180)
    if proc.returncode != 0:
        raise SystemExit(
            "could not read the model catalog.\n"
            f"  `opencode api get /api/model` exited {proc.returncode}\n"
            f"  {proc.stderr.strip()[:400]}\n"
            "Is the background service healthy? Try `opencode service status`."
        )
    payload = json.loads(proc.stdout)
    data = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(data, list):
        raise SystemExit("unexpected /api/model response shape")
    return data


def fetch_mcp_names() -> list[str]:
    """Names of MCP servers in the inherited config, so we can switch them off."""
    try:
        proc = call([bench_bin(), "api", "get", "/api/mcp"], timeout=60)
        payload = json.loads(proc.stdout)
        return [s["name"] for s in payload.get("data", []) if s.get("name")]
    except Exception:
        return []


def is_free(model: dict) -> bool:
    costs = model.get("cost") or []
    if not costs:
        return False
    return all(
        float(c.get("input", 1)) == 0.0 and float(c.get("output", 1)) == 0.0
        for c in costs
    )


def select_models(
    scope: str = "opencode",
    free_only: bool = True,
    require_tools: bool = True,
    patterns: list[str] | None = None,
    providers: list[str] | None = None,
    diagnostics: dict | None = None,
) -> list[dict]:
    models = []
    catalog = fetch_models()
    if not catalog:
        time.sleep(CATALOG_RETRY_DELAY)
        catalog = fetch_models()
    if not catalog:
        raise SystemExit(
            "the model catalog came back empty twice.\n"
            "  check `opencode service status` and retry."
        )

    # Every model in scope, and why each was dropped, so a missing model can be
    # explained instead of silently disappearing from the run.
    in_scope: list[dict] = []
    rejected: dict[str, str] = {}
    for m in catalog:
        if scope == "opencode" and m.get("providerID") != "opencode":
            continue
        in_scope.append(m)
        name = display_name(m)
        if m.get("enabled") is False:
            rejected[name] = "disabled"
        elif m.get("status") != "active":
            rejected[name] = f"status={m.get('status')}"
        elif m.get("type") != "chat":
            rejected[name] = f"type={m.get('type')}"
        elif free_only and not is_free(m):
            rejected[name] = "paid"
        elif require_tools and not (m.get("capabilities") or {}).get("tools"):
            rejected[name] = "no tools"
        else:
            models.append(m)

    if diagnostics is not None:
        diagnostics["catalog"] = [display_name(m) for m in in_scope]
        diagnostics["rejected"] = rejected

    if providers:
        wanted_providers = {p.strip().lower() for p in providers if p.strip()}
        models = [m for m in models if str(m.get("providerID", "")).lower() in wanted_providers]

    if patterns:
        wanted = [p.strip().lower() for p in patterns if p.strip()]
        models = [
            m
            for m in models
            if any(p in f"{m['providerID']}/{m['id']}".lower() for p in wanted)
        ]

    models.sort(key=lambda m: f"{m['providerID']}/{m['id']}")
    return models


def explain_patterns(patterns: list[str], selected: list[dict], diagnostics: dict) -> list[str]:
    """Return one warning per requested pattern that produced no model."""
    catalog = diagnostics.get("catalog")
    if catalog is None:
        return []

    chosen = {display_name(m) for m in selected}
    rejected = diagnostics.get("rejected", {})
    warnings = []
    for pattern in patterns:
        needle = pattern.strip().lower()
        if not needle:
            continue
        hits = [name for name in catalog if needle in name.lower()]
        if not hits:
            warnings.append(f"{pattern!r} is not in this catalog ({len(catalog)} model(s) in scope)")
        elif not (set(hits) & chosen):
            reasons = sorted({rejected.get(name, "filtered out") for name in hits})
            warnings.append(f"{pattern!r} excluded: {', '.join(reasons)}")
    return warnings


def pick_variant(model: dict, requested: str = "last") -> str | None:
    """Map a requested thinking level onto a variant the model declares.

    `last` takes the highest declared variant, `none` sends no variant at all,
    an exact match is used as-is, and anything else falls back to the nearest
    declared level (ties go to the higher one).
    """
    variants = [v.get("id") for v in (model.get("variants") or []) if v.get("id")]
    if not variants or requested in (None, "", "none"):
        return None
    if requested in ("last", "default"):
        return variants[-1]
    if requested in variants:
        return requested
    if requested not in VARIANT_ORDER:
        return variants[-1]

    target = VARIANT_ORDER.index(requested)
    known = [(VARIANT_ORDER.index(v), v) for v in variants if v in VARIANT_ORDER]
    if not known:
        return variants[-1]
    known.sort(key=lambda pair: (abs(pair[0] - target), -pair[0]))
    return known[0][1]


def model_spec(model: dict, variant: str | None) -> str:
    spec = f"{model['providerID']}/{model['id']}"
    return f"{spec}#{variant}" if variant else spec


def display_name(model: dict) -> str:
    return f"{model['providerID']}/{model['id']}"


def slug(model: dict, variant: str | None = None) -> str:
    """Directory name for one model+variant combination.

    The thinking level is part of the name so `deepseek-...-high` and
    `deepseek-...-max` can never share a workspace.
    """
    raw = display_name(model)
    for ch in ("/", ":", " ", "@"):
        raw = raw.replace(ch, "-")
    return f"{raw}--{variant or 'default'}"


# --------------------------------------------------------------------------
# tasks
# --------------------------------------------------------------------------


def resolve_task(task: str) -> Path:
    candidate = Path(task).expanduser()
    if candidate.is_dir():
        return candidate.resolve()
    named = TASKS_DIR / task
    if named.is_dir():
        return named.resolve()
    raise SystemExit(
        f"unknown task: {task}\n"
        f"  looked for a directory at {candidate} and {named}\n"
        f"  available: {', '.join(sorted(p.name for p in TASKS_DIR.glob('*') if p.is_dir()))}"
    )


def load_task(task: str) -> dict:
    directory = resolve_task(task)
    cfg_path = directory / "task.json"
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}

    prompt_path = directory / "task.md"
    if not prompt_path.exists():
        raise SystemExit(f"{prompt_path} is required")
    prompt = prompt_path.read_text()
    if prompt.lstrip().startswith("-"):
        raise SystemExit("task.md must not start with '-' (it is passed as an argument)")

    cfg.setdefault("name", directory.name)
    cfg.setdefault("timeout_seconds", 1800)
    cfg.setdefault("agent", "build")
    cfg.setdefault("allow_external", False)
    cfg.setdefault("git_init", True)
    cfg.setdefault("thinking", "last")
    cfg.setdefault("models", [])
    cfg.setdefault("announce_skill", True)

    # Skills are declared explicitly, or picked up from the task directory:
    #   skill/SKILL.md          one skill
    #   skills/<name>/SKILL.md  several skills
    declared = list(cfg.get("skills") or [])
    if (directory / "skill" / "SKILL.md").is_file():
        declared.append("skill")
    elif (directory / "skills").is_dir():
        bundles = sorted(
            p for p in (directory / "skills").iterdir() if (p / "SKILL.md").is_file()
        )
        if not bundles:
            raise SystemExit(
                f"{directory / 'skills'} exists but holds no skill folders.\n"
                "  expected skills/<name>/SKILL.md, or a single skill/SKILL.md"
            )
        declared.extend(str(p.relative_to(directory)) for p in bundles)

    resolved = []
    for entry in declared:
        path = Path(entry).expanduser()
        if not path.is_absolute():
            path = directory / path
        path = path.resolve()
        if not (path / "SKILL.md").is_file():
            raise SystemExit(f"skill missing SKILL.md: {path}")
        if str(path) not in resolved:
            resolved.append(str(path))
    cfg["skills"] = resolved

    cfg["_dir"] = directory
    cfg["_prompt"] = prompt
    cfg["_prompt_with_skills"] = announce_skills(prompt, resolved, cfg["announce_skill"])
    return cfg


def skill_name(skill_dir: Path) -> str:
    text = (skill_dir / "SKILL.md").read_text(errors="ignore")
    front = re.search(r"^---\s*$(.*?)^---\s*$", text, re.S | re.M)
    if front:
        name = re.search(r"^name:\s*(.+)$", front.group(1), re.M)
        if name:
            return name.group(1).strip().strip("\"'")
    return skill_dir.name


def announce_skills(prompt: str, skills: list[str], enabled: bool = True) -> str:
    """Prepend a short, identical note so every model knows the skill is installed."""
    if not skills or not enabled:
        return prompt
    names = ", ".join(f"`{skill_name(Path(s))}`" for s in skills)
    header = f"The skill {names} is installed in this workspace. Use it for this task.\n\n"
    return header + prompt


def public_task(task: dict) -> dict:
    return {k: (str(v) if isinstance(v, Path) else v) for k, v in task.items() if not k.startswith("_")}


# --------------------------------------------------------------------------
# workspace preparation
# --------------------------------------------------------------------------


def prepare_workspace(model_dir: Path, task: dict) -> Path:
    workspace = model_dir / "workspace"
    seed = task["_dir"] / "seed"
    if seed.is_dir():
        shutil.copytree(seed, workspace, dirs_exist_ok=True)
    else:
        workspace.mkdir(parents=True, exist_ok=True)

    for skill in task["skills"]:
        src = Path(skill)
        shutil.copytree(src, workspace / ".opencode" / "skills" / skill_name(src), dirs_exist_ok=True)

    write_bench_config(workspace, task)
    if task["git_init"]:
        init_git(workspace)
    return workspace


def write_bench_config(workspace: Path, task: dict) -> None:
    """Pin isolation settings in the workspace so every model gets the same one.

    A workspace-local config overrides the user's global config for the keys it
    sets. MCP servers are inherited by name, so each one is switched off
    explicitly rather than assuming it will not load.
    """
    path = workspace / "opencode.json"
    cfg: dict = {}
    if path.exists():
        try:
            cfg = json.loads(path.read_text())
        except json.JSONDecodeError:
            cfg = {}

    cfg.setdefault("$schema", "https://opencode.ai/config.json")

    perms = [p for p in cfg.get("permissions", []) if p.get("action") != "external_directory"]
    perms.append(
        {
            "action": "external_directory",
            "resource": "*",
            "effect": "allow" if task["allow_external"] else "deny",
        }
    )
    cfg["permissions"] = perms

    servers = cfg.setdefault("mcp", {}).setdefault("servers", {})
    for name in fetch_mcp_names():
        servers.setdefault(name, {})["enabled"] = False

    path.write_text(json.dumps(cfg, indent=2) + "\n")


def init_git(workspace: Path) -> None:
    if (workspace / ".git").exists():
        return
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="bench",
        GIT_AUTHOR_EMAIL="bench@local",
        GIT_COMMITTER_NAME="bench",
        GIT_COMMITTER_EMAIL="bench@local",
    )
    try:
        call(["git", "init", "-q"], cwd=workspace)
        call(["git", "add", "-A"], cwd=workspace)
        call(["git", "commit", "-qm", "seed"], cwd=workspace, env=env)
    except Exception:
        pass


def changed_files(workspace: Path) -> list[str]:
    """Files the model touched, ignoring interpreter and tool caches."""
    if not (workspace / ".git").exists():
        return []
    ignore = ("__pycache__/", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/")
    try:
        proc = call(["git", "status", "--porcelain"], cwd=workspace, timeout=30)
        paths = [line[3:] for line in proc.stdout.splitlines() if line.strip()]
    except Exception:
        return []
    return [
        p
        for p in paths
        if not p.endswith(".pyc") and not any(part in p for part in ignore)
    ]


# --------------------------------------------------------------------------
# process execution
# --------------------------------------------------------------------------


def _terminate(process: subprocess.Popen, grace: float = 10.0) -> None:
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.time() + grace
    while time.time() < deadline and process.poll() is None:
        time.sleep(0.2)
    if process.poll() is None:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass


def run_streaming(cmd, cwd, stdout_path, stderr_path, timeout, env=None, grace=10.0):
    """Run a command, streaming output to files, and hard-kill its process group."""
    started = time.time()
    timed_out = False
    with open(stdout_path, "w") as out, open(stderr_path, "w") as err:
        process = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdout=out,
            stderr=err,
            env=env,
            text=True,
            start_new_session=True,
        )
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate(process, grace=grace)
            code = process.wait()
    return code, round(time.time() - started, 1), timed_out


def parse_session_id(events_path: Path) -> str | None:
    if not events_path.exists():
        return None
    with open(events_path) as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            session_id = event.get("sessionID")
            if session_id:
                return session_id
    return None


# --------------------------------------------------------------------------
# export + grading
# --------------------------------------------------------------------------


def export_session(session_id: str, cwd: Path) -> dict | None:
    proc = call([bench_bin(), "session", "export", session_id], cwd=cwd, timeout=300)
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def grade(task: dict, workspace: Path) -> dict | None:
    spec = task.get("grade")
    if not spec:
        return None

    # Restore pristine grader inputs so a model cannot pass by editing tests.
    for entry in spec.get("copy", []):
        if isinstance(entry, str):
            source, target = entry, entry
        else:
            source, target = entry["from"], entry["to"]
        src = task["_dir"] / source
        dst = workspace / target
        if src.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
        elif src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    command = spec["command"]
    try:
        proc = subprocess.run(
            command,
            shell=isinstance(command, str),
            cwd=str(workspace),
            capture_output=True,
            text=True,
            timeout=spec.get("timeout_seconds", 180),
        )
        return {
            "passed": proc.returncode == 0,
            "exit_code": proc.returncode,
            "stdout": proc.stdout[-4000:],
            "stderr": proc.stderr[-2000:],
        }
    except subprocess.TimeoutExpired:
        return {"passed": False, "exit_code": None, "stdout": "", "stderr": "grader timed out"}


def find_run(run: str | None) -> Path:
    if run:
        path = Path(run).expanduser()
        if path.is_dir():
            return path.resolve()
        named = RUNS_DIR / run
        if named.is_dir():
            return named.resolve()
        raise SystemExit(f"no such run directory: {path}")
    runs = sorted([p for p in RUNS_DIR.glob("*") if p.is_dir()])
    if not runs:
        raise SystemExit("no runs yet - start one with `python bench/run.py <task>`")
    return runs[-1]
