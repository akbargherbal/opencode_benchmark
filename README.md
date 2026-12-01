# bench — one skill, many models

Give every model the same skill, the same prompt and its own copy of the
starting files, then compare what they produced.

```
python bench/new.py frontend
# drop the skill in bench/tasks/frontend/skill/
# write the assignment in bench/tasks/frontend/task.md
python bench/run.py frontend
python bench/report.py
```

That runs every free `opencode/*` model, one at a time, each at its highest
thinking level, and writes a scorecard.

## 1. Create the task

```sh
python bench/new.py frontend
```

```
bench/tasks/frontend/
  task.md      <- the assignment, sent verbatim to every model
  task.json    <- thinking level, timeout, optional grader
  skill/       <- THE SKILL GOES HERE (singular, must contain SKILL.md)
  seed/        <- optional starting files for the workspace
  grader/      <- optional pristine tests, restored before grading
```

## 2. Put the skill in `skill/`

Copy any skill folder in — the one containing `SKILL.md`:

```sh
cp -r ~/.config/opencode/skills/frontend bench/tasks/frontend/skill
# or at creation time:
python bench/new.py frontend --skill ~/.config/opencode/skills/frontend
```

Two layouts are accepted inside the task directory:

```
skill/SKILL.md              # one skill (what new.py creates)
skills/<name>/SKILL.md      # several skills, one folder each
```

Three different `skill` paths appear in this harness, which is worth keeping
straight:

| path | who writes it |
|---|---|
| `tasks/<task>/skill/` | you, singular, one skill |
| `tasks/<task>/skills/<name>/` | you, plural, if there are several |
| `<workspace>/.opencode/skills/<name>/` | the harness, for every run |

You never create the third one. The harness copies each skill into every
workspace at OpenCode's normal discovery path, where `<name>` is the `name:`
field in `SKILL.md` (or the folder name if there is no frontmatter). A one-line
note naming the skill is prepended to the prompt, identically for every model.

If a task has no `skill/` or `skills/` folder, it runs as a plain prompt
benchmark — useful for comparing raw model ability with no skill at all.

## 3. Set the parameters

Everything is a flag, and `task.json` can hold per-task defaults that flags
override.

```sh
python bench/run.py frontend --thinking high            # thinking level
python bench/run.py frontend --models deepseek,gemini   # subset by substring
python bench/run.py frontend --limit 3                  # just the first three
python bench/run.py frontend --include-paid             # don't filter on price
python bench/run.py frontend --list-models              # preview, run nothing
python bench/run.py frontend --explain                  # why each model is in or out
python bench/run.py frontend --strict-models            # fail if one is missing
```

Model selection, in order of precedence:

| flag | meaning |
|---|---|
| (none) | every free, tool-capable `opencode/*` chat model |
| `--models a,b` | keep models whose `provider/model` contains any of the substrings |
| `--provider opencode,google` | filter by provider id |
| `--scope all` | don't restrict to the `opencode` provider |
| `--include-paid` | stop filtering on price |

Thinking level (`--thinking`):

| value | behaviour |
|---|---|
| `last` (default) | highest variant the model declares |
| `max` … `minimal` | exact variant if declared, otherwise the nearest one |
| `none` | send no variant at all |

Variants come from the live catalog (`GET /api/model`), never hardcoded. A model
that declares `high` gets `#high`; one that declares nothing is called bare.
Three of the free models currently offer no variants, so they run at their
default regardless.

The catalog differs between machines and accounts, so a requested model can be
absent on one host and present on another. When a `"models"` entry matches
nothing — or matches a model that was filtered out as paid, disabled, or
without tools — the run prints a warning rather than silently dropping it:

```
warning: 'flint' excluded: paid
warning: 'nosuchmodel' is not in this catalog (11 model(s) in scope)
```

`--strict-models` turns that into exit 2, and `--explain` prints the decision
for every in-scope model.

Per-task defaults live in `task.json`:

```json
{
  "name": "frontend",
  "thinking": "high",
  "models": ["deepseek", "gemini"],
  "timeout_seconds": 1800,
  "agent": "build",
  "allow_external": false,
  "git_init": true,
  "skills": [],
  "grade": null
}
```

## 4. Write the assignment

`task.md` is the entire prompt. The model sees this plus its workspace, nothing
else. Say what to build and where to put it:

```markdown
Build a responsive pricing page in this workspace.

- `index.html`, `styles.css`, no build step, no external dependencies
- three tiers, one featured, collapses to a single column under 640px
- dark mode via prefers-color-scheme

When done, reply with a short summary.
```

## 5. Optional: grade it

Without a grader you get transcripts and metrics. With one you get PASS/FAIL.

```json
"grade": {
  "command": ["npm", "test"],
  "timeout_seconds": 120,
  "copy": [{ "from": "grader", "to": "." }]
}
```

`grade.copy` restores pristine files after the model finishes, so a model that
edits the tests to make them pass is graded against the originals anyway. Exit
code 0 is PASS. For subjective work like frontend layout, grade what is
checkable (does the page parse, does the breakpoint rule exist, does it build)
and read the transcript for the rest.

## 6. Read the report

```
python bench/report.py
python bench/report.py --transcript deepseek
```

