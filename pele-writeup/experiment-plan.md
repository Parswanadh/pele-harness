# Experiment plan — filling the Stage 1 writeup with real evidence

**Written:** 2026-12-15 ~19:25 IST; **updated 20:10 IST**. **Freeze:** 2026-12-29 (14 days).
**Deadline:** 2027-01-05. **Owner of runs/evidence:** lead + harness owner (this file is the plan;
`writeup-dev` does not run evals or edit `pele-harness/`).

**Status at 20:10 IST — much has changed from the 19:25 draft:**
- The harness is **implemented** in `serve.py` + `harness.py` (re-export) + `preflight.py` + tests;
  `README.md` rewritten (367 lines). A real host runner (`tools/real_task_runner.py`,
  `tools/run_host_task.sh`), host grader (`tools/host_grade.py`, `tools/grade_host_task.sh`) and
  mock evaluator (`tools/mock_evaluator.py`, `tools/host_smoke.sh`) exist; bwrap is available.
- **Measured already:** mock evaluator 4/4 scenarios PASS (frozen `serve.py` sha `c90356e4`,
  tested twice); 70 preflight + 41 budget/role/parse unit tests pass; host grader validated on
  fixtures + a pipeline fixture (empty/wrong 0.0; `0.4·22/36 = 0.244`; bwrap ≡ rewrite); **first
  real host run** (`wind-diaphragm-shear`, iceman, budget 240 s) ended with **no deliverable**
  despite a summary claiming one — preflight caught it (G-01), verifier/repair skipped at 240 s;
  **a 1,500 s host run is in progress** (started 20:04:52, `--keep`).
