# Host-side harness test — mock evaluator (no Docker)

Author: `mock-eval-dev`, 2026-12-15 ~19:10–20:10 IST. Scope: run
`pele-harness/serve.py` as a host subprocess (no Docker, no task container),
speak the serve protocol as the evaluator, and check the deliverable files.
Only these files were added: [`tools/mock_evaluator.py`](../tools/mock_evaluator.py),
[`tools/host_smoke.sh`](../tools/host_smoke.sh), and this note. `serve.py`,
`preflight.py`, `harness.py`, `taskbridge.py`, `ple/`, `local.env`, and the
profile were not edited; nothing was committed. Raw runs: `/tmp/pele-host-smoke/`.
Frozen confirmations: commit `5bd8682` (`serve.py` `c90356e4`) at 19:46–19:54,
commit `3fc6d0c` (`serve.py` `53f119c9`, ablation switches) at 19:55–20:10,
commit `d854329` (`serve.py` `251bb3ed`, worker checkpoint nudges) at 20:10–20:22,
and commit `20c5f61` (`serve.py` `9cb6a1a9`, `preflight.py` `833078e0`, path
normalization) at 20:41–20:52. `29323a5` then changed only `submission.yaml`
local-dev env (`TASK_BUDGET_SEC=2400`, `COMPACT_AT_TOKENS=80000`,
`CONTEXT_WINDOW=262144`); harness code hashes are unchanged. Commit `15d7b3d`
(`serve.py` `94a63944`, fixed-gap parser/prompt) was verified at 21:25–21:30
(parser + fake-model end-to-end; no real-model host_smoke rerun — the latest
real host evidence is 20:47–20:52 on `9cb6a1a9`/`833078e0`). Harness v2
(commit `1809728`, `serve.py` `ae78dd89`, `submission.yaml` `7457bdb2`, base
`15d7b3d`) restores `TASK_BUDGET_SEC=3600` and changes phase shares, nudge
fractions, checkpoint preflight and the repair prompt; verified at 21:49–22:00
with `host_smoke.sh all` 4/4 and a live nudge-with-preflight probe (see the v2
section below). Follow-up commit `914d870` (`serve.py` `a6e79db6`) fixes the
warn-only zero-pass nudge wording; independently checked at 22:04–22:08
(81+76 unit tests, 17 direct message cases, real-preflight component check).

## How to run

```bash
cd /home/parshu/projects/kaggle
tools/host_smoke.sh                 # smoke, deliverable, noop
tools/host_smoke.sh all             # + cancel
tools/host_smoke.sh smoke           # one scenario; extra args pass through
tools/host_smoke.sh cancel --cancel-after 15
# direct, same invocation host_smoke uses:
ple/.venv/bin/python tools/mock_evaluator.py --scenario deliverable
```

`host_smoke.sh` checks `http://localhost:4010/health`, starts
`tools/opencode_proxy.py` from `local.env` if it is down, verifies
`GET /v1/models` with the gate key (`ple-local-dummy`; override with
`MOCK_MODEL_API_KEY`), then runs each scenario. The mock picks a free port,
launches the harness and waits up to 20 s for its WebSocket. It runs under
`ple/.venv/bin/python` (has `websockets`; it does **not** have `openai`), so the
harness server is launched with
`uv run --no-project --with-requirements pele-harness/requirements.txt python serve.py`
(cwd `pele-harness`) — or `pele-harness/.venv` / `ple/.venv` if either gains
`openai`; `--harness-python` overrides. Harness env:
`PORT`, `MODEL_API=openai-compatible/ple-worker`, `MODEL_NAME=ple-worker`,
`MODEL_BASE_URL=http://localhost:4010/v1`, `MODEL_API_KEY=ple-local-dummy`,
`OPENAI_*`, `TASK_BUDGET_SEC=900`, `MAX_OUTPUT_TOKENS=8000`,
`COMPACT_AT_TOKENS=150000`, `CONTEXT_WINDOW=4194304`,
`VERIFIER_MODEL=iceman-contributor-free`, `PYTHONDONTWRITEBYTECODE=1`,
`PYTHONUNBUFFERED=1` (`MIRROR_TOOL_RESULTS` is left to the harness default
`auto`, i.e. on for `openai-compatible/`).

Run dir (`/tmp/pele-host-smoke/<scenario>-<ts>-<rand>/`): `frames.jsonl` (all
frames both ways), `result.json` (verdict, assertions, usage, requests, files,
server exit, hashes), `server.stdout.log`, `server.stderr.log`, `host_smoke.log`,
`task/` (the workdir), `tmp/` (per-run `/tmp`), `root/` (other absolute paths).

## Frozen revision (tested independently twice) — c90356e4

Hashes: `serve.py` `c90356e4b4ea6dd90a13d3913f02cfaca4e5c520c6496811414bafa1db1a1d2b`,
`preflight.py` `16b2b84ddaa23e773ef392de2e9514807031ccd3a0e68f0166e8d45a6ca8b0e2`,
`harness.py` `390616c10689e07c58cea1fb8e23ec5c1c43732917c5c5f275d9474a39434f0e`.
`tools/host_smoke.sh all` was run by harness-dev at 19:46–19:50 and independently
by me at 19:51:25–19:53:51 (sha before == after in every `result.json`; no
mid-run change warning). **All four scenarios PASS, no gaps, no repair rounds:**

| scenario | my run (task time / tokens in-out / reqs) | harness-dev's run |
|---|---|---|
| smoke | PASS 43.16 s / 10007-2236 / 10; `hello.txt`; preflight 4 pass (workdir scan); verifier round 1 PASS; final `done\n\n[verification] preflight: 4 pass…; round 1: verifier PASS` | PASS 48.83 s / 9926-1738 / 9; same shape |
| deliverable | PASS 23.72 s / 12588-931 / 10; both files; preflight 7 pass (workdir scan; `plan: none` in this run); verifier PASS | PASS 32.42 s / 16248-1273 / 11; `record_plan` + 8 preflight checks; verifier PASS |
| noop | PASS 50.03 s / 5831-2242 / 8; no files; preflight 0; verifier PASS; final `DONE\n\n[verification] … verifier PASS` | PASS 114.84 s / 8907-4563 / 11; same |
| cancel | PASS 22.02 s / 1556-163 / 1; cancel at 20.01 s after task; `done` 2.01 s after cancel; final `(stopped: time is up)`; 1 exec + 1 model call in flight | PASS 22.05 s / 1556-117 / 1; cancel at 20.02 s; `done` 2.03 s after |

