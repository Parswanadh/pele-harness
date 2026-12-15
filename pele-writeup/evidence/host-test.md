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
`CONTEXT_WINDOW=262144`); harness code hashes are unchanged.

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
