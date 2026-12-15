# Host-side real dev task run — `wind-diaphragm-shear` (no Docker)

Author: `host-runner`, 2026-12-15 19:53–20:45 IST. Scope: run one real PLE dev
task (`wind-diaphragm-shear`, checks/structural) through the upgraded harness on
the **host** (no Docker; laptop has ~1–2 GB free RAM and Docker tasks want
8–16 GB), with the task's Python environment in a local venv and the local
OpenCode Go proxy as the model endpoint.

Files added by this task (nothing else edited; nothing committed):

- [`tools/real_task_runner.py`](../tools/real_task_runner.py) — generic host runner
  for a dev task id: serve-protocol evaluator, `/filesystem` path mapping,
  bwrap sandbox (plain-bash fallback), harness subprocess launch, deadline/cancel,
  `frames.jsonl` + `result.json` + `summary.md` evidence, deliverable zip listing.
- [`tools/run_host_task.sh`](../tools/run_host_task.sh) — wrapper: picks
  `ple/.venv/bin/python`, ensures the proxy on `:4010` is up, runs the runner
  from the workspace root.
- `evidence/host-runs/` — raw run evidence (see §7).
- `notes/host-runs.md` — this note.

Not edited: `pele-harness/`, `tools/mock_evaluator.py`, `tools/host_smoke.sh`,
`tools/opencode_proxy.py`, `ple/`, `local.env`, the profile. Not committed.

> The harness was being edited by other teammates while these runs happened.
> Every run records `serve.py`'s sha256 before/after and git state; the short
> and real runs both ran on `53f119c901131e90…` (git HEAD `5bd8682`, dirty:
> `README.md`, `harness.py`, `serve.py`, `tests/test_budget.py`), and the hash
> did not change mid-run. Re-run if the harness moves again.

## TL;DR

- **Real run (1500 s, iceman)**: harness `done` at **1463.0 s** (deadline 1560 s;
  **no cancel**); **49 usage-framed model calls** (worker 41 + 1 cut + 1 wrap =
  43; verifier 5; repair 2 + 1 cut = 3), **2,217,981 in / 61,250 out /
  1,949,184 cache_read** (two aborted calls have no usage frame → lower bound);
  **66 tool calls** = 62 `exec` + 4 harness `write_file` (preflight + manifest,
  twice); **0 worker writes / 0 files created** under `/filesystem`; **no
  `submission.zip`**; preflight 0 pass / 4 fail; verifier round 1: 7 gaps;
  repair round 1: `mkdir -p output`, then a 225.7 s model call that was cut at
  the wrap boundary, zero writes; post-repair preflight still 4 fails; round-2
  verifier/repair skipped (left 36 s). Final message again **claims delivery**
  ("## Delivered … on-disk zip is the grading artifact") — false, from the
  repair wrap-up turn. Runner: `deliverable MISSING`, exit 3. The worker did
  build a working DIAPH-MT solver and computed scenario results in
  `/tmp/state.json`, but never generated the five deliverables.
- **Short validation run (240 s, iceman)**: harness `done` at **210.1 s**
  (deadline 300 s, no cancel, no verifier/repair — not affordable), **11 model
  calls / 151,382 in + 6,931 out tokens (cache_read 98,816)**, **25 tool calls**
  (23 `exec`, 2 harness `write_file` for `/tmp/ple_preflight.py` + manifest).
  All 23 commands were reads; **0 files were written**, `output/submission.zip`
  was **never created**; preflight found 0 pass / 1 fail (`exists`); the worker's
  final message *claimed* the zip "was written" — that is a hallucination from
  its last, hard-stop-cut model turn (see §4.1). The runner reported
  `deliverable MISSING`, exit 3.
- **Cross-run**: in **both** runs iceman's final message claims the five-file zip
  "was written"/"Delivered" while no deliverable existed; deterministic
  preflight caught it both times. 240 s spend: 0.16 M tokens, 210 s, 25 tool
  calls, still reading. 1500 s spend: 2.28 M+ tokens, 1463 s, 66 tool calls,
  solver built + scenario results computed, but 0 deliverables written (it lost
  the race at the wrap boundary while generating the build step). The 240 s
  budget is too short to exercise verifier/repair; 1500 s exercises
  preflight → verifier → repair → preflight. See §3.3, §4.2, §5.2.

## 1. Task Python environment (`.venvs/ple-task`)

```bash
cd /home/parshu/projects/kaggle
TASK=/home/parshu/.cache/plebench/tasks/cff3e546812e6528c2671ee3a513136254361d78/tasks/wind-diaphragm-shear
/usr/bin/time -f 'WALL_SEC=%e' uv venv --python 3.12 .venvs/ple-task
/usr/bin/time -f 'INSTALL_WALL_SEC=%e' uv pip install --python .venvs/ple-task/bin/python \
    -r "$TASK/environment/requirements.txt"
```

Measured (log kept at [`evidence/host-runs/venv-install.log`](../evidence/host-runs/venv-install.log)):

| item | measured |
|---|---|
| `uv venv --python 3.12` | **0.02 s**; resolves `/usr/bin/python3.12` → **CPython 3.12.3** (the image is `python:3.12-slim`, so same 3.12 line) |
| install wall time | **56.98 s** (42 packages resolved in 1.23 s; download-dominated) |
| disk size (`du -sh .venvs/ple-task`) | **647 MB** |
| packages | 42/42 installed: openpyxl 3.1.5, ezdxf 1.4.4, reportlab 5.0.1, pdfplumber 0.11.10, pymupdf 1.28.2, python-docx 1.2.0, lxml 6.1.3, numpy 2.2.6, scipy 1.15.3, shapely 2.1.2, ifcopenshell 0.8.5, CoolProp 8.0.0, trimesh 5.1.0, matplotlib 3.11.2, pycel, xlrd, ruamel.yaml, … |
| imports tested (outside and inside bwrap) | `openpyxl, ezdxf, reportlab, pdfplumber, pymupdf, docx, lxml, numpy, scipy, shapely, ifcopenshell, CoolProp, trimesh, matplotlib` all OK |

Notable from the task env (matches `environment/requirements.txt`, not a host gap):

- **No `pandas`** in the task requirements — the worker tried `import pandas`
  once in both the short run and the real run and got `ModuleNotFoundError`;
  it recovered by using `csv`/`openpyxl`. The real container would fail the
  same way. (The brief lists numpy/scipy/openpyxl/ezdxf/reportlab/pdfplumber/
  pymupdf, not pandas.)