My run dirs: `smoke-20261215-195125-dj9jjE`, `deliverable-20261215-195210-R5jA6x`,
`noop-20261215-195235-GuZ0dH`, `cancel-20261215-195327-7iByFf`.
Harness-dev's: `smoke-20261215-194644-Ikkkmz`, `deliverable-20261215-194734-ZL0j9D`,
`noop-20261215-194809-S5q4ZL`, `cancel-20261215-195006-3ls1eJ`. A second
concurrent smoke (`smoke-20261215-195130-gF34ev`, 80.42 s, 16564-3278, 12 reqs)
also PASSed on `c90356e4`. Smoke preflight output (my run, frame exec id=4):
`workdir_scan` pass ("scanned 1 regular file(s)… 1 new since the task start:
hello.txt") + `exists` + `size` (6 bytes) + `format` (`txt: non-empty text`).

## Ablation revision — commit `3fc6d0c` (serve.py `53f119c9`)

Hashes: `serve.py` `53f119c901131e9033875d3a4acfacd4b83256b288a9433343a8db5182ab5cd6`,
`harness.py` `0d8c31af…`, `preflight.py` `16b2b84d…` (unchanged), `tests/test_budget.py`
`892122c5…`. `DISABLE_PLAN` / `DISABLE_PREFLIGHT` / `DISABLE_VERIFY` /
`DISABLE_REPAIR` default off; each stderr log has
`[pele] ablation: plan=… preflight=… verify=… repair=…`.

- **Default 4/4 PASS** (harness-dev 19:55–19:58 and 20:00–20:02; independently by
  me 20:03:56–20:07:02, 11 runs total): smoke 42.87 s / 12090-2225 / 12 reqs /
  preflight 4 pass; deliverable 27.44 s / 12795-1153 / 11 reqs; noop 85.53 s /
  12852-3535 / 15 reqs / preflight 0; cancel 22.03 s / 0-0 / 0 reqs (done 2.01 s
  after cancel); verifier round 1 PASS in all, no gaps, no repairs; every
  stderr log has the `plan=on preflight=on verify=on repair=on` line. My cancel
  run launched on `53f119c9` and saw `serve.py` change to `f62f294d` mid-run
  (warning; the other three had before == after).
- **Independent ablation ladder on the exact frozen commit**: because the
  workspace moved on to worker-nudge edits after 20:07, I materialized commit
  `3fc6d0c` into `/tmp/frozen-3fc6d0c/` (`git show 3fc6d0c:…`; hashes verified
  equal to the values above) and ran `tools/host_smoke.sh <scenario>
  --harness-dir /tmp/frozen-3fc6d0c` with the switches. Every run had
  `serve.py` sha before == after == `53f119c9` and no mid-run warning:

| run | scenario | verdict | task time | tokens in/out | calls / models | reqs | evidence |
|---|---|---|---|---|---|---|---|
| A0 all off | smoke | PASS | 7.56 s | 3821/212 | 3 · ple-worker only | 2 (2 exec) | no tmp/preflight/verifier; `ablation: plan=off preflight=off verify=off repair=off`; final `done\n\n[verification] preflight: disabled (DISABLE_PREFLIGHT=1); round 1: verifier disabled; time 7/209s.` |
| A1 preflight+verify+repair off | deliverable | PASS | 15.39 s | 10109/647 | 5 · ple-worker only | 4 (2 exec, 2 write) | no tmp; plan recorded; `plan=on preflight=off verify=off repair=off`; verifier disabled |
| A2 verify+repair off | deliverable | PASS | 8.00 s | 5308/321 | 3 · ple-worker only | 6 (2 exec, 4 write) | tmp has manifest+preflight; preflight 7 pass; `plan=on preflight=on verify=off repair=off`; no iceman calls |
| A3 repair off | deliverable | PASS | 24.12 s | 12467/925 | 4 ple-worker + 3 iceman | 11 (7 exec, 4 write) | tmp has manifest+preflight; preflight 7 pass; verifier round 1 PASS; `plan=on preflight=on verify=on repair=off` |

Run dirs: `smoke-20261215-200816-S1lyuK`, `deliverable-20261215-200826-YVkowO`,
`deliverable-20261215-200843-Q8w4oE`, `deliverable-20261215-200853-OxdaVv`.
The switches change behavior exactly as labelled (A0: no plan/preflight/verify,
only 2 execs; A2: no verifier model calls; A3: iceman verifier runs and PASSes).
A1/A2 request/time counts differ from harness-dev's own runs (2 reqs/6.7 s and
7 reqs/18.4 s) because the free models are nondeterministic; structure matches.
`plan: none` still occurs on some runs (A2/A3 used the workdir-scan fallback, 7
pass); A1's worker did record the plan.
- **After 20:07** the workspace `serve.py` moved on to uncommitted worker
  checkpoint-nudge edits (`cd345b4f` → `251bb3ed`; `tests/test_budget.py` also
  modified) and was **not** tested here. The ablation commit is `3fc6d0c`; rerun
  `tools/host_smoke.sh all` after the nudge work is frozen and committed.

## Worker-nudge revision — commit `d854329` (serve.py `251bb3ed`)

Hashes: `serve.py` `251bb3ed…`, `tests/test_budget.py` `74a01b41…`, `README.md`
`5ec980f0…`; `preflight.py` `16b2b84d…`, `harness.py` `0d8c31af…`,
`tests/test_preflight.py` `21da1d28…` unchanged. Committed as `d854329`
("worker early-write prompt + 45%/75% checkpoint nudges + tests (56)",
20:18:06). Nudges: worker only, at 45%/75% of the worker's work allocation or
tool rounds 20/40; logged as `worker: nudge <kind> appended|skipped
(tool_rounds=…, work_left=…s)`; a due nudge with `work_left <
NUDGE_MIN_LEAD_SEC=20` is skipped.