- **Local config:** `submission.yaml` = `openai-compatible/iceman-contributor-free`,
  `VERIFIER_MODEL=iceman-contributor-free`, judge `ple-judge` (subq), `TASK_BUDGET_SEC=3600`,
  proxy `:4010`; `MIRROR_TOOL_RESULTS=auto` (subq needs it; iceman doesn't).
- **Ablation env switches exist** in `serve.py` (uncommitted at 20:00; harness-dev owns commit):
  `DISABLE_PLAN`, `DISABLE_PREFLIGHT`, `DISABLE_VERIFY`, `DISABLE_REPAIR` (A0–A4; see §2.2).
- **Artifacts policy changed:** per the Kaggle overview page, local/personal-API-model artifacts
  from `eval/run.py` are permitted if the local model + judge are documented; switching
  `model_api` to the target `google-cloud/<id>` before commit is permitted but changes the
  harness digest (`kit` warns "harness changed"). Sponsor access is blocked (no GCP billing;
  free-tier quota 0/503), so plan **free-model artifacts + documentation** unless access appears.
- **Still missing:** full-29 `eval/run.py` runs (`ple/runs/` empty), 29-task dev means, ablation
  ladder, cross-model pairs, triage → `failures.csv`; final SHA/artifacts.

Everything in this plan is tagged: `[MEASURED]` = checked now; `[ESTIMATE]` = planning estimate to
be replaced by measurements; `[TODO]` = must be decided/filled by the lead.

---

## 0. TL;DR — what to run, in order, and what it buys

The cheapest real-task evidence is now the **host runner** (no Docker): one dev task, real files,
real harness, real grader in minutes. Full-29 `eval/run.py` runs remain the only source of
Table 1/2 dev means and artifacts, and are still pending (Docker + world images + judge). Run both
tracks; label every subset/host number honestly.

| Order | Experiment | Subset / route | Runs | Wall (est./meas.) | Buys |
|---|---|---|---:|---:|---|
| P0 | Readiness | mock evaluator, tests, `kit` (when Docker) | — | **done** (4/4 PASS, 70+41 tests) | protocol + checks proven |
| P1 | **Real host runs** `wind-diaphragm-shear` (iceman; 240 s done → 1500 s in progress) → `tools/grade_host_task.sh` | 1 task, host | 2 | 4 min / 25 min | real failure/trajectory (§5/§6), grade pipeline, cost data |
| P1b | Host runs on 2–3 more tasks/models (A0 vs A4; subq with mirror) | single tasks, host | 4–8 | 5–25 min each | controlled **A0→A4** on real tasks + cross-model; Table 3 examples; cheap triage |
| P2 | **Full-29 `eval/run.py`** A0 + A4 (iceman; then subq) | 29 tasks, Docker | 2–4 | 8–20 h each `[ESTIMATE]` | dev means for Table 1/2, Figure 2, full-29 triage |
| P3 | Ablation ladder A1–A3 on checks-12 or host tasks; budget ladder B1/B2/B4 (`TASK_BUDGET_SEC`) | subset/host | 4–7 | 2–5 h (checks-12) / 5–25 min (host) | Table 2 stage attribution, plateau (C4) |
| P4 | Cross-model `X_iceman_*`, `X_subq_*`, `X_muse_*` | host tasks first; full-29 if time | 2–6 | varies | Table 1, helps-all-vs-one (C3) |
| P5 | **Artifact run** by `eval/run.py` (local entry + `--model-base-url`; document local model + judge) → `kit artifacts`/`kit check` → switch `model_api` to target + push | 29 tasks, Docker | 1 | 8–20 h + builds | submission validity per Kaggle overview (local-model artifacts documented) |
| P5 | Triage → `failures.csv`, `host_runs_index.json`; figures; writeup; checklist; submit | — | — | 1–2 days | the deliverable |

**If time is short (cut-line):** P1 host runs + grading (240 s + 1,500 s, then 1–2 contrast tasks)
→ triage into `evidence/failures.csv` + updated §5/§6/Table 4 → P2 full-29 A0/A4 **if** a Docker-
capable host exists; otherwise the writeup reports host-run evidence for §5/§6 and marks dev-mean
cells `[not measured]` (never fake a 29-task mean) → artifact run (local entry; documented) →
final SHA/writeup/submission. Drop A1/A2/A3, B-ladder, muse/R0 first; keep the host-run A0/A4
contrast if nothing else.

**Submission-first:** freeze is 2026-12-29, not 2027-01-05. Push a valid baseline repo/writeup as
soon as artifacts exist; an early submission with host-run evidence + documented local-model
artifacts beats an unsubmitted perfect one. `kit check` for the local entry will say `own-model`/
not ready (expected); after switching `model_api` to `google-cloud/<id>` without sponsor access it
may fail at the model probe — record the exact output, do not claim "ready" unless it prints so.

---

## 1. Measured constraints (2026-12-15, ~19:20 IST)

| Item | Value | Source |
|---|---|---|
| RAM | 15 GiB total; ~0.8–1.5 GiB available with desktop baseline; 22 CPUs | `free -h`; AGENTS.md |
| Disk | 32 GB free (97% used); Docker images 39.9 GB + 14.8 GB build cache at 02:33 (re-check) | `df -h`, notes |
| Task env memory (from `task.toml`) | **4 GB × 6**, **8 GB × 18**, **12 GB × 5** | parsed `task.toml` `[environment].memory_mb` |
| 12 GB tasks (cannot fit with a 4.25 GB serve container on 15 GB) | `backfeed-energization-reply`, `permission-to-operate-memo`, `pre-application-capacity-response`, `solar-supplemental-review`, `solar-witness-test-package` | `[MEASURED]` task.toml |
| 4 GB tasks | `data-center-site-model`, `data-hall-mep-routing`, `data-hall-mep-routing-offset`, `engineers-estimate-check`, `fire-test-validation-memo`, `landscape-sheet-revision` | `[MEASURED]` task.toml |
| `verifier_image = "task"` (image build needed) | 17 tasks: 12 world rubric + `fire-test-validation-memo`, `landscape-sheet-revision`, `data-hall-mep-routing`, `data-hall-mep-routing-offset`, `data-center-site-model` | notes/kit-requirements §5 |
| World images | ~17 GB total (per-image vs aggregate `[UNVERIFIED]`), builds up to 1 h each | `eval/README.md`; notes |
| Agent timeout | 21,600 s (6 h) for all 29; verifier timeouts 1,800 / 4,800 / 9,900 s by task | `[MEASURED]` task.toml `[agent]`, `[verifier]` |
| Dataset cache | 29/29 task folders at `~/.cache/plebench/tasks/cff3e546812e6528c2671ee3a513136254361d78` | `[MEASURED]` `find … task.toml` |
| Proxy | healthy at 19:20 IST; aliases `ple-worker/ple-long/ple-judge → subq-savant-1.4-free`; `muse-ember-1.1-free` returned **200** on a tiny non-stream probe at 19:04:51 IST (`/tmp/opencode_proxy.log` lines 21–22); subq streaming active from sibling harness tests | `curl /health`, proxy log `[MEASURED]` |
| Harness state (20:10) | `serve.py` ~135 KB + `harness.py` (re-export) + `preflight.py` ~39 KB + tests (70+41); README rewritten; commits `5bd8682`; `serve.py` dirty at 20:00 (`53f119c9…`); `DISABLE_*` present uncommitted | `[MEASURED 20:00]` |
| Host tooling | `tools/real_task_runner.py` (+`run_host_task.sh`), `tools/host_grade.py` (+`grade_host_task.sh`), `tools/mock_evaluator.py` (+`host_smoke.sh`); bwrap 0.9.0 probe OK; task venv `.venvs/ple-task` (install 56.98 s) | `[MEASURED]` notes/host-test.md, host-grade.md |
| Host evidence | mock 4/4 PASS; 70+41 tests; host-run 240 s (`wind-diaphragm-shear`, iceman) no deliverable, G-01, verifier/repair skipped; 1,500 s run in progress at 20:04:52; `evidence/host-runs/`, `evidence/host-grade/` | `[MEASURED]` evidence/; notes |
| Model probe | iceman sees `MAGIC123`; subq returns `[]` via proxy; muse empty at 2k output tokens, `MAGIC123` at 4k | `[MEASURED]` notes/host-test.md finding 1 |
| Local config | `submission.yaml`: `openai-compatible/iceman-contributor-free`; `VERIFIER_MODEL=iceman-contributor-free`; `ple-judge`=subq; `TASK_BUDGET_SEC=3600`; proxy `:4010`; `MIRROR_TOOL_RESULTS=auto` | `[MEASURED 19:40]` |
| Sponsor endpoint | no GCP billing; Google API free-tier quota 0/503 — sponsor access blocked; local-model artifacts allowed per Kaggle overview (document model+judge) | `notes/kit-requirements §6.8`; lead + Kaggle page `[MEASURED lead]` |

**Memory reality:**
- Task container + **serve container** (2 CPU/4.25 GB) + desktop: 4 GB task ≈ 8.5 GB (safe);
  8 GB task ≈ 12.5 GB (close heavy desktop apps; must free ≥ 11 GB); 12 GB task ≈ 16.5 GB
  (> 15 GB physical RAM) → not runnable on this laptop in the packaged topology.
- Task container + **host-run harness** (`--url`; no 4.25 GB serve container): 4 GB ≈ 5 GB,
  8 GB ≈ 9 GB, 12 GB ≈ 13 GB → **12 GB tasks may fit on the laptop only via host-run and with
  the desktop trimmed to ~1–2 GB**. Test before relying on it; also watch disk (~17 GB world
  images on 32 GB free).
- Always `--trials 1`, one task at a time; `--attempts 1` to avoid automatic re-runs after OOM.

---

## 2. Experimental design (what is fixed, what varies)

### 2.1 Subsets

| Subset | Tasks | Why | Notes |
|---|---|---|---|
| `checks-12` | the 12 `checks` tasks: `data-hall-mep-routing`, `data-hall-mep-routing-offset`, `data-center-site-model`, `frame-extension-method`, `mv-conveyance-study`, `data-hall-device-takeoff`, `division-26-specifications`, `heat-rejection-life-cycle-cost`, `cooling-water-flush-plan`, `wind-diaphragm-shear`, `seismic-diaphragm-shear`, `roof-deck-design` | **no judge, no world images**; deterministic grading; fastest controlled signal | clearly label "12-task checks subset (dev subset)" — **not** a 29-task dev mean; partial runs render hollow `[12/29]` in Fig. 2 |
| `full-29` | all 29 | required for Table 1 and the headline dev mean | 14 rubric/3 checks-judge need the proxy judge; 12 world tasks need large images; 5 × 12 GB tasks need a bigger host or host-run |
| `full-24` (fallback) | 29 minus the 5 × 12 GB tasks | honest fallback if 12 GB tasks cannot run | label "24/29 tasks; 5 unmeasured (12 GB env)" — never call it the 29-task dev mean |
| `world-12` | the 12 MCP-world rubric tasks | only if app-state analysis is needed for §5/§6 | heavy; skip unless time |

### 2.2 Configs — actual `DISABLE_*` mapping (`serve.py`)

`DISABLE_PLAN=1`, `DISABLE_PREFLIGHT=1`, `DISABLE_VERIFY=1`, `DISABLE_REPAIR=1` (truthy
`1/true/yes/on`; read at import; logged at task start as `ablation: plan=… preflight=… verify=…
repair=…`). Set them in the harness environment (host-run env, or a scratch entry's
`submission.yaml` `env`); `record_run.py record --ablation A0..A4` records the preset in
`run_meta.json`.

| Config | `DISABLE_*` | Actual behavior | Reading |
|---|---|---|---|
| `A0_baseline` | all four | worker loop only, plain tools (no `record_plan`), no checks/verifier/repair | ablation anchor |
| `A1_plan` | preflight, verify, repair | worker + `record_plan` tool/prompt; manifest from plan | plan-tool effect A0→A1 |
| `A2_preflight` | verify, repair | + preflight; gaps reported, nothing changed | **detection-only** (Δ≈0 expected); preflight cost/coverage |
| `A3_verifier` | repair | + verifier round(s); gaps reported, nothing changed | **detection-only** (Δ≈0 expected); verifier cost/gap quality |
| `A4_full` | none | full: plan + preflight + verifier + repair (+ fresh re-check), ≤2 repair rounds, ≤3 verifier conversations | headline; **A3→A4 = repair effect** |
| `B1/B2/B4` | none + `TASK_BUDGET_SEC` 1200/1800/6000 | A4 at 20/30/100 min; B3 = A4 at 3600 (reuse) | budget ladder |
| `X_<model>_A0/A4` | A0 / none | cross-model runs (iceman, subq w/ mirror, muse if probe passes) | Table 1; helps-all-vs-one |
| `R0_stock_custom_openai` | n/a | optional stock `local-model` sample (6-h cap, not budget-matched) | reference only |

**Not env knobs:** verifier fan-out (one verifier per round, up to 3 conversations), `MAX_FIX_ROUNDS`
(constant 2), worker max tool rounds (budget-bounded; verifier 8 rounds), `MIN_VERIFY_SEC` (75 s),
`MIN_REPAIR_WORK_SEC` (60 s), `MIN_ROUND2_SEC` (90 s). `C1_verify1`/`C2_rounds1` from the earlier
plan are dropped unless harness-dev adds them. Budget ladder = `TASK_BUDGET_SEC` (and/or a
tool-round cap if one is added; record it in `run_meta.notes`).

### 2.3 Role policy, mirror, and local config

- Current local entry: `model_api: openai-compatible/iceman-contributor-free`,
  `VERIFIER_MODEL=iceman-contributor-free` (worker and verifier both iceman), judge
  `JUDGE_MODEL=ple-judge` (`subq-savant-1.4-free`), `TASK_BUDGET_SEC=3600`, proxy `:4010`.
- **Local-only mirror:** `MIRROR_TOOL_RESULTS=auto` is on for `openai-compatible` entries and off
  for `google-cloud`; it appends tool outputs as a text user message. Why: through the local
  proxy `subq-savant-1.4-free` receives `role:"tool"` as `[]` (blind), `iceman-contributor-free`
  reads tool messages normally, and `muse-ember-1.1-free` read `MAGIC123` at 4k output tokens but
  not at 2k `[MEASURED: notes/host-test.md finding 1]`. `MIRROR_TOOL_RESULTS=1`/`0` forces it.
- **Measured runs:** keep role policy identical across a compared pair and record
  `verifier_model` + mirror mode in `run_meta.notes`. Simplest cross-model design: worker =
  verifier = model under test (`VERIFIER_MODEL` = same model; mirror auto). If you compare a
  subq-worker/iceman-verifier run to an all-iceman run, say so. Host runs from
  `real_task_runner.py` use `--model` and `--verifier-model` (defaults: verifier = iceman unless
  worker is iceman; check `DEFAULT_VERIFIER_MODEL`); record both.
- `VERIFIER_MODEL` and `MIRROR_TOOL_RESULTS` are local-dev only; both are off/ignored for
  `google-cloud/<id>` — Stage 2 uses the declared model for all roles and standard tool messages.
- Fixed values for measured runs: judge `ple-judge`, `--trials 1`, `--attempts 1`,
  `MAX_OUTPUT_TOKENS=16000`, `COMPACT_AT_TOKENS=150000`, `CONTEXT_WINDOW=4194304` for iceman/subq
  (check each model's window; muse 1M), same harness commit, one run at a time.

### 2.4 Run-id convention and evidence recording

Use `--out /home/parshu/projects/kaggle/ple/runs/<run-id>` with
`<run-id> = <MMDD>-<config>-<model>[-<subset>]`, e.g. `1216-A0-checks12-subq`,
`1217-A4-checks12-subq`, `1218-A0-full29-subq`, `1219-A4-full29-subq`,
`1220-X-iceman-A0-full29`. Encode the subset in the run id or `run_meta.notes` (results.json
only lists the tasks it ran).

After **every** run:
```bash
cd /home/parshu/projects/kaggle/pele-writeup
python3 record_run.py record \
  --run-dir /home/parshu/projects/kaggle/ple/runs/<run-id> \
  --config <config> --model <canonical-model> --label <short> \
  --commit <40-char-harness-sha> \
  --budget-sec <TASK_BUDGET_SEC> --verify <on|off> --max-fix-rounds <n> \
  --proxy-log /tmp/opencode_proxy.log --proxy-start-line <N> --proxy-end-line <M> \
  --wall-clock-sec <elapsed> --notes "<subset>; role policy all-model; ..."
```
Take `N = wc -l < /tmp/opencode_proxy.log` **before** launching and `M` **after** finishing;
`record_run.py` counts completion lines for the model in the window. The proxy is shared with
sibling harness tests — run measured runs when no one else is calling the proxy, or filter by
`upstream_model` and note concurrency. Then run `python3 record_run.py diff --a … --b …` for the
A0→A4 row.

---

## 3. Phase 0 — readiness and the fastest real-task route (mostly done)

**Already measured (20:10):** mock evaluator 4/4 PASS on frozen `serve.py` sha `c90356e4`
(twice); 70 preflight + 41 budget/role/parse tests pass; `real_task_runner.py` works under bwrap
with the task venv; `host_grade.py` works in bwrap and rewrite modes; 240 s real host run done;
1,500 s run in progress.

### 3.1 Real host task (no Docker) — do this first

```bash
cd /home/parshu/projects/kaggle

# 240 s calibration (done; 4 min, no deliverable — see §6):
tools/run_host_task.sh --task wind-diaphragm-shear --budget 240 --model iceman-contributor-free \
  --out evidence/host-runs/wind-diaphragm-shear-iceman-budget240-$(date +%Y%m%d-%H%M)

# 1,500 s run (in progress at 20:04:52; ~25 min):
tools/run_host_task.sh --task wind-diaphragm-shear --budget 1500 --model iceman-contributor-free \
  --keep --out evidence/host-runs/wind-diaphragm-shear-iceman-budget1500-$(date +%Y%m%d-%H%M)

# grade the newest submission.zip with the task's unmodified verifier chain:
tools/grade_host_task.sh                     # auto-picks newest evidence/host-runs/*/submission.zip
# or explicitly:
tools/grade_host_task.sh --submission evidence/host-runs/<run>/submission.zip \
  --out evidence/host-grade/<run-id>

# index host runs + grades for the writeup:
cd pele-writeup && python3 record_run.py host-index
```

Host runs are the fastest way to get **real dev-task failures, trajectories, per-task rewards
and token/wall costs** without Docker/world images — they are the evidence for §5/§6 and Table 3
examples. They are **single-task**: never a 29-task dev mean, never Table 1. `real_task_runner.py`
does not grade; `host_grade.py` does (official `rewards.official_reward_txt`). A run with no
`submission.zip` is ungradable (`no_submission`, 0.0) — that is the 240 s case.

### 3.2 Packaged entry + `kit` (needs Docker; still to do)

```bash
cd /home/parshu/projects/kaggle/ple
python3 -m py_compile ../pele-harness/*.py
uv run python -m kit validate ../pele-harness
# local shakedown (expected: never prints "ready"; ends own-model):
uv run python -m kit check ../pele-harness --env-file ../local.env \
  --model-base-url http://localhost:4010/v1 --cancel-test 2>&1 | tee /tmp/kit-check-$(date +%m%d).log
```
Save the log under `pele-writeup/evidence/kit-check-<date>.log`. `kit check` exercises the build,
model probe, listen, smoke, MCP stub, cancel and artifacts review; `kit check` does **not** run
the 29 dev tasks or graders.

### 3.3 First full-29 `eval/run.py` run (when Docker + images are available)

Follow §4.3. Start with `--tasks` on 1–2 light checks tasks (4 GB env: `data-center-site-model`,
`data-hall-mep-routing`) to measure task time/memory, then launch the full A0/A4 runs. Check
`free -h`/`df -h` before each; 5 tasks need 12 GB env memory and cannot run beside the 4.25 GB
serve stack on this 15 GB laptop.

## 4. Run recipes

**Fastest for real tasks: `tools/run_host_task.sh` (§3.1; bwrap + `real_task_runner.py` +
`host_grade.py`).** It runs the actual harness on real task files with no Docker and grades the
zip with the task's own verifier chain. Use it for §5/§6 evidence, A0-vs-A4 host contrasts
(`DISABLE_*` in the harness env; check `real_task_runner.py` env overrides), and Table 3
examples. Use the recipes below for `eval/run.py` evidence (Tables 1–2, Figures 2–3) and for the
artifact run.

### 4.1 Host-run `--url` — for `eval/run.py` ablations without rebuilding (fast, RAM-light)

Serve `harness.solve` on the host; `eval/run.py` connects to it, still runs task containers and
graders. **No harness digest is recorded and artifacts from `--url` runs are NOT submission-valid**
(use for evidence only; `--no-export`). Env knobs (`TASK_BUDGET_SEC`, `ENABLE_*`,
`COMPACT_AT_TOKENS`, model) are set directly in the shell — no rebuild between configs.

```bash
cd /home/parshu/projects/kaggle/ple
# 1) start the harness on the host (check deps: openai + websockets; uv --with makes an ephemeral env)
MODEL_NAME=ple-worker \
MODEL_API=openai-compatible/ple-worker \
MODEL_BASE_URL=http://localhost:4010/v1 \
MODEL_API_KEY=ple-local-dummy \
TASK_BUDGET_SEC=3600 \
COMPACT_AT_TOKENS=150000 \
CONTEXT_WINDOW=4194304 \
MAX_OUTPUT_TOKENS=32000 \
PORT=8765 \
uv run --with 'openai==3.26.1' --with 'websockets==15.0.1' \
  python ../pele-harness/serve.py > /tmp/serve-1217-A4.log 2>&1 &
# 2) confirm it is listening (the run dir must be new/empty; use absolute --out)
wc -l < /tmp/opencode_proxy.log > /tmp/start-line.txt
uv run python eval/run.py --url ws://127.0.0.1:8765 --name pele-harness \
  --model openai-compatible/ple-worker --env-file ../local.env \
  --trials 1 --attempts 1 --no-export \
  --out /home/parshu/projects/kaggle/ple/runs/1217-A4-checks12-subq \
  --tasks data-hall-mep-routing,data-hall-mep-routing-offset,data-center-site-model,frame-extension-method,mv-conveyance-study,data-hall-device-takeoff,division-26-specifications,heat-rejection-life-cycle-cost,cooling-water-flush-plan,wind-diaphragm-shear,seismic-diaphragm-shear,roof-deck-design
# 3) stop the harness when done: kill %1  (or pkill -f 'pele-harness/serve.py')
# 4) record the run + calls (proxy log window)
```
Notes: `--name` must match `[a-z0-9-]` 2–39 chars; `--model` is free text recorded in
`results.json`; `--env-file ../local.env` supplies `JUDGE_*` and model key; the harness on the host
reads `MODEL_*` from its own environment (not from `--env-file`). If `uv run --with ...` is
awkward, create a venv: `python3 -m venv /home/parshu/projects/kaggle/.venv-host && .venv-host/bin/pip install openai==3.26.1 websockets==15.0.1`
then use that python.
**Risk:** `--url` runs are not the packaged entry; verify the packaged path at least on the A4
full-29 run and the artifact run. If host-run misbehaves, fall back to scratch entries (§4.2).

### 4.2 Packaged entry with scratch copies — for headline full-29 + artifact run

For a config that needs different `submission.yaml` `env` (`TASK_BUDGET_SEC`, stage switches),
copy the entry to a scratch dir *outside* `pele-harness/` (never mutate the submitted entry for
experiments), edit `submission.yaml` there, and pass `--no-export`:
```bash
cp -a /home/parshu/projects/kaggle/pele-harness /home/parshu/projects/kaggle/ablation/A0-checks12
# edit ablation/A0-checks12/submission.yaml: name: pele-ablate-a0, env: TASK_BUDGET_SEC etc.
cd /home/parshu/projects/kaggle/ple
wc -l < /tmp/opencode_proxy.log > /tmp/start-line.txt
uv run python eval/run.py ../ablation/A0-checks12 --env-file ../local.env \
  --model-base-url http://localhost:4010/v1 --trials 1 --attempts 1 --no-export \
  --out /home/parshu/projects/kaggle/ple/runs/1216-A0-checks12-subq \
  --tasks <same 12 ids>
```
Each distinct env changes the bundle → first run per config rebuilds (uv cache makes it short;
`--rebuild` not needed unless build cache is stale). This is the slow path (build + 4.25 GB serve
container) but it is the only evidence path that also validates the packaged entry. Use it for:
**A0 + A4 full-29** (or 24), the **artifact run**, and any run where host-run was unreliable.

### 4.3 The artifact run (policy updated 2026-12-15 per Kaggle overview)

Per the Kaggle overview page: artifacts generated by `eval/run.py` with a **local/personal-API
model are allowed** provided the local model and judge are documented; switching `model_api` to
the target `google-cloud/<id>` before the final commit is permitted but changes the harness
digest, so `kit` warns "harness changed". **Sponsor access is blocked** (no GCP billing; Google
API free-tier quota 0/503) → plan **free-model artifacts + explicit documentation** unless access
appears. Save the overview-page wording/screenshot in `evidence/` `[TODO: lead]`.

```bash
cd /home/parshu/projects/kaggle/ple

# 1) artifact run with the CURRENT local entry (iceman + ple-judge, proxy :4010).
#    A local openai-compatible entry needs --model-base-url; run WITHOUT --no-export so
#    artifacts/ is written and merged into the entry.
uv run python eval/run.py ../pele-harness --env-file ../local.env \
  --model-base-url http://localhost:4010/v1 \
  --trials 1 --attempts 1 \
  --out /home/parshu/projects/kaggle/ple/runs/final-artifacts-<date>
#    (or run only missing/heavy tasks with --tasks, then `kit artifacts --from <run>` to merge;
#     the full-29 run is better if time allows)

# 2) review + commit harness and artifacts together (still local model_api):
uv run python -m kit artifacts ../pele-harness
git -C ../pele-harness add -A
git -C ../pele-harness commit -m "artifacts: local-model run (iceman worker+verifier, ple-judge)"
git -C ../pele-harness push

# 3) switch submission.yaml to the target google-cloud/<id> (remove model_base_url,
#    VERIFIER_MODEL, local env; keep TASK_BUDGET_SEC/PYTHONDONTWRITEBYTECODE/etc.),
#    commit + push; kit will warn "harness changed"/"made by an earlier harness" — EXPECTED;
#    record warnings + explanation in README + writeup §7 (local model + judge documented;
#    target model declared). Do not regenerate artifacts with the free model after the switch,
#    and do not edit artifacts by hand.
git -C ../pele-harness add submission.yaml README.md
git -C ../pele-harness commit -m "submission: target model google-cloud/<id> (local-model artifacts documented)"
git -C ../pele-harness push
```
Record the manifest (`harness.model_api`, `harness.tree`, `harness.dirty`), the artifact count
(`artifacts: X of 29 dev tasks usable`), and the exact `kit artifacts` output in `evidence/`.
`kit check` depends on what is reachable: local entry → `own-model`/not ready; target
`google-cloud` entry without sponsor endpoint → model-probe failure; never claim "ready to
submit" unless it prints so. If sponsor access appears, prefer the sponsor-model artifact run
(§4.2) and the 6-h-cap caveat disappears.

---

## 5. Time estimates (replace `[ESTIMATE]` with pilot numbers)

**Formula:** run wall ≈ Σ(agent seconds)/3600 + build/pull time (first time per image) + grading
(judge calls for 17 tasks) + queue/overhead. Agent time is dominated by model latency (streamed
reasoning tokens), so budget caps and model speed matter more than CPU.

| Activity | `[ESTIMATE]` / measured | Basis / notes |
|---|---|---|
| **Measured — host mock smoke** | **80.42 s**; 16,564/3,278 tokens; 12 requests; preflight 4 pass; verifier PASS | `evidence/host-smoke/smoke-result.json`; frozen `c90356e4` |
| **Measured — host mock deliverable** | **23.7–32.4 s**; 10–11 requests; preflight 7–8 pass; PASS | `evidence/host-smoke/*deliverable*` |
| **Measured — host mock no-op / cancel** | **50–115 s** / **22.0 s** (`done` 2.0 s after cancel) | `evidence/host-smoke/*` |
| **Measured — real host run, 240 s budget** | **210.14 s**; 11 calls; 151,382/6,931 tokens; 25 requests; **0 deliverables**; verifier+repair skipped | `evidence/host-runs/wind-diaphragm-shear-iceman-budget240-…` |
| **Measured — unit tests** | 70 preflight (7.44 s) + 41 budget/role/parse (0.008 s) pass | `evidence/test_*.log` |
| **Measured — host grader fixtures** | empty/wrong 0.0; synthetic-pipeline fixture 0.244 (`0.4·22/36`); bwrap ≡ rewrite; synthetic 4.6–6.1 s; RSS 161 MB | `notes/host-grade.md`, `evidence/host-grade/` |
| Real host run, 1,500 s budget | **in progress** (started 20:04:52; ~25 min + grade) | `evidence/host-runs/wind-diaphragm-shear-iceman-budget1500-…` |
| Host runs on 2–3 more tasks (A0 vs A4, iceman/subq±mirror) | 5–25 min each | cheap controlled contrast + Table 3 examples |
| `kit check` first build (debian + uv venv + deps) | 10–30 min | Docker build cache may already have debian; uv download |
| Task image build (17 tasks with `verifier_image=task`) | 5–45 min each, first time; world images ~17 GB aggregate | may be a large part of the first full run; pre-pull/build before a timed run if possible |
| Agent time per checks task | 8–25 min | 60-min budget cap; most should finish earlier; `[TODO: pilot]` |
| Agent time per non-world rubric task | 10–30 min | needs judge after run |
| Agent time per world rubric task | 15–45 min | 8 MCP groups; app actions; 12 GB tasks heavier |
| `checks-12` run (12 tasks, agent + grade) | **2–5 h wall** | no judge; no world images; 2 task-image builds (data-center-site-model, data-hall-mep-routing ×2) |
| `full-29` run (29 tasks, agent + judge + builds) | **8–20 h wall** | 14 rubric + 3 checks-judge judge calls; 12 world tasks; first run may add 1–4 h builds; 5 tasks may be unmeasurable on laptop |
| `full-24` fallback run | 6–16 h wall | excludes the 5 × 12 GB tasks |
| Budget ladder run B1 (1200 s) | ≤20 min/task agent → checks-12 ≤4 h; full-29 ≤10 h | plus grading; lower actual if tasks finish early |
| B4 (6000 s) | ≤100 min/task agent; checks-12 ≤20 h worst case | only run if checks-12 pilot suggests tasks actually use >60 min |
| Cross-model iceman run | checks-12 2–5 h; full-29 8–20 h | 262k context → more compaction; may be slower |
| Cross-model muse run | similar; only after tool-loop probe | 1M ctx, 270k output, effort up to max; unknown |
| Failure triage | checks-12 30–60 min; full-29 1.5–3 h | per run, reading `grade.json` + `session.log` + selected trajectory steps |
| Figures + CSVs | < 1 min | `make_figures.py` |
| Writeup (~1,900 words) + checklist | 4–8 h | after evidence is frozen; not after freeze date |
| Artifact run (`google-cloud/<id>`, full-29) | 8–20 h + builds | **blocking**; schedule as soon as endpoint exists; must complete before the commit that is submitted |

**Schedule sketch (today 2026-12-15; freeze 2026-12-29):**

| Dates | What |
|---|---|
| Dec 15–16 | harness finalised; P0 readiness + pilots; confirm knobs/`harness.py`; baseline submission if valid artifacts possible |
| Dec 16–18 | P1 checks-12 ladder A0, A4, A1, A2, A3 + B1/B2/B4; triage; early Tables 2/Fig. 2 |
| Dec 18–22 | P2 full-29 (or 24) A0 + A4; cross-model iceman (and muse) full-29/checks-12; triage; Tables 1–3, Figs. 2–3 |
| Dec 22–25 | artifact run with declared model (must have endpoint; if blocked, escalate); `kit artifacts`/`kit check`; push repo; writeup draft + cover |
| Dec 25–28 | fill numbers, verify tags/word count, final figures; early Kaggle submission; iterate if time |
| Dec 29 | **freeze**: packaging/writeup/submission only, no new runs or scope changes |
| Jan 5 | deadline (submit before; do not rely on the last day) |

---

## 6. Triage workflow (per run, after `record_run.py record`)

Do this **before** the next run overwrites your memory of the logs (`ple/runs/<run-id>/` raw data
stays, but triage is slow; batching 2–3 runs is fine).

**Host-run triage (first real evidence; no Docker):** `python3 record_run.py host-index`; read
`evidence/host-runs/<run-id>/{result.json,summary.md,harness.log,frames.jsonl}` and
`evidence/host-grade/<run-id>/summary.json`; assign categories into `evidence/failures.csv`
(`config` = the run config, e.g. `calib-240s`, `A4_full`; evidence pointers to frames/grade).
The 240 s row is already in `evidence/failures.calibration.csv`
(`wind-diaphragm-shear`, iceman, `missing_deliverable` 1, `stopped_early` 1; evidence in
`evidence/host-runs/wind-diaphragm-shear-iceman-budget240-20261215-2001/` and `notes/host-grade.md
§4`). Host runs are single-task: never report them as a 29-task failure breakdown; keep host-run
coverage separate from full-29 triage.

**Full `eval/run.py` triage:**
1. `python3 record_run.py diff --a <A0> --b <A4>` → Δ, improved/regressed tasks, Table 2 row.
2. `python3 - <<'PY'` or a spreadsheet over `evidence/runs/<run-id>/results.json` → list tasks with
   `score < 1.0` or `measured == false`; copy the visual summary from `runs_summary.csv`.
3. For each failing/unmeasured task, open in this order:
   - `attempt1/jobs/dev/<task>__<trial>/verifier/grade.json` — lost-point reasons / rubric feedback;
   - `agent/<name>.txt` (session log) — plan, preflight ledger, verifier gaps (`G-01`), repair rounds,
     what was fixed vs unresolved;
   - `serve.log` — tracebacks, HTTP 400/429, OOM, compaction;
   - `trajectory.json` — only the steps that explain a *domain* error (what document/value was
     read, what calculation was run); search/stream rather than loading huge files;
   - `artifacts/<task>/files/...` + `final_message.md` — what was actually delivered.
4. Assign taxonomy rows per `evidence-schema.md` §5 (8 categories; counts = incidents; evidence
   locator required). Prefer the reference config (`A4_full`, full-29) for Figure 3; keep baseline
   labels in `failures.baseline.csv` or tag `config=A0_baseline` and filter.
5. Write rows to `evidence/failures.csv` (long format; blank model/count = unfilled; absence = 0).
6. Re-run `make_figures.py`; check `failures_summary.csv` totals vs your notes; fill Table 3 and
   the §5 prose examples only from rows with evidence pointers.
7. Track triaged coverage: `k` of 29 task-model pairs for the reference config `[TODO]`.

**Pitfalls:** do not label `grader failed`/judge faults as `crash_timeout`; do not infer a unit
error from a low score without reading the grader/trajectory; do not label a task with
`missing_deliverable` if the file existed but was corrupt (that is `format_error`); count
incidents not tasks; a partial-credit task (0.4) can still carry labels for lost points.

---

## 7. Cut-lines, stop rules, and decision gates

**Stop / fallback rules:**
- **A host run produces no deliverable / >2 OOMs / repeated 429s** → record the outcome and stop
  retrying the same configuration; a no-deliverable run is still evidence (the 240 s one is §5's
  lead example). Move the budget up (e.g. 1,500 s) or the task smaller.
- **A full-29 `eval/run.py` run exceeds ~45 min/task or OOMs on 8 GB tasks** → reduce to
  `checks-12`, or host-run the tasks that fit; record which tasks were not run; never call a
  24-task or 12-task mean the "29-task dev mean".
- **12 GB tasks fail** → `full-24` / host-only; state explicitly which 5 were not run.
- **Proxy 429 / model down** → pause; do not auto-switch models inside a controlled comparison;
  if a model is unavailable for the window, drop it and report the remaining models.
- **Time check:** if it is Dec 24 and full-29 evidence is not in hand, freeze to the best measured
  host-run + subset evidence, complete the artifact run (local model + documentation), write up
  honestly with `[not measured]` dev-mean cells, and submit. Do not chase the full ladder past
  Dec 26.

**Decision gates:**
1. **Now (Dec 15–16):** the 1,500 s host run + its grade land → update §5/§6/Table 4/headline;
   decide whether to run 2–3 more host tasks (A0 vs A4, subq±mirror) as the controlled contrast.
2. **Full-29 feasibility (Dec 16–17):** does Docker + world images + judge work on any available
   host? If yes, schedule A0/A4 full-29; if no, lock the writeup to host-run evidence + explicit
   `[not measured]` dev means and tell the lead.
3. **Host A0 vs A4 (after 2–3 contrasts):** does A4 beat A0 on the same tasks? If not, check for
   harness bugs (preflight false positives, repair regressions) before spending full-29 time; a
   null/negative result is publishable if it is real.
4. **Artifact gate (Dec 22–25):** run `eval/run.py` with the local entry (iceman + ple-judge,
   `--model-base-url`), review with `kit artifacts`, commit; switch `submission.yaml` to the
   target `google-cloud/<id>`, commit, push; record the expected "harness changed" warning and
   the local-model/judge documentation. If sponsor access appears, prefer the sponsor run.
5. **Freeze gate (Dec 29):** repo SHA fixed, artifacts committed, `kit artifacts` reviewed,
   writeup ≤ 1,850 `check_wordcount` / < 2,000 hard, figures regenerated after last edit, cover
   with final headline/SHA, Project Links set, Kaggle submission recorded.

**Priority if time is short (ordered):**
1. Artifact run + commit/review (local entry, documented) — submission validity per Kaggle
   overview; this is now feasible without sponsor access.
2. Host runs: 1,500 s `wind-diaphragm-shear` + grade, then 2–3 contrast tasks (A0 vs A4; subq
   with mirror; another discipline if time) → §5/§6/Table 4 + Table 3 examples.
3. Triage of the host runs into `evidence/failures.csv` (`--config` labels) + `failures.calibration.csv`.
4. Full-29 A0/A4 (if Docker host exists) → headline dev mean, Table 2, Figure 2, full-29 triage.
5. Cross-model `X_*` pairs → Table 1.
6. Ablation intermediates A1/A2/A3 + budget ladder B1/B2/B4 (host tasks first, then checks-12).
7. muse / R0 / C1 / C2 / B4 full — cut first.

---

## 8. Risks & gotchas (run-killers) — updated 20:10

| Risk | Evidence | Mitigation |
|---|---|---|
| **Sponsor-model access blocked** | no GCP billing; Google API free-tier quota 0/503 | per Kaggle overview, local-model artifacts + documentation are allowed; switch `model_api` to target before commit; save the page wording; kit warns "harness changed" (expected). If access appears, prefer sponsor run |
| **False completion claims / no deliverable at tight budgets** | 240 s host run: worker summary claimed five files; 0 writes; preflight caught G-01 | never report the worker summary as fact; cite `deliverable_complete`/`submission_zip`/grade; use enough budget for write+verify (1,500 s run in progress); keep preflight always-on |
| **Small budgets skip verifier/repair** | 240 s: `left=29s, needs 111s`; repair skipped | budget ladder + explain the gates in §4/§5; do not call the 240 s outcome a task ceiling |
| **12 GB tasks on 15 GB laptop** | 5 tasks × 12 GB env; 4.25 GB serve stack | host-run (no serve container) or full-24 / bigger host; state unmeasured tasks |
| **Host vs Docker equivalence unmeasured** | bwrap + host venv; no cgroup caps; canary path untested | say so in §7; cite `notes/host-grade.md` limitations |
| **Mirror / verifier-model confounds** | subq blind without mirror; iceman reads normally; VERIFIER_MODEL local-only | keep role policy identical across compared runs; record in run_meta; mirror off in Stage 2; no cross-model claim from mismatched policies |
| **`DISABLE_*` uncommitted at 20:00** | `serve.py` dirty (`53f119c9…`), HEAD `5bd8682` | harness-dev commits before A0–A4; record clean SHA in run_meta; check `ablation:` log line |
| **Full-29 artifacts blocked by Docker/world images** | `ple/runs/` empty; world images ~17 GB; 32 GB disk free | try `eval/run.py` with a light task first; if world images don't fit, run checks-12 + host runs and document; artifact run still needs the 29 tasks for a dev score |
| **Disk / RAM** | 32 GB free (97% used), 15 GiB RAM, ~1 GB avail; host runs sequential (MemAvailable 0.9–3.1 GB) | prune unused images with approval; close apps; one run at a time; host runs also sequential |
| **Proxy shared / call counts** | sibling tests + host runs on `:4010` | record call windows; for eval runs use proxy-log window + `model_matches`; for host runs use `result.json` `usage.calls`/`proxied` values; note concurrency |
| **Kit readiness not achievable without sponsor endpoint** | local → `own-model`; target google-cloud without endpoint → model probe fails | do not claim "ready" unless printed; record exact output; rely on Kaggle overview local-artifact allowance + documentation; escalate if lead finds a proxy |
| **Judge failures / variance** | local `ple-judge` (subq) ≠ leaderboard; 17/29 judge tasks; host runs: no judge needed for checks | keep proxy up; `--regrade`; one-trial caveat; host `wind-diaphragm-shear` is checks-only (no judge) |
| **Word/figures late** | 2,000-word cap; draft 1,843; Tables 1–3 pending | fill tables as data lands; re-count; regenerate figures after edits; final cover with final headline/SHA |
| **`--url`/host runs not artifact-valid** | no harness digest / no `results.json` | use only for evidence; artifact run via `eval/run.py <entry>` without `--no-export` |
| **Triage owner / time** | host-run triage is ~10–20 min per run; full-29 1.5–3 h | assign owner now; use `evidence/failures.calibration.csv` for early rows; keep host/full coverage separate |

---

## 9. What each run feeds (traceability) — updated

| Run | Tables/figures | Writeup sections |
|---|---|---|
| Host mock smoke/deliverable/no-op/cancel (`evidence/host-smoke/`) | — (prose, `[MEASURED]`) | §2, §5, §7 |
| Unit tests (`evidence/test_*.log`) | — | §5 |
| Host `wind-diaphragm-shear` 240 s (`evidence/host-runs/…budget240…`) | Table 3 row (`missing_deliverable`, `stopped_early`), Table 4, `failures.calibration.csv` | §5, §6, §7, headline |
| Host `wind-diaphragm-shear` 1,500 s (in progress) + grade | Table 4 update, Table 3 examples, possible `[MEASURED]` reward | §5, §6, headline |
| Further host runs (A0 vs A4; subq/muse) | Table 3 examples, controlled host contrast | §5, §6, §3 |
| A0, A4 full-29 (iceman/subq) | Table 1/2 rows, Fig. 2, Fig. 3, headline | §3, §4, §5 |
| A1–A3, B1/B2/B4 (`DISABLE_*` + `TASK_BUDGET_SEC`) | Table 2 rows, Fig. 2 | §4 |
| X_iceman/X_subq/X_muse pairs | Table 1, Fig. 2 | §3, §7 |
| Artifact run + `kit artifacts`/`kit check` logs | — | §7, checklist |
| `evidence/failures.csv` (full-29 + host runs) | Table 3, Fig. 3 | §5, §6, §8 |
| `host_runs_index.json`, `runs_summary.csv`, `failures_summary.csv` | all tables | all |

---

## 10. Open questions for the lead (updated 20:10)

1. **Full-29 reality:** is there a Docker-capable host/time for the 29-task `eval/run.py` runs
   (A0/A4 iceman, then subq) and the artifact run? If not, when do we lock the writeup to
   host-run evidence + `[not measured]` dev means? (`ple/runs/` empty; 5 tasks need 12 GB env.)
2. **1,500 s host run:** it lands ~20:30; who grades it (`tools/grade_host_task.sh`), who updates
   `evidence/host_runs_index.json`, §5/§6/Table 4 and the headline? Which 2–3 contrast tasks next
   (A0 vs A4, same task; subq with mirror; a second discipline)?
3. **Artifact run ownership + policy:** confirm the Kaggle overview wording (save screenshot);
   who runs `eval/run.py` with the local entry + `--model-base-url`, reviews `kit artifacts`,
   commits, switches `model_api` to the target `google-cloud/<id>`, and records the expected
   "harness changed" warning? Sponsor access is blocked.
4. **`DISABLE_*` commit:** harness-dev to commit the ablation switches before A0–A4; record the
   clean SHA; confirm `ablation:` log line and `--ablation` run_meta agree.
5. **Role policy for cross-model:** all-iceman (current), subq + mirror, muse (probe first);
   who runs `TEST_MODEL=muse-ember-1.1-free python3 tools/test_proxy.py`?
6. **Repo URL/SHA/target model** and `harness.py`/README/License check in `kit files`.
7. **Triage owner:** 240 s row done (`failures.calibration.csv`); 1,500 s + contrast runs + any
   full-29 triage → `evidence/failures.csv`; keep host vs full coverage separate.
8. **Warroom:** `requiredFiles` now point at `pele-writeup/writeup.md` + `figures/figure{1,2,3}_*.png`;
   independent verification + ≥3 claims + `submit` still `[TODO]`.
9. **Kaggle mechanics `[TODO: verify]`:** word count, cover 1200×630, Project Links, deadline TZ.