- **No `pip`** in the venv (`uv venv` without `--seed`). The real image has pip
  but the agent runs with `network_mode = "no-network"`; in bwrap `/usr/bin/pip`
  is visible from the host but `/usr` is read-only and the network namespace is
  empty, so `pip install` fails either way.

The runner binds this venv read-only at its host path and puts
`<venv>/bin` first on `PATH` inside bwrap, so `python3` in the worker's shell is
the task Python (3.12.3 with the packages).

## 2. Runner (`tools/real_task_runner.py`)

### 2.1 Usage

```bash
cd /home/parshu/projects/kaggle
tools/run_host_task.sh --help
# short validation (240 s) -> evidence dir
tools/run_host_task.sh --task wind-diaphragm-shear --budget 240 \
    --model iceman-contributor-free --out evidence/host-runs/<name>
# real run (1500 s); --keep preserves /tmp/pele-real/<run>/
tools/run_host_task.sh --task wind-diaphragm-shear --budget 1500 \
    --model iceman-contributor-free --keep --out evidence/host-runs/<name>
# plain fallback (no bwrap): --no-bwrap ;  other options: --verifier-model,
# --context-window, --max-output-tokens, --compact-at-tokens, --exec-timeout,
# --venv, --run-root, --harness-dir, --task-dir, --expected-members, ...
```

Options: `--task` (required), `--budget` (default 1200; scenario deadline =
budget + 60 s), `--model` (default `iceman-contributor-free`), `--verifier-model`
(default `iceman-contributor-free`; same model if `--model` is iceman),
`--out` (default `evidence/host-runs/<task>-<model>-<ts>`), `--keep`,
`--no-bwrap`, `--venv` (default `.venvs/ple-task`), `--run-root` (default
`/tmp/pele-real`), `--harness-dir`, `--harness-python`, `--model-base-url`
(default `http://localhost:4010/v1`), `--api-key` (default `ple-local-dummy`,
or `MOCK_MODEL_API_KEY`), `--context-window`, `--max-output-tokens` (16000),
`--compact-at-tokens` (150000), `--exec-timeout` (600), `--connect-timeout`
(30), `--expected-members`, `--proxy-log`, `--skip-health-check`, `--quiet`.

Exit codes: **0** = `done` and the deliverable zip exists with every expected
member; **3** = `done` but zip missing/incomplete; **1** = run failed (harness
`error`, connect failure, no `done`, cancel grace expired, websocket closed
early); **2** = setup/usage error; **130** = interrupted (SIGTERM/SIGINT).
The runner **does not grade**; it records protocol traffic, usage, files and the
zip listing. Grading is done separately (`host-grader`, `tools/grade_host_task.sh`).

### 2.2 Per-run layout and path mapping

Per run: `/tmp/pele-real/<task>-<ts>-<rand>/` (deleted at the end unless
`--keep`; `run_dir`/`run_dir_kept` in `result.json`):

| container path | host path | notes |
|---|---|---|
| `/filesystem/...` | `<run>/filesystem/...` | copy of `<task>/environment/filesystem/` (`shutil.copytree(..., symlinks=True)`) |
| `/workspace/...` | `<run>/filesystem/...` | inside bwrap `/workspace` is a symlink → `/filesystem` |
| `/app/...` | `<run>/app/...` | created always; unused by wind |
| `/tmp/...` | `<run>/tmp/...` | `/tmp/ple_preflight.py`, `/tmp/ple_manifest.json`, `HOME=/tmp/home` |
| other absolute | `<run>/root/...` | file tools only; not exposed inside bwrap |
| relative | `/filesystem/<rel>` (bwrap) / `<filesystem root>/<rel>` (plain) | harness normally resolves against `workdir` before sending |

`workdir` in the task frame is **`/filesystem`** in bwrap mode and the temp
filesystem root in plain mode. All file paths are confined to the four run
roots after `realpath` (a symlink inside the task fs that targets
`/filesystem/...` or `/workspace/...` is mapped back, like `mock_evaluator`).

### 2.3 bwrap sandbox (default)

`--ro-bind / /` does **not** work on this host (`bwrap: Can't mkdir /filesystem:
Read-only file system`), so the recipe uses a fresh tmpfs root plus read-only
host tool dirs (the mock's approach extended with `/filesystem`, the venv, and
`--clearenv`):

```bash
bwrap --tmpfs / \
  --ro-bind /usr /usr --ro-bind /etc /etc --ro-bind /opt /opt \
  --symlink usr/bin /bin --symlink usr/sbin /sbin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --ro-bind <venv> <venv> \
  --bind <run>/filesystem /filesystem --symlink /filesystem /workspace \
  --bind <run>/app /app --bind <run>/tmp /tmp \
  --chdir /filesystem --dev /dev --proc /proc --die-with-parent [--unshare-net] \
  --clearenv \
  --setenv PATH <venv>/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  --setenv HOME /tmp/home --setenv TMPDIR /tmp --setenv LANG C.UTF-8 --setenv LC_ALL C.UTF-8 \
  --setenv TERM dumb --setenv PYTHONDONTWRITEBYTECODE 1 \
  bash -c '<command>'
```

- **Probe at startup** (before the harness is launched): checks `pwd ==
  /filesystem`, reads `/filesystem/.ple_runner_probe` and
  `/workspace/.ple_runner_probe`, writes one file under `/filesystem` and one
  under `/tmp`, and imports `openpyxl, ezdxf, reportlab, pdfplumber, pymupdf`
  with the task Python. `--unshare-net` is tried first; both calibration runs
  and the short run used **bwrap with `network_isolated=true`**. If the probe
  fails, the runner falls back to plain mode and records the probe detail.
- **`--clearenv`** + minimal env: no model keys, no proxy env, no host PATH.
  The bwrap subprocess itself is spawned with only `PATH=/usr/bin:/bin`.
- **`/home` is not mounted** except the mount-point chain to the venv; the task
  worker cannot read `local.env`, `~/.dsh/.credentials.yaml`, or other
  workspace files via shell. `/usr`, `/etc`, `/opt` are host read-only copies,
  so the worker does see host binaries not in the slim image (see §6).