- Default 4/4 PASS: harness-dev 20:10:44–20:12:40 (smoke 44.11 s / 10967-2002 /
  9 reqs / preflight 4; deliverable 18.68 s / 8642-846 / 8 / preflight 7; noop
  56.62 s / 9824-2624 / 12 / preflight 0; cancel 22.02 s / 1640-141 / 2), no
  nudges, verifier PASS. My independent run 20:16:24–20:18:08: 4/4 PASS, sha
  before==after `251bb3ed` in all, no warnings: smoke 27.32 s / 6203-1333 / 7
  reqs; deliverable 23.76 s / 10729-1055 / 10; noop 23.63 s / 4227-1045 / 6;
  cancel 22.05 s / 0-0 / 0; verifier PASS everywhere, nudge logs 0 (workers
  finish well before 45% and below 20 tool rounds). Dirs:
  `smoke-20261215-201624-h6oVn3`, `deliverable-20261215-201653-5g9k1x`,
  `noop-20261215-201718-nu57NA`, `cancel-20261215-201744-FfpVEv`.
- Live nudge probes on `251bb3ed` (my runs):
  - `tools/host_smoke.sh cancel --timeout 120 --cancel-after 50` (B=90, 45% ≈
    29.2 s): at t≈46.1 s after 2 tool rounds, `worker: nudge checkpoint skipped
    (tool_rounds=2, work_left=15s)` — correct skip (<20 s lead); cancel 50.01 s,
    done 2.01 s later; PASS; 4455/1985 tokens, 2 reqs; dir
    `cancel-20261215-201826-CJefjv`.
  - `tools/host_smoke.sh cancel --timeout 240 --cancel-after 90` (B=210, 45% ≈
    68 s): at t≈69 s after 4 tool rounds, `worker: nudge checkpoint appended
    (tool_rounds=4, work_left=80s): Checkpoint: about 1 minutes of your work
    phase remain…`; cancel 90.02 s, done 2.0 s later; PASS; 11562/2796 tokens,
    4 reqs; dir `cancel-20261215-201947-jZXl5A`. Both the appended and the
    near-deadline-skip paths are exercised live.
  - Cosmetic nit: at `work_left=80 s` the text is "about 1 minutes"
    (`worker_nudge_minutes`→1, template always "minutes"); suggest "1 minute".
  - The 75% / round-20 / round-40 triggers and `WORKER_NUDGE=0` are covered by
    harness-dev's fake-model sim and the 56 budget unit tests, not by my host
    runs (our scenarios are too short and <20 tool rounds).

## Path-normalization revision — commit `20c5f61` (base `d854329`; `serve.py` `9cb6a1a9`, `preflight.py` `833078e0`)

Hashes at test time (then uncommitted working tree; committed afterwards as
`20c5f61`): `serve.py` `9cb6a1a9…`, `preflight.py` `833078e0…`,
`tests/test_budget.py` `9d6e504d…`, `tests/test_preflight.py` `cdcd0cd9…`,
`README.md` `7c8398d2…`; `harness.py` `0d8c31af…` and `taskbridge.py`
`2f157660…` unchanged; diff vs `d854329`: serve.py +478/−27, preflight.py
+145/−7, tests +293/+162, README +78/−11. Change: plan path normalization
(flatten `.zip/.docx/.xlsx/.pptx/<member>` onto the archive's `zip_members`;
reconcile plan paths by basename to non-reference instruction paths; add a
preferred instruction path; log `plan: reconciled …` / `plan: flattened nested
path …`; `record_plan` returns a reconcile note) and preflight folding nested
archive-member instruction paths / checking office `zip_members`. Tests 64
budget + 76 preflight; deterministic fake-model replay `/tmp/sim_pathfix.py`
(not host); the real wind-diaphragm task was not rerun. `29323a5` afterwards
changed only `submission.yaml` env (see above); harness code unchanged.

- `tools/host_smoke.sh all` on the working tree: harness-dev 20:41:53–20:45:10
  4/4 PASS (smoke 82.66 s / 13422-3312 / 10 reqs / preflight 4; deliverable
  24.61 s / 8968-1068 / 8 reqs / preflight 7; noop 76.89 s / 9811-3814 / 12
  reqs / preflight 0; cancel 22.01 s / 1727-427 / 1 req), sha before==after
  `9cb6a1a9` in all; verifier PASS, no gaps/repairs, no nudges. Dirs:
  `smoke-20261215-204153-3Y9w1J`, `deliverable-20261215-204318-Tz7kNC`,
  `noop-20261215-204344-ik5eKz`, `cancel-20261215-204502-XWnAWY`.
- My independent run 20:47:03–20:52:07: 4/4 PASS, sha before==after `9cb6a1a9`
  in all, no warnings: deliverable 39.89 s / 13661-1382 / 11 reqs (`plan:
  none`, preflight 7 pass, verifier PASS); noop 97.31 s / 13602-3925 / 12 reqs
  (preflight 0, verifier PASS); cancel 22.03 s / 0-0 / 0 reqs (cancel 20.02 s,
  done 2.01 s later); smoke 136.82 s / 47296-6801 / 22 reqs — **round 1 false
  gap + repair** (see findings: the verifier called
  `/tmp/.../task/hello.txt` an "extra file outside the requested location";
  repair round removed/recreated `/app/hello.txt`, checked inodes and
  `findmnt`; round 2 PASS; final explains the bind mount). All four scenarios
  emit `plan: none`, so **no `reconciled`/`flattened` logs occur in these host
  runs**; the nested/mismatched path shapes are covered only by the unit tests
  and `/tmp/sim_pathfix.py`. Dirs: `smoke-20261215-204703-y1kpN8`,
  `deliverable-20261215-204922-8kwBt8`, `noop-20261215-205004-Eh0c40`,
  `cancel-20261215-205143-6XEUQR`.

## Fixed-gap parser/prompt revision — commit `15d7b3d` (base `29323a5`; `serve.py` `94a63944`)