Want to see how a model actually worked instead of just its scorecard? The
transcript view reads the same record the TUI renders — reasoning, every tool
call with its input and output:

```
python bench/sessiondb.py --title deepseek     # newest matching chat
python bench/sessiondb.py --here               # chats in this directory
python bench/sessiondb.py --follow ses_abc123  # watch one run live
```

`sessiondb.py` reads OpenCode's own SQLite database (`session_v2`,
`session_message`, `session_part`), read-only. It works offline, and for old
sessions whose parts were never migrated it falls back to the legacy
`message` / `part` tables.

```
                            model  variant  grade    outcome  dur s  ttft s  steps  tools  fails  sess  compact  in tok  out tok    cost  files
---------------------------------  -------  -----  ---------  -----  ------  -----  -----  -----  ----  -------  ------  -------  ------  -----
opencode/deepseek-v4.1-flash-free     high   PASS  succeeded   21.6     3.9      4      5      0     1        0    8583      623  $0.00      1
             opencode/iceman-free  default   PASS  succeeded   38.1     3.2      4      6      0     1        0    5720      313  $0.00      1
```

- `grade` — PASS/FAIL from the grader
- `outcome` — `succeeded` / `failed` / `interrupted`, from the session record
- `dur s`, `ttft s` — wall time, time to first token
- `steps`, `tools`, `fails` — assistant turns, tool calls, tool calls that errored
- `sess`, `compact` — sessions in the tree (root + subagents), context compactions
- `files` — files changed against the seed commit

`report.md`, `report.json` and `report.csv` land in the run directory.

The scorecard counts the whole session tree. If OpenCode delegated to subagents,
their turns, tools and tokens are included in the totals (`sess` > 1), and each
context compaction shows up in `compact`. Nothing about the agent loop is
re-implemented here: the harness only reads what OpenCode recorded.

## Where runs live

```
~/.local/share/opencode-bench/runs/<timestamp>-<task>/
    manifest.json          # models, variants, effective prompt, version
    opencode-<model>--<variant>/
        workspace/         # that model's isolated copy
        events.jsonl       # the chat flattened to one JSON object per part
        stderr.log         # API errors, if any
        result.json        # session id, duration, grade, changed files
        export.json        # the session as the server returned it
        tree.json          # root + subagent sessions, when there were any
```

One directory per model *and* thinking level (`...free--high`, `...free--max`),
so two variants of the same model can never share a workspace. Each run also
gets its own timestamped parent, so successive sweeps never overwrite each other.

Override the root with `OPENCODE_BENCH_RUNS=/some/dir`.

## How it works

For each model:

1. copies `seed/` into the run's `workspace/`
2. copies `skill/` into `workspace/.opencode/skills/<name>/`
3. writes a workspace-local `opencode.json` that disables inherited MCP servers
   and denies access outside the workspace
4. `git init` + one `seed` commit, so the diff is attributable
5. creates a session with `POST /api/session`, passing the workspace as
   `location`, the model and the agent
6. sends the prompt with `POST /api/session/{id}/prompt` and blocks on
   `POST /api/experimental/session/{id}/wait`
7. reads the finished chat from
   `GET /api/experimental/session/{id}/export` plus any subagent sessions,
   then restores grader files and grades

That is the same API the TUI and `opencode run` use — the harness is a client of
the background service, not a wrapper around a child process. There is no
stdout to parse and no `PWD` to line up: the workspace travels in the session.
A timed-out run is stopped with `POST /api/session/{id}/interrupt`.

Sessions are created archived, so they stay out of the TUI picker and out of
other projects' session lists, but remain readable by id. The permission
ruleset asks for allow-all, which is what `--auto` does; configured `deny` rules
still win, so the workspace guard rails hold.

Runs are **sequential** (`--jobs 1`). One session at a time keeps the shared
background service responsive, so you can keep using the TUI during a sweep.
`--jobs 2` exists if you want it and accept the contention.

Runs live outside the project tree so a workspace never inherits an ancestor
`opencode.json` or git repo.

## Tests

```sh
cd bench && python3 -m pytest
```

135 tests, a few seconds, no network and no model calls: the server, the
subprocess boundary and the database are all stubbed.

```sh
cd bench && coverage run --source=. --omit='tests/*,conftest.py' -m pytest
coverage report -m
```

Layout: `tests/test_common.py` (discovery, variants, task loading, workspace
prep, process control, grading), `test_run.py` (planning, CLI overrides,
run ids, `PWD`, flags, summary), `test_report.py` (metrics, table, transcript,
report files), `test_new.py` (scaffolding).

## Safety

`--auto`-style sessions auto-approve everything not explicitly denied, and these
are models of unknown quality running unattended. The workspace config is a
guard rail, not a sandbox. For anything you would not run on your own machine, run the sweep in a
container with only the task directory mounted.

## Limitations

- Global config still applies (`~/.config/opencode/opencode.json`), including
  globally installed skills. A model may pick up a skill you did not intend to
  test.
- MCP servers are disabled by name from the live `/api/mcp` list. One added
  after the workspace config is written will not be disabled.
- `files` counts changes from `git status`, so it includes new untracked files
  but ignores interpreter caches.
- A FAIL means the grader failed; check `outcome` and the transcript to tell
  "did not solve it" from "solved it then crashed".