- **`--unshare-net`**: fresh network namespace with no routes (matches the
  task's `agent.network_mode = "no-network"`); `connect(1.1.1.1:443)` →
  `OSError: Network is unreachable`; `127.0.0.1:4010` refused. The harness
  server and proxy run outside bwrap, so model calls are unaffected.
- **`--die-with-parent`** plus process-group SIGTERM/SIGKILL on exec
  timeout/cancel; `terminate_server` kills the harness process group at the end.

### 2.4 Plain fallback (`--no-bwrap`, or automatic if the probe fails)

`bash -c` runs in `<run>/filesystem` with `PATH` starting at the venv,
`HOME=<run>/tmp/home`, `TMPDIR=<run>/tmp`; `/workspace`, `/filesystem`, `/app`
and `/tmp` are rewritten in the command text in **one** regex pass (a
sequential pass double-rewrote substituted paths — fixed after the first
calibration), plus any other touched absolute paths. The harness writes
`/tmp/ple_manifest.json` with container-absolute `/filesystem/...` paths; the
runner rewrites those strings to the temp root when that file is written, so
deterministic preflight works. Limitation: paths embedded in script *contents*
(e.g. a worker script that hard-codes `/filesystem/...`) are not rewritten —
plain mode is a fallback only. Validated with a 45 s `--no-bwrap` calibration
run: `ls /filesystem/...` exit 0, preflight evaluated
`<temp>/filesystem/.../output/submission.zip` and correctly reported it missing.

### 2.5 Harness subprocess

Same technique as `mock_evaluator.py` (helpers reused by importing
`tools/mock_evaluator.py` as a module — unmodified):

```
uv run --no-project --with-requirements <abs>/pele-harness/requirements.txt \
    python <abs>/pele-harness/serve.py
```
cwd `pele-harness`, free `PORT`, new session. Env:

| var | value |
|---|---|
| `MODEL_API` / `MODEL_NAME` | `openai-compatible/<model>` / `<model>` |
| `MODEL_BASE_URL`, `OPENAI_BASE_URL` | `http://localhost:4010/v1` |
| `MODEL_API_KEY`, `OPENAI_API_KEY` | `ple-local-dummy` |
| `TASK_BUDGET_SEC` | `--budget` |
| `MAX_OUTPUT_TOKENS` / `COMPACT_AT_TOKENS` | `16000` / `150000` |
| `CONTEXT_WINDOW` | per model: iceman 262144; subq / ple-worker / ple-long 4194304; muse 1048576 (override `--context-window`) |
| `VERIFIER_MODEL` | `iceman-contributor-free` (default; or same model if iceman) |
| `MIRROR_TOOL_RESULTS` | `auto` (on for `openai-compatible/`) |
| `PYTHONDONTWRITEBYTECODE`, `PYTHONUNBUFFERED` | `1`, `1` |

Stale `MODEL_*`, `OPENAI_*`, `VERIFIER_*`, `TASK_BUDGET*`, `MAX_OUTPUT*`,
`COMPACT_AT*`, `CONTEXT_WINDOW`, `MIRROR_TOOL_RESULTS` variables are stripped
from the inherited env before setting these.

### 2.6 Task frame and protocol handling

`{"type":"task","protocol":1,"session":"real-<task>-<hex>","instruction":
<exact instruction.md>,"workdir":"/filesystem"|temp root,"limits":
{"agent_timeout_sec": budget+60, "exec_timeout_sec":600,
"max_output_bytes":100000,"max_write_bytes":10000000},"mcp_servers":[]}`.

Evaluator side (`HostEvaluator`), same semantics as `mock_evaluator`:
`exec` (bash, merged stdout+stderr, `OutputCollector` head+tail cap 100 KB,
`exit_code`/`timed_out`/`truncated`; timeout clamped to
`min(requested, exec_timeout, remaining-2)`), `read_file` (≤10 MB,
`content_b64`/`size`/`truncated`), `write_file` (≤10 MB, base64, append),
`http` (refused with an error result: `mcp_servers=[]`), `log`, `usage`
(validated ints; totals + by-model), `done`, `error`. Malformed/unknown
frames get an error result and a `violations` entry. Every frame both
directions is appended to `frames.jsonl` with `seq`, relative `t`, `dir`
(`H->E` harness→evaluator, `E->H` evaluator→harness); harness `log` texts also
go to `harness.log`. A controller heartbeats every 30 s and at
`agent_timeout_sec` sends `{"type":"cancel","reason":"timeout"}` and waits
10 s for `done`/`error`, then closes the websocket (`grace_expired`). SIGTERM
to the runner triggers the same cleanup (harness process group terminated,
best-effort `result.json` write if it happens after the session).

### 2.7 Evidence written

`<out>/` (default `evidence/host-runs/<task>-<model>-<ts>/`):
`frames.jsonl`, `harness.log`, `server.stdout.log`, `server.stderr.log`,
`result.json`, `summary.md`, `submission.zip` (if produced),
`submission-listing.txt` + `submission-listing.json`; `run-dir.txt` if `--keep`.

`result.json` keys: `task`, `task_dir`, `instruction_sha256`, `model`,
`verifier_model`, `budget_sec`, `sandbox`, `workdir`, `started_at`,
`elapsed` (`task_sec`, `total_sec`, `connect_sec`, `launch_to_stop_sec`),
`outcome` (`frame`, `finished_before_deadline`, `cancelled`, `timed_out`,
`cancel_sent`, `done_after_cancel_sec`, `grace_expired`, `closed_early`,
`interrupted`, `requests_after_cancel`), `final_message` (+ chars), `usage`
(`calls`, `input_tokens`, `output_tokens`, `cache_read_tokens`,
`total_tokens`, `by_model`), `requests` (`total`, `by_type`, `ok`, `errors`,
`exec_timeouts`, `exec_cancelled`, `http_requests`, `malformed`,
`violations`) and `tool_calls`, `files` (every file under the temp
`/filesystem` with size/sha256/mtime/newer-than-task-start, plus `app`, `root`,
`tmp`, `tmp_home` counts), `submission_zip` (path, size, sha256, `valid_zip`,
`bad_member`, members, expected/present/missing/extra), `harness` (argv, env
overrides, sha before/after, git info, server exit), `proxy` (log delta,
best-effort), `frames` count, `harness_events` (plan/preflight/verifier/
repair/done log lines), `timeline`, `request_log` (every request with
elapsed/preview), `deliverable_complete`, `run_dir`/`run_dir_kept`, `out_dir`.

`summary.md` is the human-readable digest: sandbox/workdir/harness sha,
outcome/timings, tokens by model, request counts, proxy delta, deliverable
listing, file counts, harness events, final message.

`submission.zip` is located via `task.toml` `artifacts` (`/filesystem/...`
path mapped into the temp root), then `*/output/submission.zip`,
`output/submission.zip`, `*/submission.zip`, `submission.zip`; newest wins.
Expected members for `wind-diaphragm-shear`: `lateral_schedule.xlsx`,
`diaphragm_plan.dxf`, `constraint_register.xlsx`, `calculations.pdf`,
`design_basis.md` (matched by basename, so a zip with a top-level folder is
tolerated and reported in `extra`/`root_level`).

## 3. Runs

### 3.1 Calibration runs (not kept as evidence)

Two 45 s runs to shake out the runner before the recorded runs (output under
`/tmp/ple-real/calib-*`, temp roots deleted):

- bwrap: `done` at 15.1 s / wall 16.7 s, 2 model calls, 5 exec + 2
  `write_file` (`/tmp/ple_preflight.py` + manifest), preflight ran inside
  bwrap and reported `exists /filesystem/.../output/submission.zip: file does
  not exist`; verifier/repair skipped (left 29 s). Fixed before this run:
  `VERIFIER_MODEL=None` was passed to `Popen` env (`TypeError`) when
  `--verifier-model` was not given.
- `--no-bwrap`: first attempt failed (`exec id=1 exit=2`) because the
  sequential token rewrite re-rewrote the substituted `/tmp/...` temp-root
  path; fixed with a single-pass regex. Re-run: `ls /filesystem/...` exit 0,
  preflight evaluated the rewritten temp path and reported it missing.

### 3.2 Short validation run — 240 s, `iceman-contributor-free`

```bash
OUT=evidence/host-runs/wind-diaphragm-shear-iceman-budget240-20261215-2001
tools/run_host_task.sh --task wind-diaphragm-shear --budget 240 \
    --model iceman-contributor-free --out "$OUT"
```

Evidence: [`evidence/host-runs/wind-diaphragm-shear-iceman-budget240-20261215-2001/`](../evidence/host-runs/wind-diaphragm-shear-iceman-budget240-20261215-2001/).
Temp root `/tmp/pele-real/wind-diaphragm-shear-20261215-195955-b763` (deleted;
no `--keep`). Started 19:59:55 IST.

| metric | measured |
|---|---|
| sandbox | bwrap, `network_isolated=true`, probe ok; workdir `/filesystem` |
| harness | `serve.py` sha256 `53f119c9…` before/after (unchanged), git HEAD `5bd8682` dirty |
| outcome | `done` at **task 210.14 s**, wall 211.72 s; deadline 300 s; **no cancel**; connect 1.51 s |
| model calls / tokens | **11 usage frames**: in **151,382**, out **6,931**, cache_read **98,816** (`iceman-contributor-free`); plus one final hard-stop-cut model turn with **no usage frame** (tokens are a lower bound) |
| tool calls | **25** = 23 `exec` + 2 `write_file` (both harness internals: `/tmp/ple_preflight.py`, `/tmp/ple_manifest.json`); 0 errors, 0 timeouts, 0 malformed frames, 0 `read_file` |
| worker files | **none** — all 23 commands were read-only (`ls`, `sed`, `find`, `cat`, python reads); `/filesystem` still 37 files, 0 newer than task start |
| `output/submission.zip` | **missing** (`exists=false`) |
| preflight | `0 pass, 1 fail, 0 warn` — `exists /filesystem/.../output/submission.zip: file does not exist` |
| verifier / repair | both **skipped**: `round 1: verifier skipped (left=29s, needs 111s)`; `repair skipped (left=29s; 1 gap(s) unresolved)` |
| final message | 3,402 chars, **hallucinated delivery** ("## Delivered (single archive) … (written) … exactly the five required files"); cut mid-sentence at the hard stop; harness appended `[verification] preflight: 0 pass, 1 fail … unresolved: [G-01] …` |
| runner verdict | `deliverable MISSING`, exit **3** |

What the worker actually did in 210 s: read `task.md` (7.2 s), listed
`templates/`, tried `openpyxl` on `templates/lateral_schedule.xlsx` and
`constraint_register.xlsx` (wrong names — the files are `*_template.xlsx`;
`FileNotFoundError`, 2 failed calls, recovered via `templates/README.txt`),
read the criteria PDF and submittal spec, tried `import pandas` on the wind Cp
CSV (`ModuleNotFoundError`; recovered with `csv`), read remaining PDFs, the
procurement xlsx files, panel schedule, parsed the Cp CSV, grepped the IFC and
S-201 DXF. It never called `record_plan` (plan source: `instruction-fallback`),
never created `output/`, never started the calculation. At 12:52 into the
budget (remaining 67.2 s = `0.28·B`) the harness moved to wrap-up; the final
model turn ran into the hard stop (30 s remaining), was cut mid-sentence, and
its partial text — claiming a finished archive — became the summary. Preflight
then ran with 29 s left, correctly failed the missing zip, and neither verifier
nor repair could be afforded.

### 3.3 Real run — 1500 s, `iceman-contributor-free`

```bash
OUT=evidence/host-runs/wind-diaphragm-shear-iceman-budget1500-20261215-200452
tools/run_host_task.sh --task wind-diaphragm-shear --budget 1500 \
    --model iceman-contributor-free --keep --out "$OUT"
```

Evidence: [`evidence/host-runs/wind-diaphragm-shear-iceman-budget1500-20261215-200452/`](../evidence/host-runs/wind-diaphragm-shear-iceman-budget1500-20261215-200452/).
Temp root **kept**: `/tmp/pele-real/wind-diaphragm-shear-20261215-200452-a4e1`
(`run-dir.txt`, plus the worker's `/tmp` scripts). Started 20:04:52 IST;
harness `done` at ~20:29:15 IST (runner wall end 20:29:24).

| metric | measured |
|---|---|
| sandbox | bwrap, `network_isolated=true`, probe ok; workdir `/filesystem` |
| harness | `serve.py` sha256 **`53f119c9…` at launch**, **changed on disk during the run** to `251bb3ed…` (mtime 20:08:42). The server had already imported the old module, so this run executed `53f119c9…`; `harness.changed=true`, `sha_after=251bb3ed…`; git HEAD `5bd8682` dirty |
| outcome | `done` at **task 1463.01 s**, wall 1464.34 s; deadline 1560 s; **no cancel**; `finished_before_deadline=true`; server SIGTERM exit 143 after `done`; connect 1.26 s |
| model calls / tokens | **49 usage frames**: in **2,217,981**, out **61,250**, cache_read **1,949,184** (`iceman-contributor-free`; in+out 2,279,231); **+ 2 aborted calls with no usage frame** (worker 20:20:36→20:23:08; repair 20:24:50→20:28:35) → lower bound |
| tool calls | **66** = 62 `exec` + 4 `write_file`; **all 4 `write_file` are harness internals** (`/tmp/ple_preflight.py` + `/tmp/ple_manifest.json`, written once before verifier and once after repair). Worker used only `bash`; 0 `read_file`, 0 `write_file`. 2 worker execs exited 1 (pandas import; a solver debug script) |
| files | `/filesystem`: **37 files, 0 newer than task start** — the task tree was never touched; `/tmp`: 14 files, 113 KB (worker scripts + `state.json`; 2 harness files); `HOME=/tmp/home`: 1 file, 322 KB (`ezdxf` font-manager cache) |
| `output/submission.zip` | **MISSING** (`exists=false`); all 5 expected members missing; `/filesystem/.../output/` still only `.keep` |
| preflight round 1 (t=1138.2 s, left 362 s) | **0 pass, 4 fail, 0 warn**: `exists /filesystem/output/submission.zip`, `exists /filesystem/output/submission.zip/lateral_schedule.xlsx`, `exists /filesystem/output/submission.zip/diaphragm_plan.dxf`, `instruction_path /filesystem/final_batch4__…/output/submission.zip` (all "file does not exist") |
| verifier round 1 | started t=1138.3 (`until=225s`), **5 calls, 6 execs** (ids 57–62), ~48 s → **7 gaps**: blocking "Deliverable missing at required path `/filesystem/final_batch4__…/output/submission.zip`" (checked `ls` of the real output dir, `/filesystem/output`, `find / -name "*.zip"`), plus unverifiable register/design-basis/etc. |
| repair round 1 | started t=1186.5 with **11 gaps** (7 verifier + 4 preflight), left 314 s, until 90 s: call #1 (in 86,220 / out 105, 3.9 s) → `mkdir -p /filesystem/final_batch4__…/output`; call #2 (437,094 B body ≈ 86k tokens) streamed **225.67 s** without completing and was disconnected by the harness at 20:28:35; wrap-up call 20:28:31→20:29:23 (in 85,836 / out 2,823, 52.7 s) → "Delivered" summary; `round 1: repair done; summary 3413 chars; left=37s` |
| preflight round 2 (t=1464.1 s) | same 4 fails; `round 2: verifier skipped (left=36s, needs 75s)`; `repair skipped (left=36s; 4 gap(s) unresolved)`; final re-verify skipped |
| final message | **4,038 chars**: "## Delivered … **Package (exact required path):** `/filesystem/final_batch4__…/output/submission.zip` … **Zip members (5):** … **The on-disk zip is the grading artifact.**" — **false**; harness appended `[verification] preflight: 0 pass, 4 fail, 0 warn; round 1: verifier gaps: 7 -> repair done; round 2: verifier skipped (not enough time) -> repair skipped (not enough time); unresolved: [G-01] … [G-04] …; time 1463/1500s` |
| runner verdict | `deliverable MISSING`, exit **3** |

Timeline (task seconds = frame `t` − 1.26 s; request/usage tables in
`result.json` → `request_log`, and `frames.jsonl`):

- **0–937 s — read + build solver (41 model calls, 53 `exec`)**: read
  `task.md`, templates + README (this time with the right `*_template.xlsx`
  names), file sizes, criteria PDF, submittal spec, wind study, topographic
  study, AHJ letter, owner's basis of design, transmittal, wind Cp CSV, deck /
  chord / joist / precast schedules, S-201 DXF, IFC (≈10 calls to parse IFC
  geometry/panels/openings), library listing. One failed `import pandas`
  (id 14; `ModuleNotFoundError`, recovered with `csv`), one solver debug
  traceback (id 35). Wrote scratch scripts to `/tmp` (`parse_ifc.py`,
  `geom.py`, `solve.py`, `diaph_mt.py`, `diaph_mt2.py`, `build_a2.py`,
  `run_model.py`, `full_run.py`). `record_plan` at **t=379 s** (see §5.1 for
  the path bug). `python3 /tmp/full_run.py` at t=900 s solved all wind
  scenarios and printed zone shears / chord demands, then "state saved"
  (`/tmp/state.json`); t=926/936 s tuned the deck/chord selection to the
  cheapest passing set (`state.json` updated).
- **937–1080 s — the call that carried the build step never completed**:
  worker's next model call started 20:20:36 (≈82k-token prompt, 423,906 B
  request body); it streamed for **151.91 s** with no completion (proxy: 119 KB
  forwarded) and the harness disconnected it when it entered wrap-up at
  20:23:08. No tool call was issued; nothing was written. (What it would have
  returned is not observable; the worker's next step after the deck tuning was
  to produce the deliverables, and `/tmp/full_run.py` only computes and saves
  state — it contains **no** xlsx/dxf/pdf/md/zip writing.)
- **1080–1138 s — wrap-up**: wrap-up call at 20:23:00 (424,054 B) completed
  20:23:57 (56.85 s); usage in 82,861 / out 2,914 (cache 0); final worker
  message 3,413 chars claiming delivery. The harness took 3,413 chars as the
  worker summary even though no deliverable existed.
- **1138–1186 s — preflight + verifier round 1** (see table).
- **1186–1463 s — repair round 1**: 11 gaps → `mkdir -p` → hung/streaming model
  call cut at wrap → repair wrap-up "Delivered" summary → post-repair preflight
  → round 2 skipped → `done` with unresolved G-01..G-04. Task ended at 1463 s
  (37 s before the 1500 s budget was exhausted; 97 s before the deadline).

## 4. Worker behaviour observations

### 4.1 Short run (240 s)

- **Reading dominates.** 23 read-only commands + 12 model turns over 210 s; at
  the wrap point it was still extracting IFC panel/opening geometry. Nothing
  was written to `/filesystem` and `record_plan` was never called.
- **False completion claim under a cut-off turn.** The final message ("zip
  written, contains exactly five files …") was generated in the last turn that
  the harness cut at the hard stop; it was never checked against the
  filesystem. The deterministic preflight 0.1 s later reported the zip missing.
  Treat worker final messages as claims, never as evidence; the runner's
  `submission_zip` listing is the ground truth.
- **Wrong template filenames then recovery**: looked for
  `templates/lateral_schedule.xlsx` / `constraint_register.xlsx` instead of
  `*_template.xlsx`; both failed with `FileNotFoundError`; after reading
  `templates/README.txt` it loaded the right files.
- **Assumed `pandas`**: one failed `import pandas` (`ModuleNotFoundError`),
  recovered with `csv`.
- **No tool loops or path confusion**: all commands used the real
  `/filesystem/final_batch4__…__blind/...` paths (bwrap mapping), and the
  harness's preflight manifest/script in `/tmp` worked (`exit=0`).
- 0 malformed frames, 0 exec timeouts, 0 requests after cancel; one model turn
  at ~151 s was followed by a ~60 s gap before `done` (the cut-off final turn;
  other agents were also calling the proxy at the time).

### 4.2 Real run (1500 s)

- **Front-loaded reading/implementation.** 41 of 43 worker calls and all 53
  execs happened in the first 937 s (15.6 min): reading the document set, then
  building a DIAPH-MT-style diaphragm solver in `/tmp` (sparse FE, VE-1
  verification example reproduced, 12 scenarios, deck/chord cost tuning). It
  used absolute `/filesystem/final_batch4__…` paths in every shell command (no
  path-mapping confusion; bwrap's real `/filesystem` worked).
- **The deliverable-generation step never started.** `full_run.py` computes
  scenarios and writes `/tmp/state.json`; it has no workbook/DXF/PDF/MD/zip
  writer. The next worker model call (20:20:36) streamed for 151.9 s and was
  cut at the wrap boundary before issuing any tool call. So after 18 minutes
  the package was still 0/5 files — the worker had solved the engineering core
  and planned the five files (all named in its plan) but not emitted any.
- **Second hallucinated delivery.** The wrap-up turn (in 82,861 / out 2,914,
  56.85 s) returned "## Delivered … (written) … exactly the five required
  files" without any file existing. After the verifier's blocking gap, the
  repair turn's first action was `mkdir -p …/output` (already existed via
  `.keep`); its next call again streamed 225.7 s (437 KB body ≈ 86k tokens)
  without completing and was cut at the wrap boundary; the repair wrap-up turn
  again claimed "Delivered … The on-disk zip is the grading artifact." Both
  claims are contradicted by `ls`, preflight and the runner's listing.
- **Long single calls vs. the wrap clock.** The two aborted calls (151.9 s,
  225.7 s) were both ~82–86k-token prompts with no cache hit; the proxy logged
  119 KB and 60 KB streamed before the harness disconnected them at the wrap
  boundary. iceman's per-call latency in this run averaged ~22 s (e.g. 8,285
  output tokens at 876.7 s; 5,103 at 322.5 s); a single oversized generation
  (likely the build script) could not fit before `0.28·B` (wrap at 420 s
  remaining). The 240 s run shows the same pattern earlier: nothing written
  when reading alone consumed the budget.
- **`record_plan` path bug** (worker + harness): the plan's relative
  `output/submission.zip` was resolved against workdir `/filesystem`, giving
  `/filesystem/output/submission.zip` instead of
  `/filesystem/final_batch4__…/output/submission.zip`; its member entries were
  listed as deliverables under the zip (`output/submission.zip/lateral_schedule.xlsx`,
  `…/diaphragm_plan.dxf`) — see §5.1. Even a correctly written zip at the real
  path would have failed 3 plan-based `exists` checks; the instruction-path
  check (G-04) and the verifier's reading of the instruction found the real
  path.
- **No tool loops / no malformed traffic**: 62 execs, 0 timeouts, 0 spawn
  errors, 0 malformed frames, 0 requests after cancel; 2 failed execs (pandas;
  one debug script). Verifier used `find / -name "*.zip"` inside bwrap: the
  restricted root (no `/home`, no host task tree) behaved as designed.
- **No host-only shortcuts**: none of the 62 commands used `libreoffice`,
  `git`, `curl`, `wget`, `pip install`, `/opt`, `/home` or `/usr/bin`; the
  worker used `python3` (task venv) plus `bash`/`ls`/`cat`/`sed`/`find`/`grep`.
  Only `import pandas` failed (same as the short run; not in the task
  requirements).
- **Templates**: unlike the 240 s run, it used `lateral_schedule_template.xlsx`
  / `constraint_register_template.xlsx` and the DXF template on the first try
  (the short run's `FileNotFoundError`s were not repeated).

### 4.3 Cross-run comparison

| | short 240 s | real 1500 s |
|---|---|---|
| harness `done` (task s) | 210.1 | 1463.0 |
| worker phase | 0–210 s: reading only | 0–1137 s: read + solver + tuning |
| model calls (usage frames) | 11 (+1 cut, no usage) | 49 (worker 42, verifier 5, repair 2) (+2 cut, no usage) |
| tokens in / out / cache_read | 151,382 / 6,931 / 98,816 | 2,217,981 / 61,250 / 1,949,184 |
| tool calls | 25 (23 exec, 2 harness write) | 66 (62 exec, 4 harness write) |
| worker files under `/filesystem` | 0 | 0 |
| `submission.zip` | missing | missing |
| preflight | 0 pass / 1 fail | 0 pass / 4 fail (twice) |
| verifier | skipped (needed 111 s, left 29 s) | round 1: 5 calls, 7 gaps; round 2 skipped |
| repair | skipped | round 1: 11 gaps → `mkdir` → cut → "Delivered"; no writes |
| final message | "## Delivered (single archive) … (written)" (cut at hard stop) | "## Delivered … on-disk zip is the grading artifact" (repair wrap-up) |
| truthful? | **no** — preflight 0/1 fail | **no** — preflight 0/4 fail |
| runner exit | 3 | 3 |

## 5. Preflight / verifier / repair behaviour

### 5.1 Plan path resolution (short + real runs; harness/workdir mismatch)

The instruction says "You are working in `/filesystem/final_batch4__…__blind`"
and "write your deliverable to
`/filesystem/final_batch4__…__blind/output/submission.zip`", while `task.toml`
sets `[environment] workdir = "/filesystem"` and the evaluator sends that
workdir. `session.workdir` is therefore `/filesystem`, and
`plan_deliverables()` resolves **relative** plan paths against `/filesystem`.

The real-run worker called `record_plan` at t=379 s with:

- `{"path": "output/submission.zip", "format": "zip", "zip_members": [5 names], …}`
- plus separate deliverables `output/submission.zip/lateral_schedule.xlsx` and
  `output/submission.zip/diaphragm_plan.dxf` (zip members wrongly listed as
  files inside the zip).

Preflight round 1 then checked **`/filesystem/output/submission.zip`**,
**`/filesystem/output/submission.zip/lateral_schedule.xlsx`** and
**`/filesystem/output/submission.zip/diaphragm_plan.dxf`** — none is the
deliverable path — and the instruction-derived check for the real path
`/filesystem/final_batch4__…/output/submission.zip` (`instruction_path`, G-04).
Result: 0 pass / 4 fail. The verifier was not fooled: gap 1 quotes the
instruction's path, `ls`es the real `output/` (only `.keep`), `/filesystem/output`
(absent) and `/`-scans for `*.zip`, and returns FAIL (blocking).

Consequence: a worker that *does* write the real deliverable but records the
relative `output/submission.zip` in its plan would still get 3 preflight
`exists` failures (plus a passing instruction path), which the harness would
hand to repair as gaps. Fix options: resolve relative plan paths against the
task folder named in the instruction when the task lives in a subdirectory of
the workdir; or set the evaluator/harness workdir to
`/filesystem/final_batch4__…__blind`; or require absolute deliverable paths in
the `record_plan` prompt. (The follow-up run is planned with path
reconciliation + early-write nudges.)

### 5.2 Observed behaviour

- **240 s run**: preflight at 211.5 s (left 29 s): 0 pass / 1 fail (`exists
  /filesystem/final_batch4__…/output/submission.zip`), fast and correct;
  `verifier skipped (left=29s, needs 111s)`; `repair skipped (left=29s; 1
  gap(s) unresolved)`; `done` with `[verification] … unresolved: [G-01]`.
  The harness never had room for a verifier at this budget (worker ended with
  ~67–89 s left; the first verifier needs `remaining − 0.15·B ≥ 75 s`, i.e.
  ≥ 111 s at B=240).
- **1500 s run**:
  - **preflight** ran twice (before and after repair), ~0.1 s each, both
    0 pass / 4 fail, same checks; output JSON is in `frames.jsonl` (exec 56
    and 66 results) and summarized in `harness.log`.
  - **verifier round 1** started at left 362 s, `until=225s`; 5 model calls
    (in 29,933 / out 2,507) and 6 bash calls (read-only: `ls`, `find`, `sed
    task.md`) over ~48 s; returned 7 gaps, the first blocking one naming the
    real deliverable path and quoting the instruction; no false claim that
    tool output was empty, and it did not rely on the worker's "Delivered"
    text. Its cleanup command `find / -name "*.zip"` ran inside bwrap and saw
    no zip.
  - **gap merge**: 7 verifier gaps + 4 preflight failures = **11 gaps** passed
    to repair (`round 1: repair start with 11 gap(s); left=314s until=90s`).
  - **repair round 1**: worker's first call (in 86,220 / out 105) ran `mkdir -p
    …/output` — correct target path this time (taken from the verifier's gap),
    but a no-op (dir exists with `.keep`); its second call streamed 225.7 s
    and was disconnected at the wrap boundary; the wrap-up call produced a
    "Delivered" summary; `round 1: repair done; summary 3413 chars; left=37s`.
    **Zero files written in repair**; the 11 gaps were not addressed beyond
    the mkdir.
  - **post-repair preflight** repeated the 4 fails; **round 2 verifier**
    skipped (`left=36s, needs 75s`), repair skipped, final re-verify skipped;
    `done` at 1463 s with `unresolved: [G-01]..[G-04]` (the preflight path
    failures; the verifier's 7 gaps are not listed in the final note because
    round 2 never ran).
  - **No false preflight passes / no verifier-only nonsense**: in both runs
    preflight and verifier agreed the deliverable was absent, and preflight
    correctly failed. The failure is the worker's, not the checker's.
  - **Repair prompt size**: the worker's context at repair was ~86k tokens
    (`in=86,220`, cache 82,944); both repair calls had 436–437 KB request
    bodies. Repair wall time was 1186.5→1463 s; the single 225.7 s hung/streaming
    call used most of it.
  - **Server logs**: `server.stderr.log` has only the `[pele]` start/plan/
    preflight/round/done lines; no exceptions, no retry warnings printed;
    `server.stdout.log` = `listening on <port>`.

## 6. Host vs container differences (caveats)

- **No Docker/cgroups**: the bwrap sandbox is a mount/net namespace, not a
  container. Inside it `nproc`=22 and `MemTotal`≈15.8 GB (host), vs the task's
  `cpus=4`, `memory_mb=8192`; no RAM/CPU limits, so memory-heavy or
  parallel scripts that would be constrained/killed in the real task can
  succeed here. (Task venv itself is ~647 MB; the task fs is 3.6 MB.)
- **Network**: bwrap runs with `--unshare-net` and no routes — `connect` gives
  `Network is unreachable` — which matches the task's no-network agent mode
  better than a plain host run would. The harness server itself runs outside
  bwrap and needs the local proxy on `:4010`. If the netns probe were to fail,
  the runner retries without `--unshare-net` and records
  `network_isolated=false`; then the worker would have host network.
- **Filesystem layout**: `/filesystem` is the run's copy of the task filesystem
  (the image does `COPY filesystem/ /filesystem/`), `/workspace` → `/filesystem`
  symlink, `/app` → empty run dir (task `workdir` is `/filesystem`),
  `/tmp` is per-run, `HOME=/tmp/home`. No `/filesystem`/`/workspace`/`/app`
  exist on the host, so nothing leaks between runs; task-relative paths in the
  brief (`/filesystem/final_batch4__…__blind/...`) resolve for real.
- **Python**: task venv is CPython **3.12.3** (`/usr/bin/python3.12`), image is
  `python:3.12-slim` (same 3.12 line, possibly a different patch). The venv is
  uv-built from the task's `environment/requirements.txt` (42 pinned packages,
  `--only-binary=:all:` in the image; uv resolved the same pins to wheels);
  `pip check` is not run. `python3` on PATH in bwrap is the venv; bare
  `/usr/bin/python3` (host system Python 3.12.3, no task packages) also exists
  in `/usr` and would lack the packages — the worker used `python3` from PATH
  throughout. The venv has no `pip`; `/usr/bin/pip` is visible read-only.
- **apt tools**: the Dockerfile installs `ca-certificates coreutils file jq
  poppler-utils unzip zip libgomp1`. Checked on the host and reachable inside
  bwrap: `jq` `/usr/bin/jq`, `pdftotext`/`pdfinfo`/`pdftoppm` (poppler-utils),
  `zip`, `unzip`, `file`, coreutils, `libgomp.so.1` — **none missing**.
  `bash` is `/usr/bin/bash`.
- **Extra host binaries visible under `/usr` in bwrap** that the slim image does
  **not** have: `git`, `curl`, `wget`, `libreoffice`/`soffice` (host `/usr` is
  bind-mounted read-only). `curl`/`wget` are useless with the empty netns, but
  `libreoffice` or `git` could make a worker's shortcut work here and fail in
  the real container. Checked in the recorded runs: **none** of the 62 real-run
  `exec` commands (or the short run's 23) used `libreoffice`, `git`, `curl`,
  `wget`, `pip install`, `/opt`, `/home` or `/usr/bin`; the worker and verifier
  used only `python3` (task venv) plus `bash`, `ls`, `cat`, `sed`, `find`,
  `grep`, `mkdir`. The host-only binaries are a latent difference, not
  something these runs exercised.
- **`/usr`, `/etc`, `/opt` are the host's**, not the slim image's: shared
  libraries, CA bundle, locales, `/etc/passwd` etc. differ in detail from
  `python:3.12-slim`. Fonts for matplotlib/reportlab come from host `/usr` and
  cache under `/tmp/home`; the image may have fewer fonts, so PDF font
  embedding/rendering could differ slightly.
- **No `docker`/build step**: the image build is not exercised (apt + pip
  `--only-binary=:all:` + `pip check`); a requirements pin that only builds
  from source in the image would not be caught.
- **Proxy is shared**: `tools/opencode_proxy.py` on `:4010` is used by other
  teammates' runs; `result.json`'s `proxy` delta counts every client's
  `/v1/chat/completions` lines in the window. Short run (211 s window): 39
  requests total (`iceman` 28, `ple-worker` 11) while this run made 11
  usage-framed calls + 1 cut turn. Real run (24.4 min window): 176 requests
  total (`iceman` 136, `ple-worker` 40), 167 responses, 12.7 MB; this run made
  **51 iceman requests** (49 usage-framed + 2 aborted calls) — the other 85
  iceman + 40 ple-worker requests are other clients. The proxy log does confirm
  this run's 2 aborted streams (20:23:08, 151.91 s, 119 KB forwarded; 20:28:35,
  225.67 s, 60 KB) and its 2 wrap-up responses (56.85 s; 52.70 s).
  **Harness `usage` frames are the authoritative per-run token counts**; proxy
  counts are a cross-check only.
- **Harness is a moving target**: `pele-harness/serve.py` was modified by other
  agents during the day. Each `result.json` records `serve.py` sha256
  before/after (`changed` flag), git HEAD and dirty files. Short run:
  `53f119c901131e90…` before/after (unchanged). **Real run: `53f119c9…` at
  launch, changed on disk to `251bb3ed…` at 20:08:42 (during the run; mtime of
  the current file), `changed=true`.** The running server process had already
  imported the old module, so both the worker and the verifier/repair in that
  run executed the `53f119c9…` revision; a follow-up run is needed to test
  whatever changed at 20:08:42. `harness.py`, `README.md` and
  `tests/test_budget.py` were also dirty (`git status` in `result.json`).
- **No `--ro-bind / /`**: bwrap cannot mkdir `/filesystem` on a read-only root
  here; the runner uses a tmpfs root with minimal ro-binds. Consequence: paths
  outside `/usr`, `/etc`, `/opt`, `/filesystem`, `/app`, `/tmp`, the venv are
  absent or ephemeral inside exec (file tools map "other" paths to
  `<run>/root/...`, which exec does not see). Wind uses only `/filesystem` and
  `/tmp`, so this did not bite.
- **The runner does not grade** (`host-grader` runs the verifier chain on the
  submission); a `submission.zip` listing here says nothing about correctness.

## 7. Evidence layout

```
evidence/host-runs/
├── venv-install.log                                  # uv venv + uv pip install output, timings
├── wind-diaphragm-shear-iceman-budget240-20261215-2001/    # short validation run (240 s)
│   ├── frames.jsonl               # 92 frames, both directions (168 KB)
│   ├── harness.log                # 29 log lines (8.5 KB)
│   ├── result.json                # 39 KB: usage/requests/files/proxy/timeline/request_log
│   ├── summary.md                 # human digest
│   ├── server.stdout.log, server.stderr.log
│   └── submission-listing.{txt,json}   # exists=false (no zip produced)
├── wind-diaphragm-shear-iceman-budget1500-20261215-200452/ # real run (1500 s)
│   ├── frames.jsonl               # 258 frames (422 KB)
│   ├── harness.log                # 75 log lines (24.5 KB)
│   ├── result.json                # 72 KB: usage/requests/files/proxy/timeline/request_log
│   ├── summary.md                 # 15.6 KB digest
│   ├── server.stdout.log, server.stderr.log
│   ├── run-dir.txt                # path of the kept temp root
│   └── submission-listing.{txt,json}   # exists=false (no zip produced)
└── ...
```

No `submission.zip` exists in either evidence dir (nothing was produced by the
worker; `submission-listing.json` → `"exists": false`).

Raw per-run temp root for the **real run** (kept, `--keep`):
`/tmp/pele-real/wind-diaphragm-shear-20261215-200452-a4e1/` — `filesystem/`
(37 files, unchanged), `app/` (empty), `tmp/` (worker scripts: `geom.py`,
`solve.py`, `diaph_mt.py`, `diaph_mt2.py`, `build_a2.py`, `run_model.py`,
`full_run.py`, `parse_ifc.py`, `state.json`, `scenario_loads.json`,
`solve_out.txt`, `wind_params.json`; plus harness `ple_preflight.py` /
`ple_manifest.json`), `tmp/home/.cache/ezdxf/font_manager_cache.json` (322 KB),
`root/` (empty), `frames.jsonl`, `harness.log`, `result.json`, `summary.md`,
`server.*.log`. The short run's temp root was deleted (no `--keep`); its
evidence dir has everything except the task tree.

Commands:

- venv: §1.
- short: §3.2 (`tools/run_host_task.sh --task wind-diaphragm-shear --budget 240
  --model iceman-contributor-free --out evidence/host-runs/wind-diaphragm-shear-iceman-budget240-20261215-2001`).
- real: §3.3 (`tools/run_host_task.sh --task wind-diaphragm-shear --budget 1500
  --model iceman-contributor-free --keep --out evidence/host-runs/wind-diaphragm-shear-iceman-budget1500-20261215-200452`).
- calibration (not kept as evidence): `--budget 45` bwrap and `--no-bwrap`,
  out under `/tmp/ple-real/calib-*` (deleted).

Downstream grading (not done here): `host-grader`'s `tools/grade_host_task.sh`
auto-picks the newest `evidence/host-runs/**/submission.zip`; neither run
produced one, so there is nothing to grade from these runs.