Hashes at test time (working tree; committed during the checks as `15d7b3d`):
`serve.py` `94a63944…`, `tests/test_budget.py` `70158f30…`, `README.md`
`e484928b…`; `preflight.py` `833078e0…`, `harness.py` `0d8c31af…`,
`tests/test_preflight.py` `cdcd0cd9…` unchanged; diff vs `29323a5`: serve.py
+145/−13, tests +173, README +21/−10; `submission.yaml` `c75ca42a…` and
`taskbridge.py` `2f157660…` unchanged. Change: numbered verifier items marked
fixed/resolved/closed (`[FIXED]`, `**[FIXED] …**`, `FIXED:`, `(fixed)`,
`[RESOLVED]`, `Status: fixed`/`State: resolved`, or a bracket marker before the
headline's first `—`/`-`/`:` separator) are dropped by `gap_from_item`/
`parse_verifier_reply`; all-fixed items are PASS only when the reply contains
PASS and no negated PASS (else the unstructured-gap fallback applies); JSON
`gaps` entries with fixed/resolved/closed/true status fields are skipped (an
all-fixed list yields no open gaps, but unverified/failed `checks` still
surface); verifier prompt says "List only unresolved gaps; never list fixed
items as gaps…"; re-check/final prompt wording tightened.

- **Independent parser checks** (`/tmp/parser_check.py`, 20 cases, run on
  `94a63944`): all 20 pass. Covered: roof-deck recap shape → `[]`;
  `[RESOLVED]` / `[CLOSED]` / `**FIXED**` / `FIXED:` / `(fixed)` / `Status:
  fixed` / `State: resolved` / `G-01 [FIXED]:` all → `[]`; all fixed with
  lowercase "All checks pass." → `[]`; mixed fixed+open in either order → only
  open; real gaps whose text says "not fixed" or mentions `[FIXED]` after a
  colon stay gaps; negated PASS with only fixed items → gap; all fixed with no
  PASS → gap (documented fall-through); `not PASS` → gap; `PASS` → `[]`; JSON
  all fixed + stale `GAPS` verdict → `[]`; JSON all fixed + unverified check →
  check surfaces; JSON mixed → only open; `fixed:false` / `status:open` /
  `fixed:"false"` stay gaps; `{"gaps":[],"verdict":"GAPS"}` → unstructured gap;
  JSON all fixed + `verdict:"FAIL"` → `[]`. Residual heuristic limits: a
  headline marker *after* the first separator (`G-01 — [FIXED] …`) is not
  recognized (stays a gap), and a fixed-items recap that contains no PASS word
  falls through to a gap; the prompt now asks for exactly `PASS` / only
  unresolved items.
- **Independent fake-model end-to-end run through the mock** (no real model
  tokens): scripted OpenAI-compatible SSE fake on `127.0.0.1:4071`
  (`/tmp/fake_llm.py`); worker script: write `WRONG` → "done" → (repair) write
  `HELLO` → "done again"; verifier round 1: one open gap; round 2:
  `Gaps\n1. **[FIXED] G-01 — hello.txt contains HELLO** …\nPASS`. Ran
  `mock_evaluator.py --scenario smoke --model-base-url http://127.0.0.1:4071/v1`
  against the base copy `/tmp/frozen-29323a5` (`serve.py` `9cb6a1a9`) and the
  fixed working tree (`94a63944`):

| run | serve.py | model calls (worker/verifier) | requests | preflight | verifier round 2 | final message |
|---|---|---|---|---|---|---|
| base `29323a5` | `9cb6a1a9` | 8 (5/3) | 11 (write_file 8, exec 3) | 3× 4 pass | `gaps: 1 — Gaps 1. **[FIXED] G-01 …**`; then `round 2: repair start`, `verifier final re-check: PASS` | `… round 1: verifier gaps: 1 -> repair done; round 2: verifier gaps: 1 -> repair done; final re-verify: verifier PASS` |
| fixed `94a63944` | `94a63944` | 6 (4/2) | 8 (write_file 6, exec 2) | 2× 4 pass | `PASS`; no round-2 repair, no final re-check | `done again\n\n[verification] preflight: 4 pass, 0 fail, 0 warn; round 1: verifier gaps: 1 -> repair done; round 2: verifier PASS; time 0/209s.` |

  Both runs: mock assertions all pass, `hello.txt` = `HELLO\n`, no extra files,
  sha before == after in each `result.json`; fake usage 960/160 (base) vs
  720/120 (fixed). The fix removes the round-2 repair, the final re-check, one
  worker call, one verifier call, and one preflight cycle (2 `write_file` + 1
  `exec`) for the recap shape. Dirs: `fake-fixedgap-base`, `fake-fixedgap-fixed`.

- Not done: no real-model `host_smoke.sh` rerun on `94a63944` (parser/prompt-only
  change; the latest real host evidence remains 20:47–20:52 on `9cb6a1a9` /
  `833078e0`). A real verifier may or may not emit the recap shape; the prompt
  change should make it rarer.

## Harness v2 — phase shares, 45%/65% nudges, checkpoint preflight (commit `1809728`, after `15d7b3d`)

Hashes at test time (uncommitted working tree; committed during the checks as
`1809728`): `serve.py` `ae78dd89…`,
`tests/test_budget.py` `23700b37…`, `README.md` `d00316c5…`,
`submission.yaml` `7457bdb2…`; `preflight.py` `833078e0…`, `harness.py`
`0d8c31af…`, `tests/test_preflight.py` `cdcd0cd9…` unchanged; diff vs
`15d7b3d`: serve.py +293/−26, tests/test_budget.py +698/−85, README.md
+73/−29, submission.yaml +1/−1 (4 files, +1065/−141).

Changes:
- **Phase shares:** `WORKER_SHARE=0.40`, `VERIFY_SHARE=0.30`,
  `REPAIR_SHARE=0.12`, `REVERIFY_SHARE=0.05`; `MIN_REPAIR_WORK_SEC=90` (was
  60); hard stop 30 s, `MIN_VERIFY_SEC=75`, `MIN_ROUND2_SEC=90`,
  `FINAL_MARGIN_SEC=15` unchanged. At B=3600: worker works 36 min (wraps at
  1440 s remaining), verifier until 1080 s (wrap floor 522 s), repair 1 until
  432 s (affordable once ≥522 s remain; wrap floor 210 s), re-verify at 180 s
  (wrap floor 135 s), repair 2 at 45 s. At B=1800: worker 18 min, verifier
  540 s, repair 1 at 216 s (wrap floor 120 s). Smoke B=570: worker wraps at
  228 s (342 s work); first verifier needs 246 s remaining, so it is skipped
  when the worker runs to its threshold and runs when the worker finishes
  early (host noop B=150: worker ended at 145 s, verifier ran 145→45).
- **Nudges:** final stretch at 65% (was 75%), rounds 20/40 unchanged; worker
  allocation at B=3600 is 2160 s (36 min).
- **`CHECKPOINT_PREFLIGHT`** (default `auto`/on): when a checkpoint nudge is
  selected and ≥45 s remain, the worker loop builds the manifest from the
  current plan + instruction fallback (no `plan:` notes re-logged) and runs
  the real `preflight.py` in the task container before appending; counts
  `P pass, F fail, W warn` and up to two failures (`check at path: detail`)
  are folded into the message. Missing deliverable: 45% says “… write a
  complete valid-format version of every required deliverable at its exact
  path NOW (copy paths from the task statement) … Do not wait until the
  end.”; final-stretch says “STOP analysis now and, in your next tool
  call(s), create or repair every missing deliverable at its exact path …”.
  All-pass (≥1 check): “P pass, 0 fail — deliverables exist; keep improving
  content.”; 0 checks: “0 pass, 0 fail — no deliverables checked yet; write
  every required deliverable at its exact path if it is missing. Do not wait
  until the end.” Logs `worker: nudge preflight: P pass, F fail, W warn`;
  unavailable checker keeps the plain nudge and logs `worker: nudge preflight
  unavailable: <detail>`. Off with `CHECKPOINT_PREFLIGHT=0`, `WORKER_NUDGE=0`,
  `DISABLE_PREFLIGHT=1`; never for the verifier; each checkpoint preflights at
  most once.
- **Repair prompt:** starts with “First priority: make every missing
  deliverable exist at its exact path (use the state, scripts and calculations
  already in /tmp or elsewhere); do not redo analysis before the files exist.”
  before the numbered gaps.
- **`submission.yaml`:** `TASK_BUDGET_SEC` 2400 → 3600 (kept
  `COMPACT_AT_TOKENS=80000`, `CONTEXT_WINDOW=262144`,
  `MAX_OUTPUT_TOKENS=16000`).

Validation on `ae78dd89`:
- `python3 -m py_compile` OK; `tests/test_budget.py` 80 tests OK;
  `tests/test_preflight.py` 76 tests OK.
- Fake-model sims all pass: `sim_harness`, `sim_ablation`, `sim_nudge`
  (updated to 0.45/0.65 + 2160 s allocation), `sim_pathfix`, `sim_fixedgap`,
  `sim_mcp`, real-MCP stub. New `/tmp/sim_checkpoint.py` (6 scenarios):
  missing deliverable at round 20 → evidence `0 pass, 1 fail — exists at
  <path>: file does not exist` + NOW; all-pass at 45% and 65% → `3 pass, 0
  fail — deliverables exist`; wind-diaphragm shape (wrong plan archive +
  nested members, missing at round 20) → evidence names the reconciled
  instruction path, not the bogus plan path, and `plan: reconciled` appears
  exactly once (checkpoint manifest build did not re-log notes), final
  preflight 4 pass; `CHECKPOINT_PREFLIGHT=0` → plain nudge, no checkpoint
  preflight; `WORKER_NUDGE=0` → no nudge/preflight; flaky checker → plain
  nudge + `worker: nudge preflight unavailable: preflight script produced no
  JSON (exit code 1); output: checker exploded`.
- **Host `tools/host_smoke.sh all`** on `ae78dd89` at 21:44:16–21:46:47:
  4/4 PASS, sha before==after `ae78dd89` in all, no mid-run warning:
  smoke 84.5 s / 12553-4307 / 9 reqs / preflight 4 pass;
  deliverable 37.8 s / 17122-1461 / 11 reqs / plan recorded, preflight 6 pass;
  noop 20.7 s / 4435-852 / 6 reqs / preflight 0;
  cancel 22.0 s / 0-0 / 0 reqs. Verifier round 1 PASS everywhere, no gaps, no
  repairs, no nudges fired (workers finished before 45%; smoke plan line at
  19 s, deliverable at 23 s). Dirs:
  `/tmp/pele-host-smoke/{smoke-20261215-214416-5wzIps,
  deliverable-20261215-214543-9AYOCv, noop-20261215-214623-vMAAjC,
  cancel-20261215-214646-tSJoiY}`.

Not run: a real-model wind-diaphragm task with the new shares/checkpoint
preflight (long; the wind-shape evidence is the fake-model replay + unit
tests). Mock artifacts (dual `/app` + host path) still apply.

**Independent verification** (my runs 21:49–22:00; `serve.py` `ae78dd89`,
`preflight.py` `833078e0`, `harness.py` `0d8c31af`; sha before==after in every
run, no mid-run warning):
- **`tools/host_smoke.sh all`** 21:49:53–21:52:00 → 4/4 PASS: smoke 52.63 s /
  12702-2766 / 10 reqs (`plan: plan` hello.txt at 35 s, preflight 3 pass,
  verifier round 1 PASS); deliverable 21.98 s / 13255-911 / 10 reqs (`plan:
  none`, preflight 7 pass via scan, verifier PASS); noop 23.75 s / 4499-1018 /
  6 reqs (preflight 0, verifier PASS); cancel 22.02 s / 1728-89 / 1 req
  (cancel 20.02 s, done 2.00 s later; worker partial text; PASS). No nudges
  (workers finished before 45%). Dirs: `smoke-20261215-214953-mB8Vof`,
  `deliverable-20261215-215047-M20wwC`, `noop-20261215-215111-XQrPzU`,
  `cancel-20261215-215137-7Qm4Pb`.
- **Live nudge-with-preflight probe**: `tools/host_smoke.sh cancel --timeout
  360 --cancel-after 150` (B=330; worker 45% at elapsed ≈88 s, 65% ≈128 s;
  cancel 150 s; dir `cancel-20261215-215624-2k0KgM`): PASS, 152.0 s,
  39161/6630 tokens, 8 calls (7 worker, 1 verifier), 18 reqs, `memo.md`
  (3,254 words) written before the first checkpoint. **Both** checkpoints
  fired with checkpoint preflight, all-pass branch:
  - t≈114.0 s: `worker: nudge preflight: 3 pass, 0 fail, 0 warn`; `worker:
    nudge checkpoint appended (tool_rounds=3, work_left=85s): Checkpoint:
    about 1 minutes of your work phase remain. Deterministic preflight at
    this checkpoint: 3 pass, 0 fail — deliverables exist; keep improving
    content.`
  - t≈132.6 s: `worker: nudge preflight: 3 pass, 0 fail, 0 warn`; `worker:
    nudge final_stretch appended (tool_rounds=5, work_left=66s): Final
    stretch: about 1 minutes remain for your work. Deterministic preflight at
    this checkpoint: 3 pass, 0 fail — deliverables exist; keep improving
    content.`
  - Frames confirm the mechanics: at each checkpoint the worker wrote
    `/tmp/ple_preflight.py` (59,600 B) + `/tmp/ple_manifest.json` (812 B) and
    ran `python3 /tmp/ple_preflight.py /tmp/ple_manifest.json` once; manifest
    came from the recorded plan (`memo.md`); no `plan:` re-log at checkpoints
    (only the worker-end `plan: plan; deliverables=/app/memo.md(file)…
    elapsed=140s` at t≈142.3 s); each checkpoint preflighted once. Final
    preflight 3 pass, verifier round 1 started at t≈142.5 s, cancel at
    150.01 s, done 2.01 s later.
  - Probes 1–2 missed the nudge: `cancel --timeout 240 --cancel-after 90`
    (B=210) had call 1 end at 47 s and call 2 in flight at cancel (1 call,
    1 req); `--cancel-after 120` had call 1 still in flight at cancel (0
    calls, 0 reqs) — model latency was high and B=210 wraps the worker at 84 s
    remaining, so neither reached a due check after a tool round. The
    missing-deliverable branch was therefore not hit live; covered by
    harness-dev's `/tmp/sim_checkpoint.py` and the direct checks below.
- **Direct unit checks** (`/tmp/checkpoint_msg_check.py`, 12/12 pass):
  `checkpoint_preflight_summary` counts/first-two-failures (`check at path:
  detail`), `preflight_warn` single warn row → `available: False` + detail,
  non-preflight dict → None, 0 checks → `{available: True, 0/0/0, failures: [],
  ok: False}`; plain messages (80 s / 130 s), `available: False` → plain,
  all-pass text, 0-checks text, fail text + `NOW`, final-stretch fail text +
  `STOP analysis now` + two-failure cap.
- Two cosmetic/edge notes: (a) "about 1 minutes" still appears in live nudges
  at `work_left=85 s`/`66 s` (rounds to 1; the known plural nit); (b) a
  warn-only summary (`0 pass, 0 fail, W warn`) composes "0 pass, 0 fail —
  deliverables exist; keep improving content." — misleading if only missing
  reference/out-of-workdir instruction paths warned (reachable when the
  manifest has no deliverables; not hit live). Suggest treating `passes == 0`
  as "no deliverables verified" regardless of warns.

### Follow-up on top of `1809728` — warn-only zero-pass checkpoint message (commit `914d870`)

Hashes at test time (working tree; committed during the checks as `914d870`):
`serve.py` `a6e79db6…`, `tests/test_budget.py` `e8e4fee3…`, `README.md`
`53fd95c8…`; `preflight.py` `833078e0…`, `harness.py` `0d8c31af…`,
`tests/test_preflight.py` `cdcd0cd9…`, `submission.yaml` `7457bdb2…`
unchanged; diff vs `1809728`: serve.py +18/−2, tests/test_budget.py +67,
README.md +5/−4 (3 files, +90/−6). Addresses mock-eval-dev's note (b):
`compose_nudge_message` now treats `passes == 0` as "no deliverables
verified" even when `W warn` rows came from missing reference/out-of-workdir
instruction paths (0 checks keeps the existing "0 pass, 0 fail — no
deliverables checked yet; …"; warn-only gets `0 pass, 0 fail, W warn — no
deliverables verified yet; write every required deliverable at its exact
path if it is missing. Do not wait until the end.`). It says "deliverables
exist; keep improving content." only when at least one check passed and none
failed. The "about 1 minutes" plural nit is left as agreed cosmetic.

Validation: `py_compile` OK; `tests/test_budget.py` 81 tests OK (+1 end-to-end
warn-only checkpoint with the real preflight via a missing reference-like
instruction path, plus compose/summary assertions); `tests/test_preflight.py`
76 tests OK; all fake-model sims pass (`sim_harness`, `sim_ablation`,
`sim_nudge`, `sim_pathfix`, `sim_fixedgap`, `sim_checkpoint`, `sim_mcp`,
real-MCP stub). Host `tools/host_smoke.sh all` on `a6e79db6` at
22:01:28–22:03:25 → 4/4 PASS, sha before==after `a6e79db6` in all, no
mid-run warnings, no nudges: smoke 35.9 s / 10494-1568 / 11 reqs / preflight
4 pass; deliverable 32.8 s / 17283-1319 / 12 reqs / plan recorded, preflight
8 pass; noop 15.9 s / 3367-681 / 5 reqs / preflight 0; cancel 22.0 s / 0-0 /
0 reqs; verifier round 1 PASS everywhere. Dirs:
`/tmp/pele-host-smoke/{smoke-20261215-220128-gRgWfh,
deliverable-20261215-220206-FOf6LU, noop-20261215-220241-aLgsuc,
cancel-20261215-220259-w66a5T}`.

**Independent verification of the follow-up** (mock-eval-dev, 22:04–22:08;
`serve.py` `a6e79db6`, diff vs `1809728` exactly the +18/−2 shown above;
`preflight.py` `833078e0`, `harness.py` `0d8c31af`, `submission.yaml`
`7457bdb2` unchanged; lead committed it as `914d870` during the checks):
- Unit tests run independently from the working tree: `tests/test_budget.py`
  **81 tests OK**, `tests/test_preflight.py` **76 tests OK**.
- `/tmp/checkpoint_msg_check.py` **17/17**: previous 12 plus 0p/0f/2w →
  `0 pass, 0 fail, 2 warn — no deliverables verified yet; …` (and no
  "deliverables exist"); 0p/0f/1w; 2p/0f/1w → `2 pass, 0 fail — deliverables
  exist; keep improving content.`; 0p/1f/1w fail text + NOW; final_stretch
  0p/0f/3w → warn-only (no STOP).
- Real-preflight component check (`/tmp/warnonly_check.py`, actual
  `preflight.py` in a temp task): (1) no deliverables + missing
  `<task>/data/input.csv` → one `instruction_path` **warn** row → summary
  `{0 pass, 0 fail, 1 warn}`, composed message = `…Deterministic preflight at
  this checkpoint: 0 pass, 0 fail, 1 warn — no deliverables verified yet;
  write every required deliverable at its exact path if it is missing. Do not
  wait until the end.` (no "deliverables exist"); (2) existing reference
  input → path skipped → 0 checks → existing `0 pass, 0 fail — no deliverables
  checked yet; …` text; (3) missing deliverable → `exists` fail → `0 pass, 1
  fail, 0 warn — exists at …: file does not exist.` + NOW. All three PASS.
- Host evidence for this follow-up is harness-dev's `all` run on `a6e79db6`
  (4/4 PASS, 22:01:28–22:03:25, sha before==after, no nudges; inspected: smoke
  35.94 s / 10494-1568 / 11 reqs; deliverable 32.78 s / 17283-1319 / 12 reqs /
  plan recorded, preflight 8 pass; noop 15.92 s / 3367-681 / 5 reqs; cancel
  22.03 s / 0-0 / 0 reqs). I did not rerun a live host nudge on `a6e79db6`:
  the diff is message-composition only, and my live checkpoint-preflight probe
  on `ae78dd89` (21:49–22:00, above) remains the live evidence for the v2
  path. "about 1 minutes" still present (cosmetic, agreed).

## Interim revisions (history, superseded by the frozen one)

| scenario | serve.py sha (before → after run) | verdict | task time | tokens in/out | reqs | notes |
|---|---|---|---|---|---|---|
| smoke, custom-openai base | `2346c0a7` → `81539ba5` | PASS | 16.03 s | 7164/565 | 5 | `hello.txt`; changed mid-run |
| deliverable, initial plan-verify | `81539ba5` → `a1f10039` | PASS | 39.32 s | 11837/1551 | 10 | two files; changed mid-run |
| noop / cancel | `a1f10039` / `9ff65125` | FAIL transient | 0.0 s | 0/0 | 0 | mid-edit `NameError: name 'SYSTEM' is not defined` error frame |
| smoke | `5e44d62f` → `e88dc5e2` | PASS* | 109.57 s | 25834/4669 | 17 | false verifier gap; repair skipped; unresolved G-01 in final |
| deliverable | `e88dc5e2` | PASS | 44.07 s | 13614/1779 | 10 | preflight 8 pass; verifier PASS |
| noop | `e88dc5e2` | PASS | 50.09 s | 5663/2434 | 8 | verifier PASS |
| cancel | `e88dc5e2` | PASS | 22.03 s | 0/0 | 0 | cancel at 20.02 s; done 2.01 s later |
| smoke via logging forwarder | `e88dc5e2` | PASS | 91.63 s | 16593/2774 | 13 | verifier PASS; clean final |
| smoke, harness-dev's run | `e88dc5e2` | PASS* | 173.39 s | 49571/6732 | 34 | false verifier gaps; repair summary `[]` |

`*` mock file assertions passed; harness verifier reported gaps. `e88dc5e2`
(19:27:12–19:38) and the base/initial revisions are historical; the frozen
`c90356e4` runs above replace them. All later `result.json` files record the
sha before/after each run and warn if `serve.py` changes mid-run.

Protocol self-test without model calls: a stub harness on `taskbridge` (under
`/tmp/mock-stub/`, not committed) exercised smoke/deliverable/noop/cancel,
`/app`→workdir rewriting in plain mode and bwrap, `/tmp/ple_preflight.py`
execution, exec timeout (`exit_code 124`, `timed_out true`), 100 KB head/tail
truncation, the 4 s scenario deadline (cancel at +4 s, harness `done` at +2 s →
FAIL `finished_before_timeout`), and SIGTERM cleanup (server killed, no leaks).

## Path mapping and sandbox

`workdir` in the task frame is the host temp dir `<run_dir>/task`; file requests:
`/app/...` → `task/...`; `<run_dir>/task/...` → unchanged (what the harness sends
after resolving relative paths against `workdir`); `/tmp/...` → `<run_dir>/tmp/...`;
any other absolute path → `<run_dir>/root/...`; relative → resolved as
`/app/<path>` first. File requests are confined to these sandboxes after symlink
resolution.

`exec` runs `bash -c` in a bubblewrap mount namespace when `bwrap` is usable
(default; probe at startup): `/app` is bind-mounted to `task/`, `/tmp` to
`tmp/`, and `task/` is also bound at its host path; `/usr`, `/etc`, `/opt` are
read-only host binds; `/dev` and `/proc` are mounted. So `/app/...` inside
scripts, `pwd` (= the host task dir the harness saw), `/tmp/ple_preflight.py`,
`/tmp/ple_manifest.json`, and the manifest's `workdir`/paths all resolve. If
`bwrap` is unavailable, `--sandbox plain` runs bash in `task/` and rewrites
`/app` (plus touched `/tmp/...` paths) in the command text; script contents that
embed `/app` are not rewritten.

## Findings, fixes verified in c90356e4, and remaining caveats

1. **Worker tool-result blindness (local model stack) — fixed in the harness by
   the mirror.** `[MEASURED]` Two-turn probe via `:4010` (on `e88dc5e2`): after a
   `bash` call and tool message `exit code 0\nMAGIC123\n`, `ple-worker`
   (=subq-savant) answered `<out>[]</out>` ("the tool's actual output was
   empty"); `iceman-contributor-free` answered `<out>MAGIC123</out>` and a
   3-turn loop reported `ALPHA BETA GAMMA`. A logging forwarder proved the
   harness sent the real tool messages; mock frames proved results were
   returned. `c90356e4` adds `MIRROR_TOOL_RESULTS=auto` (on only when
   `MODEL_API` starts with `openai-compatible/`): each round's outputs are also
   appended as a text user message. In the frozen runs the `[]`/empty-result
   repair loops are gone and all workers finish cleanly; off for `google-cloud`.
   **Caveat:** this shim is local-dev only and was not exercised against a
   sponsor endpoint; Stage 2 tool-message semantics remain untested here.
2. **Verifier false gaps (iceman) — nondeterministic; none on c90356e4, one
   on 9cb6a1a9 smoke, repaired.** On `e88dc5e2`: `smoke-5e44d62f` frames seq
   46–65 showed `hello.txt` at `/app` (`exists True … repr b'HELLO\n'`), yet
   seq 67 claimed "`ls -la /app/` shows only `.` and `..`"; harness-dev's
   `smoke-192732` had all 16 exec outputs non-empty while the verifier claimed
   every command was empty; the same hash passed cleanly via the logging
   forwarder. On `c90356e4` five smoke/noop/deliverable runs (mine +
   harness-dev's) all ended with `verifier PASS` and no gaps; the mirror also
   gives iceman text copies. On `9cb6a1a9` smoke
   (`smoke-20261215-204703-y1kpN8`): round 1 flagged
   `/tmp/.../task/hello.txt` as "an extra file outside the requested location"
   (exec id 7 `find /tmp/.../task -not -type d`; id 10 `ls -la /app` +
   `find /app …`), i.e. the **dual-path bind artifact**; the repair round ran
   (`round 1: repair start…`; worker removed the task-path file, rewrote
   `/app/hello.txt`, checked inodes and `findmnt`), `round 2: verifier PASS`,
   and the final message explains `/app` is a bind mount of the task dir. Mock
   PASS; the false gap cost 47.3k/6.8k tokens and 137 s vs 27–83 s clean.
   Positive: the round-1 repair gate now runs on such a gap (left=142 s) where
   `e88dc5e2` skipped it. Root cause is the mock: `workdir` is the host temp
   dir while the task says `/app`, and bwrap exposes **both** paths (`/app/...`
   and `/tmp/.../task/...` are the same dir, and `find /` lists both); the real
   evaluator has `workdir=/app` and no host alias. Mitigation to implement if
   this keeps firing: `--workdir-mode app` (bind only `/app`, `chdir /app`,
   send `workdir="/app"` so `find /` shows only `/app`).
3. **Repair gate — adjusted.** On `e88dc5e2`, `REPAIR_SHARE=0.06` of B=210 s
   (12.6 s) + `MIN_REPAIR_SEC=90` meant `left=100 s` gave an 87.4 s window and
   skipped a needed repair (final carried `unresolved: [G-01]` though the file
   was correct). `c90356e4` uses `MIN_REPAIR_WORK_SEC=60` for round 1
   (`87.4 >= 60` → repair runs); round 2 still requires 90 s. No repair was
   needed in the frozen runs.
4. **Manifest-less tasks — deterministic fallback added.** On `e88dc5e2`, smoke
   and noop had `plan: none` → empty manifest → preflight 0 checks, leaving only
   the noisy verifier. `c90356e4` scans the workdir for regular files newer than
   `task_started` only when the manifest has no deliverables and no instruction
   paths: smoke now gets 4 deterministic pass checks (`workdir_scan`, `exists`,
   `size`, `format`); noop's empty workdir stays 0 checks (no false failure);
   my deliverable run (`plan: none`) got 7 pass checks via the scan, harness-dev's
   (`record_plan` called) got 8 via the plan. `plan: none` still occurs when the
   worker does not call `record_plan`; the fallback covers the simple cases.
   The scan's `mtime >= task_started` test is sound on the host mock (files are
   written after the task frame); real-container clock/mtime skew was not tested.
5. **Preflight and bwrap work:** `write_file /tmp/ple_preflight.py` (34–39 KB)
   and `/tmp/ple_manifest.json`, then
   `exec python3 /tmp/ple_preflight.py /tmp/ple_manifest.json` (exit 0) ran
   inside bwrap's `/tmp` bind; preflight read `/app`/workdir files; `mock_tmp`
   lists both files. Cancel is graceful (taskbridge `done` 2.0 s after cancel,
   final fallback, 10 s grace not exhausted). Base custom-openai smoke confirmed
   `pwd` = host task dir, `/app` bind (`ls -la /app`, `mkdir -p /app`), and
   `write_file /app/hello.txt` + read-back.

## Limitations of the mock

- **No MCP:** `mcp_servers: []`; an `http` request is refused as malformed (like
  a real evaluator with no matching server). MCP discovery/app-state tasks are
  not covered by the mock; harness-dev tested MCP separately on the host with
  `kit`'s `MCP_STUB` + real `taskbridge.MCPClient`, not via this evaluator.
- **Not a container/security boundary:** `exec` is cwd-confined only in plain
  mode; bwrap mode isolates the filesystem view but shares the network
  (`localhost:4010` reachable) and has no CPU/RAM/PID/disk limits. Only trusted
  team code should be run. `/home` is not mounted; sandbox `python3` is
  `/usr/bin/python3` 3.12 (no host conda/uv packages).
- **Other absolute paths:** `/app` and `/tmp` are mapped inside bwrap; e.g.
  `/filesystem/...` or `/root/...` map to `root/` for file requests but are not
  visible to bwrap `exec` (plain mode rewrites only touched paths and `/app`).
- **`workdir` vs `/app`:** the task frame sends the host temp dir as `workdir`
  (per spec); `/app` is the alias and bwrap exposes both paths to the same dir,
  so `find /` returns two paths for one file. The verifier sometimes treats the
  host path as an extra file (observed once on `9cb6a1a9` smoke; repair
  recovered). No `--workdir-mode app` option is implemented yet; it would bind
  only `/app`, `chdir /app`, and send `workdir="/app"` like the real evaluator,
  eliminating the dual path.
- **Tokens** come only from `usage` frames; aborted calls are not counted
  (cancel runs show 0/0 or only the completed call). No grading or rubric check;
  assertions are structural (files/content/headings/JSON).
- `host_smoke.sh` has a 600 s per-scenario `timeout` guard
  (`HOST_SMOKE_GUARD_SEC`); the mock sends `cancel` at the scenario deadline and
  records last frames/stderr on FAIL. Scenario timeouts default smoke 240 s /
  deliverable 420 s / noop 180 s / cancel 120 s (`--timeout`, `--cancel-after`);
  harness `TASK_BUDGET_SEC` is 900 s. The harness server is long-running and is
  stopped with SIGTERM after `done`/`error`/grace; through `uv run` its exit is
  recorded as 143 (128+15).
