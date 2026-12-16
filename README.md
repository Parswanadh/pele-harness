# pele-harness: plan → execute → preflight → verify → repair

A PELE submission harness that runs **every task** through the same loop:

1. **Plan + execute** — one worker conversation. The worker is asked to call
   `record_plan` after reading the task and its files (every deliverable's
   path copied exactly from the task statement — including the task folder —
   plus format, required content, and how it will verify it; archive members
   go under `zip_members`, not as separate paths), then executes with full
   tools (shell, file read/write/edit, and the task's MCP apps).
2. **Deterministic preflight** — a stdlib-only checker (`preflight.py`) runs
   in the task container and validates every planned deliverable: existence,
   type (regular file, not a symlink), size, format, zip members, required
   terms, directory freshness, placeholder markers, and missing paths named in
   the task.
3. **Independent verification** — a *fresh, read-only* verifier conversation
   gets the task, the plan, the worker's summary, the preflight report, the
   deliverable listing, and (on re-checks) the previous gap ledger. It opens
   every deliverable itself, recomputes key numbers with code, checks the
   task's stated checks, inspects app state through read-only MCP tools, and
   replies `PASS` or a numbered list of gaps with requirement, evidence and a
   concrete fix. It never sees the worker's reasoning or chain of thought.
4. **Repair** — the gap list is appended to the worker's conversation and the
   worker fixes every gap; the worker's latest summary is kept as the final
   message. The repair prompt leads with *“First priority: make every missing
   deliverable exist at its exact path (use the state, scripts and calculations
   already in /tmp or elsewhere); do not redo analysis before the files
   exist.”* before the numbered gaps, so a repair window is not spent
   rebuilding analysis while the graded path stays empty.
5. **Re-verify** — after a repair, a fresh verifier re-checks the previous
   gaps against the current files/app state (and looks for regressions). At
   most **two repair rounds** run. A final fresh re-check is attempted after
   the last repair when the budget allows.

The final message is the worker's latest non-empty summary plus a short,
honest `[verification] ...` note (preflight counts, each verifier round's
outcome, unresolved gaps, time). If the worker's summary is empty, the harness
composes one from the plan and the deliverables found. The verifier's text is
never reused as the final message. `solve()` never lets a harness exception
crash a graded task: it returns the best available summary (or a composed
fallback) and logs the traceback to stderr.

## Files

| File | Purpose |
|---|---|
| `serve.py` | Harness implementation and serve entry (`taskbridge.run(solve)`): worker/verifier loop, streaming, retries, compaction, MCP discovery and role filtering, budget scheduler, preflight bridge, gap parsing/merging, repair rounds, final message. |
| `harness.py` | Public orchestration module at the repo root required by the Stage-1 layout. It re-exports `solve`, `run_task`, `Agent`, `Budget`, `role_model`, the ablation helpers (`ABLATION`, `parse_ablation`, `ablation_summary`), and the manifest/gap/final helpers from `serve.py`, and can also be run directly (`python harness.py`). |
| `preflight.py` | Standalone stdlib-only deterministic checker. The harness copies it to `/tmp/ple_preflight.py` in the task container and runs `python3 /tmp/ple_preflight.py /tmp/ple_manifest.json`; it is also usable on the host. |
| `taskbridge.py` | Serve-protocol implementation (verbatim from the sample submissions; do not fork). |
| `submission.yaml` | Model declaration, build command, serve command, and `env` (owned outside this harness implementation; see config below). |
| `tests/test_preflight.py` | 76 stdlib-only tests: valid/corrupt zip, docx/xlsx/pptx, pdf, ifc, py, json, csv, md placeholders, symlinks, missing files, 90/95 MiB limits, directory freshness, instruction paths, nested archive-member folding (zip and office), workdir-scan fallback, manifest errors, non-mutation. Proves corrupt inputs fail. |
| `tests/test_budget.py` | 81 tests: effective budget math, v2 phase shares/wrap floors/thresholds, verifier/repair gating, local-only role overrides, per-role model/effort/tools, mirror toggle, ablation switch parsing/plan gating/disabled-state note wording, worker nudge gating/scheduling/prompt text, checkpoint-preflight evidence (composition incl. warn-only/zero-pass, summary extraction, missing/all-pass/warn/disabled paths, verifier exclusion), archive-member flattening and instruction-path reconciliation, `record_plan` feedback notes, repair-prompt priority line, compaction threshold, plan/manifest fallback, verifier reply parsing/dedupe (incl. fixed/resolved recap filtering), final message composition, `harness.py` re-exports. |
| `README.md` | This file. |

Copied sample code keeps its Apache-2.0 header; the harness is Apache-2.0.

## Plan and deliverable manifest

`record_plan` is a worker-only tool that does not touch the filesystem. Its
schema is:

```json
{"deliverables": [{"path": "files/model.ifc", "format": "ifc",
                   "required_content": ["..."], "verification": ["..."],
                   "required_terms": ["IFCWALL"], "zip_members": ["..."]}],
 "approach": "string", "constraints": ["..."], "risks": ["..."]}
```

The last plan the worker records is stored in memory (`Agent.plan`) — never
written to `/app` or the task container. The preflight manifest is built from
it:

* **Plan deliverables**: relative paths resolve against `session.workdir`;
  `kind` is `dir` when the path ends in `/` or the format is a directory/folder
  word (archive/office paths are always files), otherwise `file`.
  `required_terms`, `zip_members`, `required_content` and `verification` pass
  through.
* **Archive members are flattened**: a plan path with an ancestor ending in
  `.zip`, `.docx`, `.xlsx` or `.pptx` (e.g.
  `/filesystem/output/submission.zip/lateral_schedule.xlsx`) is never a
  standalone deliverable. If the archive is itself a plan deliverable, the
  remainder is appended to its `zip_members` (deduped); if the archive is not
  a deliverable, the nested entry is skipped. Either way the harness logs
  `plan: flattened nested path <p> -> member of <archive>` (with a suffix when
  the entry is skipped). When the plan lists only members and the task
  statement names the archive, the archive path is added from the task
  statement and the members attach to it.
* **Instruction-path reconciliation**: the task statement's path is
  authoritative. A plan deliverable whose basename matches a non-reference
  task-statement path with the same basename (e.g. the plan says
  `/filesystem/output/submission.zip` while the task says
  `/filesystem/<task-folder>/output/submission.zip`) is moved to the
  instruction path, keeping its format/required_content/verification fields
  and attached members. The harness logs
  `plan: reconciled <old> -> <new> (instruction path)`. When several
  instruction paths share the basename, the chosen candidate is the one whose
  parent directory exists (when visible to the harness process), then an
  existing file, then the deepest task folder, then the longest shared
  directory prefix, then instruction order. The preferred instruction path is
  always present in the manifest; any other colliding candidate is not forced
  in. If a basename matches only a reference-like input path, the plan path is
  left unchanged.
* **`record_plan` feedback**: the worker sees corrections immediately in the
  tool result — `plan recorded; note: reconciled deliverable <old> to <new>`
  (plus `flattened nested path …` / `added deliverable …` notes when
  applicable). With no matching instruction path the answer stays the plain
  `plan recorded`. The recorded plan (`Agent.plan`) is left raw; normalization
  runs when the manifest is built.
* **No plan (or a plan with no usable deliverables)**: absolute paths named in
  the task under the workdir or a known deliverable root (`/app/files/`,
  `/filesystem/`, `/app/output/`, `/app/tools/.apps_data/`) become deliverables
  when they have a deliverable-like extension; the known deliverable
  directories become directory deliverables. Reference/input/spec-like paths
  (`/app/data/...`, `/app/input/...`, `/app/spec/...`, `/tmp/...`, ...) are
  only reported as instruction paths, never guessed to be deliverables. A
  task-statement path nested under an archive (e.g. `out/submission.zip/x.py`)
  is folded into its archive path: the archive becomes the instruction path
  and fallback deliverable, with the remainder in its `zip_members`.
* **Manifest-less fallback (in preflight)**: when the manifest has no
  deliverables and no instruction paths, preflight scans the workdir for
  regular files created/modified since `task_started` and checks up to 25 of
  them. No new files means no checks, so a no-op task ("do not create any
  files") is not turned into a failure, while a simple "write hello.txt" task
  still gets deterministic exists/size/format checks even if the worker never
  called `record_plan`.

Instruction paths are handled conservatively in preflight: a missing planned
deliverable fails through its own `exists` check; a missing instruction path
that is deliverable-like, under the workdir, and not reference-like fails as
`instruction_path`; ambiguous/out-of-workdir/reference-like missing paths are
warnings only. A missing path the plan lists never needs a second failure.

The harness process cannot see the task container's `/filesystem`/`/app`
filesystem, so reconciliation is basename-driven (the task statement is
authoritative); the parent-exists/file-exists probes in candidate selection
only help local runs/tests, while the deepest-task-folder rule decides in
production. Paths are kept POSIX and relative paths resolve against
`session.workdir`.

## Preflight checks (`preflight.py`)

CLI: `python3 preflight.py MANIFEST.json`, manifest
`{workdir, task_started, deliverables, instruction_paths}`. Inputs are checked
in the task container; `/tmp` is used for the script and manifest, never
`/app`. The script never imports third-party packages, never executes a
deliverable, and never modifies a file.

* **Exists/type**: regular file, not a symlink (symlinked deliverables are not
  graded); directories must be real directories. `kind` mismatches fail.
* **Size**: 0 bytes fails; `>= 90 MiB` warns; `> 95 MiB` fails (artifact limit).
  Files over 95 MiB skip format/hash work.
* **zip**: valid archive, non-empty, CRC `testzip()`, no absolute/`..`/
  backslash member paths, no duplicate or case-colliding names; optional
  `zip_members` (exact, `.../member`, or unique-basename match).
* **nested archive-member paths** (`out/submission.zip/member.xlsx`, or the
  same under a docx/xlsx/pptx) are folded into the archive before checking,
  even if a manifest still contains them unflattened: when the archive is a
  checked file deliverable the remainder becomes a `zip_members` expectation
  on it and the nested path is never emitted as a standalone `exists` check;
  when the archive is not a manifest deliverable the nested path is skipped
  with a `nested_archive_path` **warning**, never a failure. Nested
  instruction paths are folded the same way; the archive path itself is still
  checked by the conservative instruction-path rule when it is missing.
* **docx/xlsx/pptx**: valid zip plus `[Content_Types].xml` and
  `word/document.xml` / `xl/workbook.xml` + at least one sheet /
  `ppt/presentation.xml`; `required_terms` are searched in extracted XML text;
  optional `zip_members` are checked as archive members like for zip.
* **pdf**: `%PDF-` header and `%%EOF` in the last 1 KiB.
* **ifc**: starts with `ISO-10303-21;`, contains `END-ISO-10303-21;`; a
  missing `IFCPROJECT` is a warning.
* **py**: `compile(text, path, "exec")` in memory (never imported/executed).
* **json**: `json.loads`. **csv**: parseable, at least one non-empty row.
* **md/txt/html/xml/yaml**: non-empty; `TODO`, `TBD`, `FIXME`, `[insert`,
  `lorem ipsum` produce a `placeholders` warning (never a hard fail).
* **unknown format**: non-empty; the first 16 bytes hex (`magic`) is recorded
  and the verifier must inspect it.
* **required_terms** (case-insensitive) are checked in text-like content and
  extracted office/IFC text; for zip/pdf/unknown they are a warning because
  they cannot be checked mechanically.
* **directories**: exist and contain at least one regular file newer than
  `task_started`; up to 20 files are listed.
* **instruction paths**: as described above.

Output is exactly one JSON object on the last stdout line:
`{"ok": bool, "checks": [{path, check, status, detail}], "deliverables":
[{path, size, format, sha256, ...}]}`. `ok` is false when any check failed;
warnings do not fail. Exit status is 0 for a normal run and 2 for a
missing/unreadable manifest (JSON error on stdout). A checker crash, timeout,
or manifest error inside the harness is reported as a **warning**, never as a
deliverable failure, so a broken checker cannot zero a task.

Hard (`fail`) checks become gaps for repair; `warn` checks are passed to the
verifier to inspect. Deterministic preflight always runs **before** the
verifier so missing/corrupt files are fixed without spending verifier calls.

## Verifier role and read-only guarantees

The verifier is a new `Agent` in a fresh conversation (only `bash`,
`read_file`, and, if the task has MCP servers, read-only app tools). It does
not get `write_file`, `edit_file`, or `record_plan`; those names are refused in
dispatch even if a model hallucinates them. MCP tools whose names begin with a
mutating verb (`send`, `create`, `update`, `delete`, `remove`, `open`, `close`,
`post`, `put`, `write`, `set`, `add`, `patch`, `assign`, `submit`, `reply`,
`forward`, `archive`, `move`, `upload`, `insert`, `edit`, `modify`, `approve`,
`reject`, `resolve`, `escalate`, `schedule`, `book`, `cancel`) are hidden from
the verifier in direct mode and refused in `mcp_call` in catalog mode; the
number hidden is logged. `mcp_find` only searches the verifier's allowed set.
The worker keeps every mutating app tool so it can perform task-required
actions (send mail, open/close cases, update trackers).

The verifier's loop is bounded to 8 tool rounds and its own deadline; when it
hits the limit or wraps up it is asked for a verdict without tools. The
verifier is told: “List only unresolved gaps; never list fixed items as gaps —
if everything holds, reply exactly PASS.” (re-check and final re-check prompts
repeat that fixed items must not be listed as gaps). Its reply is parsed as
follows: empty reply → no actionable gaps (reported as "empty reply", not
PASS); structured JSON with `gaps`/`verdict`/`checks` → parsed, skipping `gaps`
entries whose `status`/`state`/`fixed` field says fixed/resolved/closed/true
(if every entry is fixed there are no open gaps); numbered list → one gap per
item (labels `requirement:`, `evidence:`, `fix:` are extracted when present),
**except** items explicitly marked fixed/resolved/closed — a leading
`[FIXED]`/`[RESOLVED]`/`[CLOSED]`, `(fixed)`, `FIXED:`, `**FIXED** G-01 …`, a
`Status: fixed`/`State: resolved` line, or a `[FIXED]` marker in the item
headline before the first `—`/`-`/`:` separator. Those recap items are not
open gaps; if every listed item is filtered, the reply is PASS only when it
contains PASS with no negated PASS (otherwise it falls through to the
unstructured-gap rule). Otherwise text containing `PASS` (and no negated PASS
or gap list) → PASS; anything else → one unstructured gap carrying the report
text. Verifier gaps and preflight failures are merged with rough dedupe and
numbered `G-01...` for the repair prompt and final note.

The verifier is told not to create or modify any file or app state. Bash
cannot be hard-sandboxed without blocking the recomputation the verifier needs,
so this is a prompt-level guarantee for `bash` (the read-only MCP filter and
the file-tool refusal in dispatch are enforced in code).

## Budget and phase schedule

`TASK_BUDGET_SEC` (default `3600`) is the target. The effective budget is

```
B = min(TASK_BUDGET_SEC, max(30, session.time_left() - 30))   # when timed
B = TASK_BUDGET_SEC                                            # when untimed
```

`Budget.deadline = monotonic() + B`, and `remaining()` returns the smaller of
`session.time_left()` and `deadline - now`, so the harness never plans work
past the evaluator's deadline. Every phase threshold is "seconds remaining" on
this effective clock. The hard stop is 30 s remaining: ordinary model calls,
`bash`, and MCP calls are cut off so they cannot run inside the last 30 s; the
wrap-up summary call is capped at 240 s and stops at its role's floor.

| Phase | Wraps when remaining | Starts only if | Notes |
|---|---|---|---|
| worker execute | `0.40·B` | — | worker gets 60% of B for work (36 min at B=3600) |
| preflight | — | > 4 s | ≤ 90 s exec timeout |
| verifier round 1 | `0.30·B` | `remaining - until ≥ 75 s` | one fresh verifier; skipped when not affordable |
| repair round 1 | `0.12·B` | `remaining - until ≥ 90 s` | 90 s minimum; ~10.8 min work / ~14.5 min window at B=3600 |
| verifier round 2 | `max(45 s, 0.05·B)` | `remaining - until ≥ 30 s` | fresh re-check with the gap ledger |
| repair round 2 | `45 s` | `remaining ≥ 90 s` | last-resort round |
| final re-check | `max(45 s, 0.05·B)` | `remaining - until ≥ 30 s` | only after a final repair, if affordable |

Examples: with `B = 3600` the worker wraps at 1440 s remaining (36 min of work),
the first verifier at 1080 s (wrap floor 522 s), repair 1 at 432 s (affordable
once at least 522 s remain; wrap floor 210 s), re-verify at 180 s (wrap floor
135 s), repair 2 at 45 s. That gives repair round 1 648 s (10.8 min) of work
between 1080 s and 432 s, or ~14.5 min from the verify wrap to its floor, and
round 2 the last ~3 min. With `B = 1800` the worker gets 18 min (wraps at 720 s),
the verifier at 540 s (wrap floor 306 s), repair 1 at 216 s (affordable once
306 s remain; wrap floor 120 s, i.e. a ~7 min window from 540 s), re-verify at
90 s. With the kit smoke task (`left = 600` → `B = 570`), the worker wraps at
228 s and gets 342 s of work; the first verifier (until 171 s) needs 246 s
remaining, so it is skipped when the worker runs to its wrap threshold and runs
only if the worker finishes early; preflight still runs, and the final summary
fits before the hard stop. A no-op smoke run is therefore fast and never runs a
verifier it cannot afford. A `TASK_BUDGET_SEC` lower than the session's
remaining time is honored as a soft target; a shorter session always caps `B`.

Every role computes its own wrap-up call as
`min(WRAP_UP_SEC, remaining - max(until, stop))`, so a slow summary cannot
starve the next stage when a stage fits, and the verdict/summary always arrives
before the hard stop. `bash` timeouts are capped by `remaining - max(until,
stop)` and the evaluator's `exec_timeout_sec`; MCP calls are capped the same
way.

### Worker early-write checkpoints

A missing deliverable scores 0 even when the task text is otherwise
impressive, so the worker is pushed to get a complete submission on disk
early and is reminded during long work phases:

* **Prompt**: `WORKER_SYSTEM` tells the worker to write a first COMPLETE,
  valid-format version of EVERY deliverable at its exact path early (within
  its first ~20–30 tool calls), even if the numbers are rough — a missing
  deliverable scores 0 while an imperfect complete submission earns partial
  credit — then improve it in place, and to never claim a file was written
  unless it created it at the exact path and verified it with `ls`/`read`.
  This text is independent of `DISABLE_PLAN`.
* **Checkpoints** (worker only, never the verifier): the worker gets at most
  two one-time user-message nudges during its initial work phase (repair turns
  do not repeat them):
  * 45% — when elapsed work time reaches 45% of the worker's work allocation
    or after 20 tool rounds, whichever comes first:
    `Checkpoint: about {X} minutes of your work phase remain. If you have not yet written a complete valid-format version of every required deliverable at its exact path, do that now, then improve it. Do not wait until the end.`
  * 65% — at 65% of the allocation or after 40 tool rounds (earlier than the
    old 75%, so a round-40 nudge lands with ~18 min left at B=3600):
    `Final stretch: about {X} minutes remain for your work. Make sure every required deliverable exists, opens, and is non-empty; fix the most important gaps first.`
  * The schedule is computed in seconds from the **worker allocation**:
    `allocation = start_remaining - work_floor` (the wrap threshold, or the
    hard stop on very short budgets; 2160 s = 36 min at B=3600), so thresholds
    are 45%/65% of the seconds of work left when the worker starts (after MCP
    discovery) and `{X}` is the minutes of work time still left before the
    wrap floor — not wall clock of the whole task.
  * Nudges are appended as plain `user` messages like the wrap-up prompt;
    they are **not** model calls and do not count as tool rounds. At most one
    is appended per check (the latest due checkpoint). A nudge that would
    land with less than 20 s of work time left before the wrap floor is
    logged and dropped, so very short budgets do not get useless late nudges
    and fast smoke/noop tasks never reach a threshold.
  * **Checkpoint preflight evidence** (`CHECKPOINT_PREFLIGHT`, default
    `auto`/on): when a checkpoint is selected and at least 45 s remain on the
    effective clock (and preflight is enabled, i.e. not `DISABLE_PREFLIGHT=1`),
    the worker loop builds the manifest from the **current** plan +
    instruction fallback (no `plan:` notes re-logged) and runs the real
    `preflight.py` in the task container before appending the nudge. Counts
    `P pass, F fail, W warn` and up to two hard failures
    (`check at path: clipped detail`) are folded into the message:
    * with failures — 45%: `… Deterministic preflight at this checkpoint: P pass, F fail, W warn — <first failures>. If any deliverable is missing, stop expanding analysis: write a complete valid-format version of every required deliverable at its exact path NOW (copy paths from the task statement), then continue improving. Do not wait until the end.`; final stretch: `… STOP analysis now and, in your next tool call(s), create or repair every missing deliverable at its exact path (copy the paths from the task statement) using the calculations you already have; verify the files exist and open, then improve if time remains.`
    * all-pass (0 fails **and at least one pass** — a deliverable check actually passed) — `… Deterministic preflight at this checkpoint: P pass, 0 fail — deliverables exist; keep improving content.`
    * 0 passes (nothing resolved to check yet; 0 warn) — `… 0 pass, 0 fail — no deliverables checked yet; write every required deliverable at its exact path if it is missing. Do not wait until the end.`
    * 0 passes with warnings (e.g. only missing reference/out-of-workdir instruction paths warned, so no deliverable check ran) — `… 0 pass, 0 fail, W warn — no deliverables verified yet; write every required deliverable at its exact path if it is missing. Do not wait until the end.` It never claims deliverables exist without a passing check.
    * Logs `worker: nudge preflight: P pass, F fail, W warn` for each
      checkpoint that ran it. If the checker is unavailable (crash, timeout,
      manifest/script warning result), the plain nudge is kept and
      `worker: nudge preflight unavailable: <detail>` is logged. Each
      checkpoint runs preflight at most once (the checkpoint is marked fired
      first); the `/tmp/ple_preflight.py` and `/tmp/ple_manifest.json` scratch
      files are simply overwritten by the next preflight. The extra checker
      run is bounded by the same 90 s timeout and usually takes a few seconds;
      it is also skipped when `DISABLE_PREFLIGHT=1`.
  * Logged as `worker: nudge checkpoint appended (tool_rounds=…, work_left=…s): …`
    / `worker: nudge final_stretch appended …` (or `skipped`), so evidence
    JSON/frames show whether, when and with what preflight evidence the
    reminders fired.
  * `WORKER_NUDGE=auto` (default) or `1` enables them for the worker;
    `WORKER_NUDGE=0` disables them (e.g. for a baseline that wants no worker
    nudges). `CHECKPOINT_PREFLIGHT=auto` (default) or `1` enables the
    preflight evidence; `0`/false disables it (plain nudges only). Checkpoint
    preflight is off when `WORKER_NUDGE=0`, and the verifier never gets nudges
    or checkpoint preflight regardless of the values.

## Tools and MCP

* **Worker**: `bash`, `read_file` (optional 1-based `offset`/`limit`),
  `write_file` (with `append`), `edit_file`, `record_plan` (returns
  `plan recorded`, plus `; note: …` corrections when paths were reconciled to
  the task statement or archive members flattened), plus the task's MCP
  tools.
* **Verifier**: `bash`, `read_file`, plus read-only MCP tools (or
  `mcp_find`/`mcp_call` in catalog mode).
* **MCP discovery**: servers are started concurrently (max 4 at a time) inside
  a 45 s total budget with a 20 s per-server timeout; a dead, slow or invalid
  server is logged and skipped, never fatal. Direct function tools are offered
  when the schema JSON is ≤ 40,000 chars and the total tool count is ≤ 128;
  otherwise the prompt lists the servers and `mcp_find`/`mcp_call` are added.
  The worker's discovered registry is reused by all verifiers in the task
  (no duplicate discovery), filtered per verifier.
* **Streaming/retries/compaction**: every model call streams; retries cover
  `408/409/429/5xx`, connection errors, mid-stream errors and streams without a
  finish reason, with backoff `5/15/30/60/120 s` and `Retry-After` honored when
  it fits before the reserve (a multi-hour `Retry-After` stops retrying and
  wraps up instead of sleeping). The 400 remedy chain (context → compact, token
  parameter fallback, effort drop, output shrink, Responses API switch),
  provider-field preservation, Claude cache marks, and compaction (trim old
  results → notes → unread trim) are inherited from `custom-openai`.
* **CONTEXT_WINDOW**: seeds `Agent.context_window` before any 400. With a known
  window, `COMPACT_AT_TOKENS` is honored as the compaction trigger (clamped so
  the output ceiling still fits), so `COMPACT_AT_TOKENS=150000` on a 4M-token
  window compacts at 150k rather than at the old `window/4` floor. A
  context-full 400 still teaches the window when the env var is absent.
* **Per-role models**: `Agent` takes `model`/`effort`; usage frames and
  `cache_control` marking use the agent's own model. `role_model("verifier")`
  honors `VERIFIER_MODEL` only when `MODEL_API` starts with
  `openai-compatible/`; for a `google-cloud/<id>` entry every role uses
  `MODEL_NAME` (the sponsor key works only for the declared model).

### Local-dev tool-result mirror (`MIRROR_TOOL_RESULTS`)

Through the local OpenCode Go proxy, the default worker model (`ple-worker` →
`subq-savant-1.4-free`) receives `role: "tool"` messages as an empty array
(`[]`) — a model/bridge quirk, not a protocol error: the request is accepted
and the harness sends the results correctly (verified with a logging proxy and
direct probes). `iceman-contributor-free` reads tool messages normally.

`mirror_tool_results()` therefore appends each round's tool outputs as a text
`user` message **in addition to** the standard tool messages. This is on by
default only for `openai-compatible/` entries (`MIRROR_TOOL_RESULTS=1`/`0`
forces it on/off) and is off for `google-cloud/<id>`, so Stage 2 sends the
standard Chat Completions tool protocol unchanged. Local runs use the mirror so
the worker can see command and MCP output (and `record_plan`, `read_file`,
`write_file` results). The mirror is clipped at 20,000 chars per result.

## Ablation switches

For the write-up's ablation table the four pipeline stages can be switched off
independently with environment variables. They are read at import (like
`TASK_BUDGET_SEC`), default to the full pipeline, and change nothing else: the
budget scheduler, streaming/retries, compaction, MCP handling, worker summary
and final-message composition stay the same. Set the variables in the harness
environment (e.g. exported before `host_smoke.sh`, or in `submission.yaml`
`env` for an ablation build).

| Variable | `=1` disables | Effect |
|---|---|---|
| `DISABLE_PLAN` | plan stage | `record_plan` is not offered in the worker's tool list and is not mentioned in the worker prompt; a hallucinated `record_plan` call returns `error: record_plan is disabled for this run`. The manifest falls back to instruction-derived paths and, if there are none, the preflight workdir scan. |
| `DISABLE_PREFLIGHT` | deterministic preflight | `run_preflight` is never called (`preflight = None`, no preflight gaps, no preflight `/tmp` writes). Logs `preflight disabled (DISABLE_PREFLIGHT=1)`; the final note says `preflight: disabled (DISABLE_PREFLIGHT=1)`; the verifier is told the report is disabled rather than shown an empty pass. |
| `DISABLE_VERIFY` | verifier calls | No verifier runs in any round and no final re-verify runs; preflight (and repair, if enabled) still drive the loop. Logs `verifier disabled (DISABLE_VERIFY=1)`; rounds report `verifier disabled`; a repair that follows a preflight failure is not marked "not re-verified". |
| `DISABLE_REPAIR` | repair turns | After plan + worker + preflight + verify, no gap list is sent back to the worker; the loop goes straight to the final gate/compose and reports any gaps as `unresolved`. Rounds report `repair disabled`. |

Truthy values are `1`, `true`, `yes`, `on` (case-insensitive); unset, `0`,
`false` and anything else leave the stage enabled. The active configuration is
logged once at task start, so run logs / frames / evidence JSON record it:

```
ablation: plan=on preflight=on verify=on repair=on
```

Ladder mapping used for the ablation table:

| Config | Env vars | Stages active |
|---|---|---|
| A0 (baseline) | `DISABLE_PLAN=1 DISABLE_PREFLIGHT=1 DISABLE_VERIFY=1 DISABLE_REPAIR=1` | worker loop + budget only (custom-openai-style, with the `[verification]` note showing disabled stages) |
| A1 | `DISABLE_PREFLIGHT=1 DISABLE_VERIFY=1 DISABLE_REPAIR=1` | plan |
| A2 | `DISABLE_VERIFY=1 DISABLE_REPAIR=1` | plan + preflight |
| A3 | `DISABLE_REPAIR=1` | plan + preflight + verify |
| A4 (default) | (none) | plan + preflight + verify + repair (+ re-verify) |

Examples:

```bash
# A0 host smoke (worker loop only)
DISABLE_PLAN=1 DISABLE_PREFLIGHT=1 DISABLE_VERIFY=1 DISABLE_REPAIR=1 tools/host_smoke.sh smoke
# A2 (plan + preflight, no verifier/repair)
DISABLE_VERIFY=1 DISABLE_REPAIR=1 tools/host_smoke.sh deliverable
# A4 (default)
tools/host_smoke.sh all
```

With `DISABLE_VERIFY=1` and repair enabled, preflight failures still drive
repair; with `DISABLE_PREFLIGHT=1` and verify enabled, verifier gaps drive
repair. With `DISABLE_REPAIR=1`, gaps found by preflight and/or the verifier
are reported as `unresolved` in the final note and no worker repair turn runs.
`tests/test_budget.py` covers switch parsing, the plan-tool/prompt gating, the
disabled-state wording in the final note, and the `ablation:` summary line;
the A0–A4 ladder and the repair/verify combinations were also exercised
end-to-end with the host mock during development (see Tests). The early-write
language in the worker prompt is always present (it is part of the worker
role); set `WORKER_NUDGE=0` as well if a baseline should have no loop
reminders either.

## Environment variables and configuration

| Variable | Default | Meaning |
|---|---|---|
| `MODEL_NAME` | — | Model id sent on calls (e.g. `ple-worker` locally, `claude-opus-5-5` in Stage 2). |
| `MODEL_API` | — | Full declared `model_api`; gates local-only overrides (`openai-compatible/`). |
| `MODEL_BASE_URL`, `MODEL_API_KEY` | — | OpenAI-compatible endpoint and key (set by the evaluator/kit). |
| `TASK_BUDGET_SEC` | `3600` | Target budget; capped by `session.time_left() - 30`. |
| `MAX_OUTPUT_TOKENS` | `32000` | Output ceiling per call (auto-lowered if the endpoint refuses it). |
| `COMPACT_AT_TOKENS` | `150000` | Compaction prompt threshold (honored with a known window; clamped to fit). |
| `CONTEXT_WINDOW` | unset | Context window in tokens, seeded before the first call. |
| `REASONING_EFFORT` | per model | Overrides the default (`max` for Claude/GLM/GPT-6/DeepSeek-V4, `high` otherwise). |
| `VERIFIER_MODEL` | unset | **Local only**: verifier model override, honored only for `openai-compatible/` entries. Remove before final submission. |
| `MIRROR_TOOL_RESULTS` | `auto` | Local-dev tool-result mirror; `auto` = on for `openai-compatible/`, off for `google-cloud/`. |
| `DISABLE_PLAN`, `DISABLE_PREFLIGHT`, `DISABLE_VERIFY`, `DISABLE_REPAIR` | unset (all stages on) | Ablation switches; `=1` (or `true`/`yes`/`on`) disables that stage. See "Ablation switches". |
| `WORKER_NUDGE` | `auto` | Worker early-write checkpoints: `auto` or `1` = on for the worker only, `0` = off; the verifier never gets nudges. See "Worker early-write checkpoints". |
| `CHECKPOINT_PREFLIGHT` | `auto` | Fold deterministic preflight counts/failures into worker checkpoint nudges: `auto` or `1` = on, `0` = off (plain nudges); off when `WORKER_NUDGE=0`; never for the verifier. See "Worker early-write checkpoints". |
| `PYTHONDONTWRITEBYTECODE` | — | Set `"1"` in `submission.yaml` so the read-only `/opt/harness` gets no `__pycache__` writes. |

### Local dev configuration (current `submission.yaml`)

`model_api: openai-compatible/iceman-contributor-free`,
`MODEL_BASE_URL` supplied by `--model-base-url http://localhost:4010/v1`,
`VERIFIER_MODEL: iceman-contributor-free`, `TASK_BUDGET_SEC: "3600"`
(host smoke scripts pass a smaller budget), `MAX_OUTPUT_TOKENS: "16000"`,
`COMPACT_AT_TOKENS: "80000"`, `CONTEXT_WINDOW: "262144"`,
`PYTHONDONTWRITEBYTECODE: "1"`. Local dev needs the workspace proxy
(`tools/opencode_proxy.py` on port 4010; outside this entry). The harness never
reads `artifacts/`, grader files, or dev reference files; local runs are a
shakedown only.

### Final (`google-cloud/<id>`) configuration

Switch `submission.yaml` to the chosen `google-cloud/<id>`, remove
`model_base_url` and `VERIFIER_MODEL`, keep `TASK_BUDGET_SEC`,
`MAX_OUTPUT_TOKENS`, `COMPACT_AT_TOKENS` (per model; e.g. `400000–500000` for a
1M window, `90000` for gpt-oss) and `CONTEXT_WINDOW`, and keep
`PYTHONDONTWRITEBYTECODE: "1"`. All roles then run `MODEL_NAME`; the mirror is
off; `role_model` ignores `VERIFIER_MODEL` even if it is left in the
environment.

**Artifacts rules**: committed `artifacts/` must be exported by `eval/run.py`
from this harness running the declared model (`model_api` in `submission.yaml`
must match what the harness calls). Do not hand-edit `artifacts/` or generate it
with free models; the harness itself never reads or writes `artifacts/`.

## Running tests

From the harness directory (stdlib only; no model endpoint or container
needed):

```bash
python3 -m py_compile serve.py preflight.py harness.py tests/test_preflight.py tests/test_budget.py
python3 tests/test_preflight.py     # 76 tests, ~10 s (includes 90/96 MiB fixtures)
python3 tests/test_budget.py        # 81 tests, <1 s
```

The preflight tests build fixtures in a temp directory and run the real
`preflight.py` as a subprocess, exactly as the harness does in the task
container. Every corrupt-format fixture asserts a `fail` status and
`ok is False`; valid fixtures assert `pass`; placeholder and oversized files
assert warnings; symlinks, missing files, directory freshness, instruction
paths, nested archive-member folding (zip and office), the workdir-scan
fallback, manifest errors, and non-mutation are covered.

Host-side end-to-end checks (outside the entry) used during development:
`tools/mock_evaluator.py` / `tools/host_smoke.sh` from the workspace start
`serve.py` as a subprocess and speak the serve WebSocket protocol against a
temp task directory with the local proxy (no Docker); `kit check` runs the real
smoke/MCP/cancel stages in Docker.

## Evidence and dev runs

Raw evidence lives in `pele-writeup/` at the repository root (copied from the
workspace): `figures/` (architecture, score-vs-cost, failure breakdown, cover),
`evidence/failures.csv` (triaged failure incidents), `evidence/runs/` (per-run
results + meta wrapped for the figure scripts; 38 runs), `evidence/host-runs/`
and `evidence/host-grade/` (host-side bwrap runs and independent re-grades),
`evidence/runs_index.json`, `notes/` (verification records). The Kaggle writeup
text itself is submitted on Kaggle; `pele-writeup/writeup.md` (source copy) is
deliberately not committed so the commit SHA in its header can name the commit
that contains everything else (harness, `submission.yaml`, `artifacts/`,
evidence and figures).

**Official Docker dev runs** (`eval/run.py`, local proxy, harness `914d870`,
local-dev `submission.yaml`; worker/verifier `iceman-contributor-free`, judge
`ple-judge` = `subq-savant-1.4-free`). v1 = 2,400 s, old shares; v2 = 3,600 s,
shares 0.40/0.30/0.12/0.05. All 17 non-world dev tasks have a valid v2/v2c run:
9 scored, 8 zero, mean over 17 = 0.121 (one trial each; sum 2.058864):

| Task | v1 (2,400 s) | v2/v2c (3,600 s) | artifact |
|---|---|---|---|
| roof-deck-design | 0.000 | **0.174** | submission.zip (repair r1) |
| cooling-water-flush-plan | — | **0.164** | submission.zip (worker; repair improved) |
| seismic-diaphragm-shear | **0.229** | **0.165** | submission.zip (repair zipped 5 worker files) |
| division-26-specifications | — | **0.126** | submission.zip |
| mv-conveyance-study | — | **0.114** | submission.zip |
| landscape-sheet-revision | — | **0.429** | submission.zip (docx) |
| fire-test-validation-memo | — | **0.413** | submission.zip (docx memo) |
| frame-extension-method | — | **0.352** | submission.zip |
| eor-review-corrections | — | **0.122** | submission.zip (7 files); judge: 34 items mean_p 0.306, register recall 0.647, precision 1.0, plan cost $167k, 8 bundles, 11 days |
| data-hall-mep-routing | 0.000 | 0.000 | solution.py (`ERR_CLASH`: 348 clashes) |
| data-hall-device-takeoff | — | 0.000 | submission.zip (placeholder quantities) |
| heat-rejection-life-cycle-cost | — | 0.000 | none (no archive) |
| data-hall-mep-routing-offset | — | 0.000 | solution.py (`ERR_VALIDATE`, unit-inconsistent IFC) |
| wind-diaphragm-shear | 0.000 | 0.000 | none (worker+repair built in /tmp; summary claimed "Delivered (best-effort)") |
| lv-cable-sizing | — | 0.000 | none (summary claimed "Delivered (final)") |
| foundation-strategy | — | 0.000 | none (summary claimed "Delivered (verified)") |
| data-center-site-model | — | 0.000 | model.ifc (grader `EXTRACTION_FAILED`: 7/7 bodies missing) |

First attempts of the last five tasks hit free-tier HTTP 429 after 8-9
concurrent workers (retry-after up to 16,586 s; `retry_after` 16,492-16,586) or
a host DNS outage (502 `gaierror`); they were retried in fresh runs (`*-v2c`,
`foundation-v2d`) after the quota reset with no 429s. The 5 rate-limited first
attempts are recorded as `crash_timeout` rows in `evidence/failures.csv`; the
retries produced the outcomes above and are the runs counted in the mean.

Host re-grades of the roof, cooling and seismic v2 artifacts reproduce the
Docker rewards (roof/cooling byte-identical; seismic identical score fields).
`artifacts/` carries 13 of 29 task folders (all 13 non-world folders that have
a deliverable; 12 world tasks unmeasured; wind/lv-cable/foundation no
deliverable; heat none).

**Cross-model.** `subq-savant-1.4-free` with `MIRROR_TOOL_RESULTS=auto` and an
iceman verifier: `roof-deck-design` 2,400 s -> 0.100 at 1.30 M tokens (iceman:
0.195 at 2.44 M); `wind-diaphragm-shear` 900 s -> 0.000 (0 files), 2,400 s ->
0.000 at 2.05 M (no archive). `muse-ember-1.1-free` only passed a probe.

**World tasks (12).** Not measured. `emergency-spillway-check` and
`les-mesh-resolution` were attempted: their 9.3 GB images build (~40 min) with
`docker build --network host` (default container bridge measured 38 KB/s vs
3 MB/s host), but Harbor's per-trial `docker compose build` over that bridge
failed (`RuntimeError: Docker compose command failed`), so no world trial
completed. Scripts/notes: `notes/official-v2-runs.md`.

**Host-side runs** (`tools/run_host_task.sh` + `tools/host_grade.py`, bwrap):
`wind-diaphragm-shear` 240 s / 1,500 s -> 0.000; `roof-deck-design` clean
2,400 s ladder A0/A1/A2/A3/A4 = 0.000/0.000/0.000/0.000/**0.195** (A4 worker
wrote the archive; verifier 6 gaps -> repair r1 -> 7 gaps; single trial each);
v1 1,800 s ladder (revision-confounded, kept for audit only) A0 0.000,
A1 0.179, A2 0.000, A3 0.000, A4 0.193.

**Coverage limits.** 12 world tasks are unmeasured and marked "not run" in
Figure 3; two were attempted and blocked by the Docker bridge above.
`artifacts/` has 13 of 29 task folders. Artifacts came from the documented
local free model (`openai-compatible/iceman-contributor-free` worker/verifier;
judge `ple-judge` = `subq-savant-1.4-free`; landscape, fire-test and eor were
scored by that judge). The final commit switches `model_api` to
`google-cloud/claude-opus-5-5` and removes local-only overrides, as the
overview permits; that changes the harness digest and `kit` reports it as a
warning. Sponsor-model access was blocked (no GCP billing; free-tier quota 0),
so no target-model dev runs were possible. Host-vs-Docker reward equality is
shown for three tasks (roof, cooling, seismic), not all.

## Known limitations and risks

* **Free-model local dev**: `ple-worker` (`subq-savant-1.4-free`) is blind to
  `role: "tool"` outputs through the local proxy (the mirror compensates);
  `iceman-contributor-free` verifies well but is nondeterministic — the same
  smoke task passed cleanly and once produced a false gap claiming tool outputs
  were empty. The harness keeps `final_message` honest (`unresolved` /
  `not re-verified`) rather than trusting a summary.
* **One verifier at a time**: the design prefers a single fresh verifier per
  round over parallel fan-out for reliability on free endpoints and to stay
  inside the egress proxy's memory limit. Up to three verifier conversations
  can run over a task (round 1, round 2, final re-check), each bounded to 8
  tool rounds and its deadline.
* **Verifier `bash` is not sandboxed**: the verifier is instructed not to
  create/modify files or app state, and file-write tools/mutating MCP tools are
  enforced read-only in code, but `bash` could technically write; the prompt
  forbids it and the verifier's commands are visible in `session.log`.
* **Read-only MCP filter is a name heuristic**: unusual mutating tool names
  that do not start with a listed verb are not hidden. Worker MCP calls are
  logged so the verifier can inspect the same state.
* **Preflight warnings vs failures**: placeholder markers, missing
  `IFCPROJECT`, oversized-but-under-95 MiB files, and unverifiable
  `required_terms` (zip/pdf/unknown) are warnings; the verifier decides. A
  missing reference-like path named in the task is a warning, not a failure; a
  missing deliverable-like path under the workdir is a failure. Extra files the
  task did not ask for are not checked when a plan or instruction paths exist.
* **Workdir scan fallback** only triggers when the manifest has no deliverables
  and no instruction paths; it checks up to 25 new files and skips hidden/tool
  directories. A worker that writes scratch files into the workdir in a
  plan-less task can have them checked as deliverables.
* **Plan drift**: the manifest is built after the worker's first run from the
  last `record_plan`; a plan change during repair does not rebuild the manifest
  (the verifier still checks the task as written).
* **Path reconciliation is basename-driven**: because the harness process
  cannot stat the task container, a plan deliverable is reconciled whenever its
  basename matches a non-reference task-statement path, regardless of whether
  the plan path happens to exist. If the task names two same-basename paths
  and the plan names a third, only the preferred candidate is used/added
  (existing parent, existing file, deepest task folder, shared prefix,
  instruction order); other colliding candidates are left to the instruction
  path rule. Reference-like paths (`/input/`, `/data/`, `/tmp/`, …) are never
  reconciliation targets.
* **Tiny budgets**: with `B < 75 s` the `0.40·B` wrap threshold falls below
  the 30 s hard stop, so ordinary work stops at the hard stop and the worker
  may finish without a summary; the final message then falls back to the plan
  and deliverables. The harness never exceeds the session's own deadline.
* **Checkpoint preflight cost**: each worker checkpoint nudge (at most two per
  task) may run `preflight.py` inside the task container before the reminder is
  appended; the run is bounded by the normal 90 s checker timeout, usually
  takes a few seconds, and is skipped below 45 s remaining, when
  `CHECKPOINT_PREFLIGHT=0`, when `WORKER_NUDGE=0`, or when
  `DISABLE_PREFLIGHT=1`. It only reads files, overwrites the same `/tmp/ple_*`
  scratch paths, and never becomes a failing gap by itself.
* **No task-ID branches or hard-coded answers/paths**: all manifest, preflight,
  and verifier logic is generic (task text, plan JSON, file extensions,
  deliverable directory roots). The local proxy, `MIRROR_TOOL_RESULTS`, and
  `VERIFIER_MODEL` are local-dev only; Stage 2 uses the declared
  `google-cloud/<id>` model for every role.
