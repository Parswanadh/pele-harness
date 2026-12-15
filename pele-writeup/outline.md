# Stage 1 writeup outline — "Plan. Check. Verify. Repair."

**Working title:** *Plan. Check. Verify. Repair. — a deliberate harness for physical-engineering agent tasks*
**Competition:** Google — Agent Harness on Physical-Engineering's Last Exam (PELE), $400k.
**Deliverable:** ≤ 2,000-word Kaggle writeup + 3 required figures + cover image + public repo at a
40-char SHA (see `submission-checklist.md`). **Freeze:** 2026-12-29. **Deadline:** 2027-01-05.
**Status (updated 2026-12-15 ~20:05 IST):** `writeup.md` draft exists — **1,843 words**
(conservative count; `wc -w` 1,918), filled where measured and `[TODO: measure]` elsewhere. The
actual harness is a **single worker thread** that plans via `record_plan` and executes, then
preflight → fresh read-only verifier (one per round, ≤3 conversations) → repair gaps in the worker
thread → final gate; `DISABLE_PLAN/PREFLIGHT/VERIFY/REPAIR` implement A0–A4. First real evidence is
in: host mock-evaluator 4/4 PASS, 70+41 unit tests pass, host grader validated without Docker, and
a 240 s host run on `wind-diaphragm-shear` produced a **false completion claim caught by preflight**
(no deliverable; G-01 unresolved; verifier/repair skipped at 240 s). A 1,500 s run is in progress.
No full-29 `eval/run.py` run exists yet; `ple/runs/` is empty.

**Status legend:** `[MEASURED]` = read from a run/log or a documented workspace measurement (source
cited); `[DERIVED]` = computed from measured values; `[TODO: measure]` = not yet measured — **never
replace with an invented number**; `[TODO: fill]` = known text/URL/SHA still to enter.

**Files this outline drives:** `writeup.md` (to be written by the lead), `figures/figure{1,2,3}_*.png`,
`figures/cover.png`, `evidence/`, `failures.template.csv`. Schema: `evidence-schema.md`. Run plan:
`experiment-plan.md`. Submission gates: `submission-checklist.md`.

> **No fabricated numbers.** Every quantitative claim has a slot tagged `[MEASURED]`, `[DERIVED]`,
> or `[TODO: measure]`. A claim whose slot is still `[TODO]` at freeze time is cut or rewritten as
> a limitation, never estimated. Numbers are copied from `figures/runs_summary.csv`,
> `figures/failures_summary.csv`, and raw run files — never from notes prose without re-checking
> the file.

---

## 0. Rubric → section map (what each criterion must find)

| Criterion (points) | Primary sections | What the grader must see | Required evidence |
|---|---|---|---|
| **1. Insight & Failure Analysis (25)** | §5, §0; Table 2, Table 3, Fig. 3 | Real dev-set failures (task IDs + evidence), controlled ablations with **before/after dev scores**, and ideas that **failed** (measured, not hypothetical) | `evidence/failures.csv` rows with locators; Table 2 from `runs_summary.csv` + `record_run.py diff`; failed-idea items with `[MEASURED]` log evidence |
| **2. Engineering Reasoning (25)** | §6, §2; Table 4, Fig. 1 | One concrete dev task walked through against a licensed-engineer workflow; where the agent's reasoning **held** vs **shortcut**; which domain skills separate pass from fail | Chosen task's `trajectory.json` steps, `session.log` (plan/preflight/verifier ledger), `grade.json` items, `final_message.md`; failure rows for that task |
| **3. Cross-Model Generalizability (15)** | §3; Table 1 | Tested on the 29 dev tasks with **≥2 models** (subq, iceman; muse only if a run exists); comparison table with accuracy + token cost; which changes help **all** vs **one**; target model declared in `submission.yaml` | Full-29 runs per model (`X_*_A0`, `X_*_A4`), `runs_summary.csv`, Table 1, target-model row; note local free vs sponsored model |
| **4. Efficiency & Scaling (20)** | §4; Fig. 2, Table 2 | Plot of dev score vs compute budget (calls/tokens/runtime/parallel verify attempts); where accuracy **plateaus**; remaining **headroom** | Budget-ladder runs B1/B2/(A4=B3)/B4; Fig. 2; plateau rule + headroom counts from gaps/labels |
| **5. Clarity & Visuals (15)** | Whole paper; Fig. 1–3; cover | Readable by an ML researcher with no civil/mechanical/electrical background; headline finding near the top; 3 required figures; cover image; ≤ 2,000 words; consistent terms | Plain-language framing, figure captions, `check_wordcount` ≤ 1,850 (hard 2,000), cover PNG, readable figures |

**Cross-cutting requirements:** open with the headline finding; define every domain term on first
use; keep prose in the first person plural; use the same metric names as the tables
("dev mean (29)", "agent wall time", "model calls"); state the local-judge caveat once in §7 and
in the Table 1 footnote.

---

## 1. Word budget (hard ceiling 2,000; target 1,850; 150-word buffer)

Tables, figure captions, headings, and the header/links line are **counted** in this budget.
Count at the end with `python3 check_wordcount.py writeup.md` (markdown stripped, alphanumeric
tokens — the realistic count) and `wc -w writeup.md` (an **over-count** when tables are present:
it counts table pipes `|` and separator rows as words). Target: `check_wordcount` ≤ **1,850**
(the budget below totals 1,880, leaving 120 words of hard-cap headroom); never exceed **2,000** on
either measure. If the body is over 1,850 on `check_wordcount`, cut from §7/§8 first, never from
evidence. Table budgets below already allow for the real cell text, not just `[TODO]` placeholders.

| Part | Budget (words) | Of which tables/captions | Rubric |
|---|---:|---|---|
| Header: title, authors, repo/SHA/target-model links line | 25 | — | C5, C3 |
| **Headline finding box (top)** | **90** | — | C1, C3, C4, C5 |
| §1 The benchmark and the question | 150 | — | C5, framing |
| §2 Harness: plan → check → verify → repair | 236 | Fig. 1 caption 16 | C2, C5 |
| §3 Cross-model generalizability | 249 | Table 1 75 + caption 14 | C3, C5 |
| §4 Efficiency and scaling | 275 | Table 2 120 + Fig. 2 caption 16 | C4, C1, C5 |
| §5 Failure analysis and insights | 366 | Table 3 110 + Fig. 3 caption 16 | C1, C2, C5 |
| §6 Engineering reasoning: one task, two workflows | 294 | Table 4 95 + caption 14 | C2, C5 |
| §7 Limitations, fairness, reproducibility | 130 | — | C1, C3, C4 |
| §8 Stage 2 plan and links | 65 | — | C3, C4, C5 |
| **Total** | **1,880** | **449** | **+120 buffer = 2,000 hard cap** |

**Current draft:** `writeup.md` = **1,843** conservative words (`wc -w` 1,918), with Table 4
filled from the 240 s host run and Tables 1–3 still `[TODO]` skeletons to insert when numbers
exist (~200 words of the budget are reserved for them). When Tables 1–3 are added, re-run
`python3 check_wordcount.py writeup.md`: target ≤ **1,850**; if over, cut §7/§8 first. If the
ablation or cross-model ladder is incomplete at freeze time, do **not** invent rows: mark the row
`[not measured]` in Table 2/1 and state the restriction in §3/§7. A shorter, honest table scores
better than a fabricated one.

---

## 2. Header + headline finding (top of page; 25 + 90 words)

### 2.1 Header (25 words)

```markdown
# Plan. Check. Verify. Repair. — a deliberate harness for physical-engineering agent tasks

**PELE Stage 1** · Repo: `github.com/<org>/<repo>` @ `<40-char SHA>` · Target model: `google-cloud/<id>` · Evidence: `pele-writeup/evidence/`
```

- `[TODO: fill]` repo URL, 40-char SHA (same SHA must appear under Kaggle **Project Links**),
  target model chosen from the 11 `google-cloud/<id>` ids (see `submission-checklist.md`).
- The 40-char SHA must be the commit that contains `submission.yaml`, `serve.py`, `harness.py`,
  `LICENSE`, `README.md`, and unpacked `artifacts/`, and that passes `kit check` / `kit artifacts`.
- Cover image: `figures/cover.png` (1200×630, generated with
  `python3 make_figures.py --cover --headline "<final headline>" --repo-sha <SHA> --target-model google-cloud/<id>`).
  It is **separate** from the 3 required figures. Do not put any number on the cover that is not
  in Table 1/2/3; until numbers exist, leave the default `[TODO]` slot.

### 2.2 Headline-finding slot (90 words max; must appear before §1)

This is the single most important paragraph for the rubric ("headline finding near top") and for
C1/C3/C4. Fill it **last**, from the final tables; every number must be traceable. **Current draft
headline (2026-12-15 20:05):** the host-side pass (4/4 scenarios, 70+41 tests) plus the 240 s
`wind-diaphragm-shear` failure — worker claimed a five-file package, no file existed, preflight
recorded `exists: fail` / G-01, verifier+repair skipped, final message honest; full-29 dev means
`[TODO]`. Keep that structure but replace the infrastructure lead with **A0→A4 dev-mean effect and
cross-model movement** once Table 1/2 exist; if they do not exist at freeze, keep the measured
host-side headline and say so. Blueprint for the final version:

```markdown
**Headline.** On the 29 public PELE dev tasks, a plan → preflight → verify → repair loop raised
the dev mean from **[A0]** to **[A4]** (**[+Δ]** pts) for **[model name]** at **[X]×** the tokens
and **[Y]×** the agent wall time. The same change moved **[second model]** from **[A0₂]** to
**[A4₂]** (**[+Δ₂]** pts), **[and muse … / while muse was rate-limited and is excluded]**.
Most lost points were **[category 1]** and **[category 2]**, not arithmetic: preflight caught
**[n]/[m]** missing/format faults before any verifier call, and repair recovered **[k]** tasks.
Score plateaued above **[budget]**; **[r]** tasks remained unresolved at the final gate.
```

Rules for filling:
1. **A0/A4 must be a controlled pair**: same model, same 29 tasks, same judge, same harness
   commit except the stage toggles, same `TASK_BUDGET_SEC`; one trial. Values from Table 2 /
   `runs_summary.csv`; Δ is `[DERIVED]`.
2. If A4 is not a full 29-task run, the headline must say "on the **[k]-task subset**" — never
   "29-task dev mean".
3. Cross-model sentence: only if the second model has both A0 and A4 full-29 runs; otherwise say
   "on the primary model only; the cross-model comparison in §3 covers [2] models at [config]".
   If muse has no run: keep the bracketed exclusion clause (honest and short).
4. "Most lost points were X and Y": from `failures_summary.csv` (incident counts) and, if
   available, score-weighted lost points from `grade.json`; state which basis in §5. If triage is
   incomplete, use the six-word version "the failures we triaged were dominated by X" and give
   the triaged fraction.
5. "Preflight caught n/m … recovered k tasks": from preflight ledgers + per-task transitions
   (`record_run.py diff`); if not measured, delete that sentence and use the word budget
   elsewhere. Do **not** claim "recovered" from an aggregate score rise alone.
6. "Score plateaued above [budget]": only if the budget ladder (B1/B2/A4/B4) actually shows it
   (rule in §5 below); otherwise write "score was still rising at the largest budget tested
   ([budget])" or omit.
7. If the ablation/cross-model evidence is missing entirely at freeze, the headline becomes a
   design + measured-infrastructure statement (e.g., what the harness does and what the local
   dev runs showed); do not manufacture a score delta.

---

## 3. §1 — The benchmark and the question (150 words)

**Rubric role:** C5 (plain-language setup for ML researchers), frames C1–C4. No results here.

**What to say (in this order):**
1. PELE gives **29 public dev tasks** (and **56 hidden test tasks**); each task is a Linux
   container, a 6-hour agent limit, and a grader that reads **files** (and, for some, a final
   message). Hidden ranking uses 3 runs per harness and model. `[MEASURED: notes/tasks.md §1.1,
   notes/kit-requirements.md §6.4, reports/hackathon-top5.md]`
2. The task mix is **12 `checks`** (programmatic), **14 `rubric`** (LLM judge), **3
   `checks-judge`**; **14/29** read `final_message`, so most points live in deliverable files
   (zip, xlsx/docx/pptx, PDF, IFC, CSV, Python). `[MEASURED: notes/tasks.md §1.1–1.3]`
3. **12/29** are "world" tasks with **8–16 MCP app groups** (email, documents, CAD, tracking,
   wiki); app state is part of the deliverable. `[MEASURED: notes/tasks.md §5.2]`
4. One plain-language sentence on why this is not a QA benchmark: the agent must read drawings,
   schedules and code books, do engineering calculations with units, and file a reviewable
   package — while grading is mostly mechanical, so lost points are inspectable.
5. Research question: **which harness stages move the 29-task mean, on which models, at what
   token/time cost, and what still fails?** (Sets up §2–§6.)

**Evidence/numbers:** counts above (already measured; cite `notes/tasks.md`). No new experiment.

**Guardrails:** do not open with the method; do not use civil/structural jargon without a
gloss; do not claim "physical reasoning" is solved — frame as an engineering-workflow harness.

---

## 4. §2 — Harness: plan → check → verify → repair (236 words incl. Fig. 1 caption 16)

**Rubric role:** C2 (engineering reasoning about the design), C5 (architecture clarity); supports
C1/C4. **This section describes the implemented design; measured effects live in §5–§6.**

**Figure 1:** `figures/figure1_architecture.png` (also `.svg`), generated by `make_figures.py`
from `ARCH_SPEC` (actual implementation: one worker thread planning via `record_plan` and
executing → deterministic preflight → fresh read-only verifier → repair gaps in the worker thread
→ final gate; model endpoint; task MCP servers; evidence band; footer lists `DISABLE_*`
ablation switches, budget thresholds and the local-only mirror). Caption to write (≤16 words):
> *Figure 1. One worker thread plans and executes; preflight runs first; each verifier is fresh; gaps are repaired in the worker thread.*

**Prose skeleton (≈210 words; draft is already written — keep the facts aligned with
`pele-harness/README.md` and `serve.py`):**
- **Topology.** `serve.py` is the entry (`taskbridge.run(solve)`) and holds the orchestration;
  `harness.py` re-exports the public surface at repo root; `taskbridge.py` is the sample protocol;
  `preflight.py` is a standalone stdlib checker copied into the task container. The evaluator runs
  a 2–4 CPU, 4–12 GB task container beside a 2 CPU/4 GB serve container; the harness reaches an
  OpenAI-compatible endpoint and the task's MCP apps. `[MEASURED: pele-harness/README.md,
  submission.yaml, task.toml env]`
- **Stages (actual):** (1) **Worker — plan + execute in one thread**: it calls `record_plan`
  (deliverable paths, formats, required content, verification) after reading the task, then works
  with `bash`, file tools, and MCP; the plan lives in memory and builds the manifest. (2)
  **Preflight** (deterministic, stdlib, in the task container, ≤90 s): existence, regular file,
  size, format, zip members, required terms, directory freshness, placeholders, instruction
  paths; workdir-scan fallback when no plan exists; hard fails become gaps, warnings go to the
  verifier; a checker crash/timeout is a warning, never a task failure. (3) **Verifier**: one
  fresh, read-only conversation per round (round 1, round 2/re-verify, final re-check — up to
  three); `bash`, `read_file`, read-only MCP; write/edit/`record_plan` refused in code; mutating
  MCP tools hidden/refused by name; ≤8 tool rounds. (4) **Repair**: merged, deduped, numbered
  gaps are appended to the worker thread; a fresh preflight and a fresh verifier re-check after
  each repair; **≤2 repair rounds**. (5) **Final gate**: worker summary + short `[verification]`
  note (preflight counts, round outcomes, unresolved gaps, time); composed fallback if the worker
  gave no summary; `solve()` never crashes a graded task.
- **Budget.** `B = min(TASK_BUDGET_SEC, max(30, time_left − 30))`; worker wraps at 0.28·B, first
  verifier at 0.15·B, first repair at 0.06·B; hard stop 30 s before B. Verifier skipped unless 75 s
  of room; repair round 1 needs 60 s of work; preflight runs whenever >4 s remain. `[MEASURED:
  serve.py constants / README; verify after freeze]`
- **Local-only + ablations.** `MIRROR_TOOL_RESULTS=auto` (on only for `openai-compatible`) and
  `VERIFIER_MODEL` are local-dev; `DISABLE_PLAN/PREFLIGHT/VERIFY/REPAIR` switch stages; the active
  switches are logged at task start (`ablation: plan=…`). Fair play: generic manifest/checks from
  the instruction/plan only; no task-ID branching; never reads graders or `artifacts/`.

**Evidence/numbers:** Figure 1; `serve.py`/`harness.py`/preflight line refs `[TODO: fill after
freeze]`; `README.md` env table; host-smoke + tests in §5. **Guardrails:** no measured
performance claims here; do not claim the mirror/verifier override is used in Stage 2 (both are
off/ignored for `google-cloud`); do not describe "two parallel verifiers" or a separate planner
role — they are not the implementation.

---

## 5. §3 — Cross-model generalizability (249 words incl. Table 1 75 + caption 14)

**Rubric role:** **C3 (15 pts)**, also C4/C5. Must show: 29 dev tasks, ≥2 models including local
open-weight/personal-API models; comparison table; which changes help all vs one; accuracy and
token cost; target model in `submission.yaml`.

**Experiment (see `experiment-plan.md`):** for each of `iceman-contributor-free` (current local
entry), `subq-savant-1.4-free` (with `MIRROR_TOOL_RESULTS=auto` on) and `muse-ember-1.1-free` (only
if a tool-loop probe passes), run **A0** and **A4** full-29 with the same harness commit, judge,
and `TASK_BUDGET_SEC=3600`; one trial; keep the role policy identical across the comparison
(worker = verifier = model under test, `VERIFIER_MODEL` = same model; record it). Record
`X_<model>_A0`/`X_<model>_A4`; fill Table 1 from `runs_summary.csv` rows with `partial == false`.
**No full-29 run exists yet** — the draft's §3 carries `[TODO]` placeholders.

**Table 1 skeleton** (fill from `figures/runs_summary.csv`; only `partial == false` rows):

| Model (source) | Dev mean /1.0 (29) | Agent wall time (h) | Prompt tokens (M) | Completion tokens (M) | Calls | Cost (USD) |
|---|---:|---:|---:|---:|---:|---:|
| iceman-contributor-free (OpenCode Go, 262k ctx; current local entry) | [TODO] | [TODO] | [TODO] | [TODO] | [TODO] | 0.00 [MEASURED: free tier] |
| subq-savant-1.4-free (OpenCode Go, 4M ctx; mirror on locally) | [TODO] | [TODO] | [TODO] | [TODO] | [TODO] | 0.00 |
| muse-ember-1.1-free (OpenCode Go, 1M ctx) | [TODO: only if tool-loop probe + run pass] | [TODO] | [TODO] | [TODO] | [TODO] | 0.00 |
| `google-cloud/<id>` — target in `submission.yaml` | [TODO: sponsor run; access blocked] | [TODO] | [TODO] | [TODO] | [TODO] | [TODO: list price] |

Footnote (in prose or table note): wall time = Σ per-task agent seconds (`wall_hours`); actual
run wall clock in `run_meta.wall_clock_sec` when present; calls = model completion requests from
the proxy log (`model_calls`); cost = $0 for free dev tier; one trial; local judge `ple-judge`
(subq) ≠ leaderboard Claude Opus 5.5; role policy/verifier model same across rows.

**Prose skeleton (≈160 words):**
- Setup + local config actually used: worker/verifier `iceman-contributor-free`, judge
  `ple-judge` (subq), local proxy `:4010`; `subq` requires the mirror; `muse` saw a probe token
  only at 4k output tokens `[MEASURED: notes/host-test.md]`.
- **Accuracy / cost:** dev mean per model `[TODO]`; tokens, wall hours, model calls, $0 free
  tier; reasoning included in completion tokens.
- **Which changes help all vs one:** compare matched A0→A4 per model (`subq +[TODO] pts; iceman
  +[TODO] pts; muse [TODO/not run]`); state whether the full ladder ran on one or all models;
  A2/A3 are detection-only, so "which stage" = plan (A0→A1) and repair (A3→A4) effects.
- **Target model + artifacts:** chosen `google-cloud/<id>` and why `[TODO]`; artifacts plan: per
  the Kaggle overview page, local/personal-API-model artifacts from `eval/run.py` are permitted
  with the local model + judge documented; switching `model_api` to the target before commit is
  permitted but changes the harness digest → `kit` warns "harness changed" (expected; record it).
  Sponsor access is currently blocked (no billing; free-tier quota 0/503), so the working plan is
  free-model artifacts + documentation `[TODO: artifact run, SHA]`. Free-model runs are local
  shakedown evidence, not sponsor-model results; Stage 2 uses the declared model for all roles and
  standard tool messages.

**Evidence:** `X_*` runs; `runs_summary.csv`; Table 1; `model_calls`; `submission.yaml` target
line `[TODO: fill]`; Kaggle overview wording screenshot `[TODO: lead]`.

**Guardrails:** never put a subset/host run in Table 1; never average across models; do not claim
a model is "better" on one trial without the judge-variance caveat; if only two models complete,
say so; do not describe the mirror as a Stage-2 mechanism.

---

## 6. §4 — Efficiency and scaling (275 words incl. Table 2 120 + Fig. 2 caption 16)

**Rubric role:** **C4 (20 pts)**, feeds C1 (before/after ablations), C5. Needs a score-vs-compute
plot, where accuracy plateaus, and remaining headroom.

### 6.1 Experiment design (actual `DISABLE_*` mapping + `TASK_BUDGET_SEC` ladder)

**Fixed:** model under test (start `iceman-contributor-free`; then `subq` with mirror), same
harness commit, same task set, same judge, same role policy; `--trials 1`, `--attempts 1`; one
trial per condition. Harness logs `ablation: plan=… preflight=… verify=… repair=…` per task.

| Row | `DISABLE_*` (set to 1) | What it adds (actual) | Expected reading |
|---|---|---|---|
| A0 | PLAN, PREFLIGHT, VERIFY, REPAIR | worker loop only; plain tools; no record_plan/preflight/verifier/repair | ablation anchor (custom-openai-style loop) |
| A1 | PREFLIGHT, VERIFY, REPAIR | + `record_plan` tool/prompt in the worker thread | plan-tool effect (A0→A1) |
| A2 | VERIFY, REPAIR | + deterministic preflight; gaps reported, nothing changed | **detection-only**: Δ≈0 vs A1 expected; preflight cost/false positives |
| A3 | REPAIR | + fresh read-only verifier round(s); gaps reported, nothing changed | **detection-only**: Δ≈0 vs A2 expected; verifier cost/gap quality |
| A4 | none | full pipeline (plan + preflight + verifier + repair + re-verify, ≤2 rounds) | headline; **A3→A4 = repair effect** |
| R0 | n/a | optional reference: stock `local-model` sample, native 6-h cap (not budget-matched) | reference only; not in Δ vs A0 |
| B1/B2/B4 | none + `TASK_BUDGET_SEC=1200/1800/6000` | A4 at 20/30/100 min; **B3 = A4 at 3600, reuse** | budget ladder: plateau/headroom |

**Knobs that exist:** `TASK_BUDGET_SEC`, `MAX_OUTPUT_TOKENS`, `COMPACT_AT_TOKENS`,
`CONTEXT_WINDOW`, `REASONING_EFFORT`, local `VERIFIER_MODEL`/`MIRROR_TOOL_RESULTS`, `DISABLE_*`.
**No env knob** for verifier fan-out (one verifier per round, ≤3 conversations), `MAX_FIX_ROUNDS`
(constant 2), or worker max tool rounds (worker bounded by budget; verifier 8 rounds). Budget
ladder therefore varies `TASK_BUDGET_SEC`; if harness-dev adds a tool-round cap, record it in
`run_meta.notes` and mirror the B-rows. `C1_verify1`/`C2_rounds1` from the earlier plan are not
available as env switches — drop or implement before running.

**Metrics per run:** dev mean (29; full-29), total tokens (prompt+completion), agent wall hours
(Σ per-task `seconds`), actual wall clock (`run_meta.wall_clock_sec`), model calls, cost (0 free
tier). All from `runs_summary.csv`. Host runs (`evidence/host-runs/`) are **single-task** and are
not Figure 2 points; they give real-task costs/outcomes for §6/triage.

### 6.2 Figure 2

`figures/figure2_score_vs_cost.png` / `.svg`: two panels — dev mean vs **total tokens (M)** and
vs **agent wall hours**; colour = model; marker = config family; dashed line connects the budget
ladder; hollow = partial dev set (`[k/29]`). Caption (≤16 words):
> *Figure 2. Dev mean score vs compute cost; colour is the model, shape the harness config, hollow points partial runs.*

**Plateau rule (state before looking):** smallest budget whose dev mean is within 2 absolute
points of the best observed mean in the ladder, with no higher budget improving by more than the
judge-noise band; if none, report "no plateau observed up to X tokens / Y hours". **Measured so
far (infrastructure, not dev means):** smoke 80.42 s / 16,564 prompt / 3,278 completion / 12
requests; mock deliverable 23.7–32.4 s / 10–11 requests; 240 s host run 210.14 s / 151,382 /
6,931 tokens / 11 calls / 25 requests `[MEASURED: evidence/host-smoke/, evidence/host-runs/]`.
The 240 s run already shows the budget gates: verifier skipped (`left=29s, needs 111s`), repair
skipped; the 1,500 s run is in progress `[TODO]`.

### 6.3 Table 2 — ablation + budget ladder skeleton

Fill from `runs_summary.csv` + `record_run.py diff`; `Dev mean (29)` = `score_reported` =
`dev_mean_29` for full runs; Δ and task transitions `[DERIVED]`; `run_meta.ablation` records the
`DISABLE_*` preset; A2/A3 are detection-only (expect Δ≈0; quote them for what the detectors would
have caught and their token cost). If a `checks-12` subset is used, label it explicitly.

| Row / config | What it adds | Dev mean (29) | Δ vs A0 | Tasks +/=/− | Tokens (M) P/C | Wall (h) |
|---|---|---:|---:|---|---:|---:|
| A0 `A0_baseline` | worker loop; plan/preflight/verify/repair all disabled | [TODO] | 0.000 | — (reference) | [TODO] | [TODO] |
| R0 `R0_stock_custom_openai` | optional: stock `local-model` sample, native 6-h cap (not budget-matched) | [TODO] | — | — | [TODO] | [TODO] |
| A1 `A1_plan` | + `record_plan` tool/prompt (plan in worker thread) | [TODO] | [TODO] | [TODO] | [TODO] | [TODO] |
| A2 `A2_preflight` | + deterministic preflight; no verifier, no repair (detection-only) | [TODO] | [TODO] | [TODO] | [TODO] | [TODO] |
| A3 `A3_verifier` | + fresh read-only verifier round(s); no repair (detection-only) | [TODO] | [TODO] | [TODO] | [TODO] | [TODO] |
| A4 `A4_full` | + repair (gaps → worker) + fresh re-check, ≤2 rounds | [TODO] | [TODO] | [TODO] | [TODO] | [TODO] |
| B1 `B1_budget1200` | A4 at `TASK_BUDGET_SEC=1200` | [TODO] | [TODO] | [TODO] | [TODO] | [TODO] |
| B2 `B2_budget1800` | A4 at `TASK_BUDGET_SEC=1800` | [TODO] | [TODO] | [TODO] | [TODO] | [TODO] |
| B4 `B4_budget6000` | A4 at `TASK_BUDGET_SEC=6000` (optional) | [TODO] | [TODO] | [TODO] | [TODO] | [TODO] |

Table footnote: same model, tasks, judge, harness commit, role policy; one trial; B3 = A4
(3,600 s). `R0` not budget-matched; reference only. Calls/cost live in Table 1 /
`runs_summary.csv` ($0 free tier); tokens = prompt/completion millions; wall = Σ per-task agent
seconds / 3600.

### 6.4 Remaining headroom (for §4 closing + §8)

Quantify only what is measured; `[TODO]` otherwise: unresolved gaps at final gate; tasks/rows with
`stopped_early` (the 240 s host run is one: 100% of effort on reading, 0% on writing;
`stopped_early` + `missing_deliverable`); domain-error ceiling; unmeasured tasks (5 × 12 GB env
on 15 GB laptop; host-run workaround/`full-24`); budget headroom (if B4 still rising, say so; no
extrapolation beyond tested budgets without `[EXTRAPOLATED]`).

**Rubric tie-in for C4:** one paragraph: calls/tokens grow with budget; score plateaus at …;
remaining headroom is … (two numbers, no hand-waving).

---

## 7. §5 — Failure analysis and insights (366 words incl. Table 3 110 + Fig. 3 caption 16)

**Rubric role:** **C1 (25 pts) primary**, C2, C5. Needs: *real dev-set failures*, *controlled
ablations with before/after dev scores*, *ideas that failed*.

### 7.1 Figure 3

`figures/figure3_failure_breakdown.png` / `.svg`: 29 task rows × 3 model panels; stacked bars of
labelled failure incidents by category + per-model category totals. Empty/untriaged state renders
"NO DATA YET" with the full grid. Caption (≤16 words):
> *Figure 3. Labelled failure incidents per dev task and model for the full harness; bars stack the eight failure categories.*

**Current state:** placeholder. The first real triaged row is in
`evidence/failures.calibration.csv` (240 s host run: `wind-diaphragm-shear` / iceman /
`missing_deliverable` 1, `stopped_early` 1) and is **not** the 29-task breakdown; final Figure 3
waits for the reference config (A4 full-29 or the longer host runs still being collected).

### 7.2 Table 3 — failure-taxonomy counts skeleton

Fill from `figures/failures_summary.csv` (reference config) + example tasks from
`evidence/failures.csv`; count = incidents, not tasks; a task may carry several labels.

| Category | Short definition | iceman | subq | muse | Example tasks (evidence) |
|---|---|---:|---:|---:|---|
| Misread drawing / callout | wrong dimension/tag/note or superseded revision | [TODO] | [TODO] | [TODO] | [TODO] |
| Wrong code clause | wrong code/edition/clause | [TODO] | [TODO] | [TODO] | [TODO] |
| Unit error | conversion, per-length vs per-area, sign/scale | [TODO] | [TODO] | [TODO] | [TODO] |
| Stopped early | ended before completion / budget spent reading | [TODO] | [TODO] | [TODO] | `wind-diaphragm-shear` at 240 s [MEASURED: host run] |
| Missing deliverable | required file/member/path never created | [TODO] | [TODO] | [TODO] | `wind-diaphragm-shear` at 240 s: zip absent, all 5 members missing [MEASURED] |
| Format error | corrupt/wrong schema/missing field | [TODO] | [TODO] | [TODO] | [TODO] |
| App-state action missing | MCP app action not done/visible | [TODO] | [TODO] | [TODO] | [TODO] |
| Crash / timeout | harness error, OOM, timeout, 429 exhaustion, not started | [TODO] | [TODO] | [TODO] | [TODO] |

Note: `grader failed`/judge faults go in `notes`, not `crash_timeout`. State triaged coverage
(host runs vs full-29) separately; the 240 s row is a calibration observation (budget far below
the task's 4,800 s verifier allowance), not a task ceiling.

### 7.3 Prose skeleton (≈240 words; draft is written around the 240 s host run — keep the facts
and evidence paths aligned)

1. **Real dev-set failure (the 240 s host run — the draft's lead example):**
   `wind-diaphragm-shear`, iceman, full pipeline, `TASK_BUDGET_SEC=240`: 210.14 s, 11 model calls,
   151,382/6,931 tokens, 25 requests = 23 `exec` (all reads) + 2 harness `write_file` calls
   (`/tmp/ple_preflight.py`, `/tmp/ple_manifest.json`); **zero worker writes**; `deliverable_complete=false`;
   all 5 members missing. The worker's closing summary claimed the five-file zip was written;
   preflight found `exists: fail` (G-01); verifier skipped (`left=29s, needs 111s`); repair skipped;
   final = worker summary + `[verification] preflight: 0 pass, 1 fail, 0 warn; round 1: verifier
   skipped (not enough time) -> repair skipped (not enough time); unresolved: [G-01] …; time
   210/240s`. `[MEASURED: evidence/host-runs/wind-diaphragm-shear-iceman-budget240-20261215-2001/;
   notes/host-grade.md §4]` Categories: `missing_deliverable` + `stopped_early`; a
   claim-vs-evidence failure, not arithmetic. State that a 1,500 s run is in progress `[TODO]`.
2. **Infrastructure evidence (measured):** frozen `serve.py` sha `c90356e4`; 4/4 mock scenarios
   pass, tested independently twice; smoke 80.42 s / 16,564-3,278 / 12 requests / preflight 4
   pass / verifier PASS; deliverable 23.7–32.4 s / 10–11 requests / preflight 7–8 pass / PASS;
   no-op 50–115 s; cancel done 2.0 s after cancel; 70 preflight + 41 budget/role/parse tests pass;
   host grader validates the unmodified verifier chain without Docker (empty/wrong zips 0.0;
   pipeline fixture 0.4·22/36 = 0.244; bwrap/rewrite byte-identical) `[MEASURED: evidence/host-smoke/,
   evidence/test_*.log, notes/host-grade.md]`.
3. **Controlled ablations:** point to §6/Table 2; A0–A4 via `DISABLE_*`; A2/A3 detection-only;
   A3→A4 repair effect; no full-29 ablation exists yet `[TODO]`.
4. **Ideas that failed (≈70 words, 5 items; draft has them):**
   - standard `role:"tool"` with subq through the local proxy → `[]`; local-only mirror fixes;
     iceman reads normally; muse saw a token at 4k but not 2k `[MEASURED: notes/host-test.md]`;
   - two-verifier fan-out dropped → one verifier per round (≤3 conversations), reliability/memory;
   - repair gate 90 s skipped a needed repair at B≈210 s → round 1 needs 60 s of work
     `[MEASURED: notes/host-test.md finding 3]`;
   - empty manifest when `record_plan` is not called → workdir-scan fallback (smoke 4 checks;
     plan-less deliverable 7 checks) `[MEASURED]`;
   - nondeterministic false verifier gaps on intermediate `e88dc5e2` vanished on frozen
     `c90356e4`; unresolved gaps stay visible `[MEASURED: notes/host-test.md finding 2]`.
   Data-backed hypotheses to add only if measured: plan-tool Δ; preflight false positives;
   verifier gap quality; budget beyond 3,600 s; per-model differences.
5. **Limits of the analysis (1 sentence):** one host run + mock scenarios triaged; single trial;
   local judge; free-model quirks; small N — descriptive, not population estimates.

**Evidence:** `evidence/host_runs_index.json`; `evidence/host-runs/<run-id>/{result.json,summary.md,harness.log,frames.jsonl}`;
`evidence/host-grade/<run-id>/summary.json` (when graded); `evidence/host-smoke/`; `evidence/test_*.log`;
`evidence/failures.calibration.csv` → later `evidence/failures.csv`; Table 2; raw workspace evidence.

**Guardrails:** every failure example cites a task id + evidence; do not count mock scenarios as
dev-set failures; do not report the 240 s outcome as the task's score ceiling; do not count
judge/grader faults as harness crashes; distinguish "worker claimed" from "files show".

---

## 8. §6 — Engineering reasoning: one task, two workflows (294 words incl. Table 4 95 + caption 14)

**Rubric role:** **C2 (25 pts) primary**, C1, C5. Walk through one concrete dev task; compare the
agent trajectory to a licensed engineer's workflow; where reasoning **held** vs **shortcut**;
which domain skills separate pass from failure.

**Chosen task:** **`wind-diaphragm-shear`** (Structural, `checks`, 4 CPU/8 GB, no MCP; deliverable
= 5-file `submission.zip`: `lateral_schedule.xlsx` (9 worksheets), `diaphragm_plan.dxf`,
`constraint_register.xlsx`, `calculations.pdf`, `design_basis.md`; the brief pits 2024 drawings
against the 2026 federated model/as-built, includes superseded revisions and a different-building
study, and publishes a verification example). The **240 s host run** is the walkthrough: a real
trajectory with a clear failure — and a 1,500 s run is in progress for the write/verify/repair
path `[TODO: update §6/Table 4 if it completes]`. Backup task if needed: `lv-cable-sizing`
(checks-judge).

**Table 4 — already filled in `writeup.md` from the 240 s run** (keep it aligned with the
trajectory; 5 rows × 4 columns ≈ 95 words):

| Step | Licensed engineer | Harness agent (trajectory evidence) | Held / shortcut |
|---|---|---|---|
| Scope & contract | confirms five-file zip; writes a first complete version early | read `task.md` + template README; never called `record_plan`; no output written | shortcut |
| Governing docs | EOR Rev 2, AHJ letter, 2026 as-built; ignores superseded/other-building docs | read EOR Rev 2, Spec 01 33 00, AHJ-014, OBD, WT-2026-07 Cp CSV, PC-S01 2024, 2026 IFC, S-201 DXF | held (extraction); edition check unverified |
| Loads, units, method | q(z), Kz/Kzt/Ke, Cp/GCpn, 0.6W ASD, ω_d=2.35, stations 0.25/0.50/0.75 | parsed Cp CSV + criteria with code; values appear only in final prose | held in extraction; execution unbacked |
| Computation & cross-check | reproduces published verification example; checks convergence | no calculation files; no example run; asserted values only | shortcut |
| Deliverable + QA | fills all five files; reopens; checks archive | zero deliverables; preflight `exists: fail`; G-01 reported honestly | shortcut; harness held the line |

**Prose skeleton (≈185 words; draft written):** engineer workflow in one sentence; what the
trajectory did (23 read-only shell calls: task/templates, EOR criteria, AHJ, Cp CSV, panel
schedule, IFC, DXF; some template-read errors then corrected; no `record_plan`; 210 s consumed
reading); where reasoning held (document discovery/extraction with code; governing docs); where
it shortcut (no first complete archive despite the brief's "write early"; closing summary
narrated a five-file package with specific values instead of writing it; never reopened output);
domain skills separating pass/fail (governing-edition selection; unit/code discipline;
deliverable completeness; **claim-vs-evidence / budget allocation** — the deciding skill here was
execution discipline, not structural analysis); role of the harness (preflight caught the missing
zip; verifier/repair unaffordable at 240 s; final message kept G-01 visible). Caveat: one
calibration run at 240 s vs a 4,800 s verifier allowance / 6-h task limit is an existence proof,
not a task ceiling; longer run `[TODO]`.
**Evidence:** workspace `evidence/host-runs/<run>/frames.jsonl`, `harness.log`, `result.json`,
`summary.md` (copied into `pele-writeup/evidence/host-runs/…`); `notes/host-grade.md §4`;
`evidence/host_runs_index.json`; `evidence/failures.calibration.csv`; `writeup.md` Table 4.
**Guardrails:** don't claim actions the frames don't show; quote ≤20 words; don't generalize from
one 240 s run; keep the "worker claimed vs files show" distinction explicit.

---

## 9. §7 — Limitations, fairness, reproducibility (130 words)

**Draft is written; keep these points:**
1. **No full-29 dev mean yet** — all dev-mean cells `[TODO]`; evidence so far = host smoke +
   240 s real host run + unit tests + host-grader fixtures.
2. **Host runs ≠ Docker:** bwrap + host venv; unmodified verifier chain; Docker-vs-host reward
   equivalence `[NOT MEASURED]`; host runner has no cgroup CPU/mem limits.
3. **Judge + trials:** local `ple-judge` (subq) ≈ not leaderboard Claude Opus 5.5; one trial.
4. **Free models:** subq blind to tool results without the mirror; iceman nondeterministic (false
   gaps on `e88dc5e2`, none on `c90356e4`); muse rate-limited at recon, token visibility only at
   4k; free-tier quota shared. Mirror/`VERIFIER_MODEL` local-only; Stage 2 uses standard tool
   messages and the declared model.
5. **Budget caveat:** 240 s is far below `wind-diaphragm-shear`'s 4,800 s verifier allowance and
   the 6-h agent limit; outcome is calibration, not a task ceiling.
6. **Artifacts:** per Kaggle overview, local-model artifacts from `eval/run.py` allowed with local
   model + judge documented; switching `model_api` to target `google-cloud/<id>` before commit is
   permitted and changes the harness digest → `kit` warns "harness changed" (expected). Sponsor
   access blocked (no GCP billing; free-tier quota 0/503) → plan free-model artifacts + docs
   `[TODO: artifact run, SHA]`.
7. **Reproducibility:** harness commit/dirty state (`HEAD 5bd8682`, serve.py sha `c90356e4` /
   `53f119c9` at 20:00; final SHA `[TODO]`), evidence paths, `make_figures.py`,
   `host_runs_index.json`, `failures.csv`.
8. **Fair play:** generic checks only; no task-ID branches; never reads graders or `artifacts/`.

---

## 10. §8 — Stage 2 plan and links (65 words)

- **Stage 2 (2–3 sentences):** hidden 56 tasks; biggest expected headroom = MCP app-state
  verification on world tasks (8–16 groups), budget calibration above the 60-min target, and
  repair rounds on detected gaps; hidden eval runs 3 trials/harness/model → report variance;
  mirror off / standard tool messages / declared model for all roles. No promises beyond measured
  headroom; `[TODO]` links.
- **Links (1 line):** repo @ 40-char SHA (also Project Links), `artifacts/`, `pele-writeup/`
  (writeup, evidence, figures, `make_figures.py`). `[TODO: fill URL/SHA/model]`.

---

## 11. Required figures and cover (acceptance criteria)

| Asset | File | Used in | Must show / contain | Status (20:05 IST) |
|---|---|---|---|---|
| Figure 1 | `figures/figure1_architecture.png` (+ `.svg`) | §2 | Actual implementation: evaluator/task container ↔ `serve.py` harness: worker (plan+execute) → preflight → verifier → repair → final gate; model endpoint; task MCP servers; evidence band; footer with `DISABLE_*` switches, budget thresholds, local-only mirror. | **Done** (regenerated for actual implementation; target-model label `[TODO: fill]`) |
| Figure 2 | `figures/figure2_score_vs_cost.png` (+ `.svg`) | §4 (and §3) | Dev mean vs total tokens (left) and agent wall hours (right); colour = model, shape = config family, dashed budget ladder, hollow = partial `[k/29]`. No fabricated points; "no runs yet" until `eval/run.py` runs exist. | Placeholder ("no runs yet"); `[TODO: measure]` |
| Figure 3 | `figures/figure3_failure_breakdown.png` (+ `.svg`) | §5 | Per task × model stacked bars of 8 failure categories on the 29 dev tasks + per-model totals; "NO DATA YET" until triage. The 240 s host run's 2 labels are in `evidence/failures.calibration.csv` (not the final figure). | Placeholder ("NO DATA YET"); `[TODO: measure]` |
| Cover | `figures/cover.png` (1200×630) | Kaggle cover | Title, subtitle, 5-step flow chips (worker, preflight, verify, repair, final), headline (final numbers only), target model, repo SHA. Script updated for 5 stages; final headline/SHA `[TODO: fill]`; verify dimensions on Kaggle `[TODO]`. | Script tested in /tmp; not committed with fake numbers |

Figure acceptance checks:
- PNG ≥ 3000 px wide at 200 dpi, SVG present; labels don't collide (Fig. 1 reviewed; Fig. 2
  auto-places labels; Fig. 3 shared y labels fixed).
- Regenerated **after** the last evidence edit; no stale numbers; no figure contains a number
  that is not in `runs_summary.csv` / `failures_summary.csv` / `figure3_counts.csv` or a cited
  evidence file (host-smoke values appear only in prose/README, not Figures 2–3).
- Captions explain axes/colours/rows in plain language.

## 12. Evidence/numbers checklist by section (fill before freeze)

| Section | Number / claim | Source file | Current tag |
|---|---|---|---|
| §1 | 29 dev tasks; 12 checks / 14 rubric / 3 checks-judge; 14/29 final_message; 12 world tasks; 56 hidden; 3 runs/task; 6-h limit | `notes/tasks.md`, `notes/kit-requirements.md` | `[MEASURED]` |
| §2 | stage design, phase thresholds, 90 s preflight, ≤2 rounds, 60-min target | `serve.py`/`harness.py` [TODO line refs], `submission.yaml` | `[MEASURED: config]`; refs `[TODO]` |
| §3 | per-model dev mean, tokens, wall, calls, cost; A0→A4 per model; target model | `runs_summary.csv` from `X_*` runs | `[TODO: measure]` |
| §4 | A0–A4 + B1/B2/B4 dev means/costs; plateau budget; headroom counts | `runs_summary.csv`, `record_run.py diff`, logs | `[TODO: measure]` |
| §5 | failure counts per category/model; triaged fraction; preflight/verifier/repair counts; failed-idea evidence | `failures_summary.csv`, `failures.csv`, logs; recon failures `[MEASURED]` | mix `[MEASURED]` / `[TODO]` |
| §6 | chosen task score, trajectory step numbers, grade feedback, held/shortcut examples, skill→failure link | `trajectory.json`, `session.log`, `grade.json`, `failures.csv` | `[TODO: measure]` |
| §2 | actual stages/budget verbatim (worker 0.28B, verify 0.15B, repair 0.06B, 75 s/60 s gates, ≤3 verifier convs, ≤2 repair rounds, `DISABLE_*`, `MIRROR_TOOL_RESULTS`) | `pele-harness/README.md`, `serve.py` [TODO line refs] | `[MEASURED: code/README]` |
| §5 | host smoke 80.42 s, 16,564/3,278, 12 req; deliverable 23.7–32.4 s; no-op 50–115 s; cancel 2.0 s; 70+41 tests; host grader fixtures 0.0 / 0.244 | `evidence/host-smoke/`, `evidence/test_*.log`, `notes/host-grade.md` | `[MEASURED]` |
| §5/§6 | 240 s real host run: 210.14 s, 151,382/6,931, 11 calls, 25 req (23 exec reads + 2 harness writes), 0 worker writes, 5/5 members missing, G-01, verifier/repair skipped | `evidence/host-runs/wind-diaphragm-shear-iceman-budget240-20261215-2001/`; `evidence/host_runs_index.json`; `notes/host-grade.md §4` | `[MEASURED]` |
| §7 | judge caveat, hardware counts, unrun tasks, free-vs-sponsor, artifact policy (local-model artifacts allowed + documented; switch `model_api`; kit warns), commit SHA/dirty state, kit status | `task.toml`, `run_meta`, `notes/host-grade.md`, Kaggle overview page `[TODO: screenshot]`, `kit` logs | `[MEASURED]` / `[TODO]` |
| §8 | headroom items; repo/SHA links | `evidence/`, repo | `[TODO]` |

**Tagging examples:** "[MEASURED: results.json run 1217-A4-subq]" (score), "[DERIVED: A4 − A0
from Table 2]" (Δ), "[MEASURED: notes/model-access.md §Two OpenCode Go quirks]" (recon 400),
"[TODO: measure on B4]" (not yet run). If a number comes from a note rather than a raw file,
re-check the raw file before submission.

---

## 13. Writeup assembly order (suggested)

1. Fill evidence per `experiment-plan.md`; run `make_figures.py`; `record_run.py host-index`;
   sanity-check CSVs.
2. Draft is written (`writeup.md`, 1,843 words): replace `[TODO: measure]` cells for Table 1/2/3,
   update §5/§6 with the 1,500 s host run + any full-29 grade, refresh the headline, fill
   repo/SHA/target model.
3. Fill tables from CSVs; run `record_run.py diff` for Δ and task transitions.
4. Fill the **headline last**; check every number appears in a table/figure/evidence file.
5. Count words (`python3 check_wordcount.py writeup.md` target ≤1,850; `wc -w` is an over-count
   with tables); trim §7/§8 if needed; captions/table cells included.
6. Render final cover with final headline + SHA; add Project Links; run submission checklist.

---

## 14. Open questions / decisions for the lead (updated 20:05 IST)

1. **Full-29 / cross-model / ablation runs:** `ple/runs/` is still empty; `eval/run.py` needs
   Docker + world images + judge. Decide whether the writeup's Tables 1–2 use full-29 runs (a
   larger host / long session) or labelled subsets + host runs; if full-29 cannot run before
   freeze, mark dev-mean cells `[not measured]` and lean on host-run evidence in §5/§6 (do not
   call anything a 29-task dev mean without the 29-task run).
2. **1,500 s host run + grading:** in progress (`wind-diaphragm-shear`, `iceman`, `--keep`,
   out `evidence/host-runs/wind-diaphragm-shear-iceman-budget1500-20261215-200452`); when it
   lands: `tools/grade_host_task.sh`, then `record_run.py host-index`, update §5/§6/Table 4 and
   the headline. Grade the 240 s run as `no_submission` 0.0 only if useful (already known: no
   zip; `notes/host-grade.md §4` says ungradable).
3. **Artifacts:** per the Kaggle overview page, local/personal-API-model artifacts from
   `eval/run.py` are permitted with local model + judge documented; switching `model_api` to the
   target `google-cloud/<id>` before commit is permitted but changes the harness digest (kit
   "harness changed" warning). Sponsor access is blocked (no GCP billing; free-tier quota
   0/503). **Decide + schedule the artifact run** (`eval/run.py` with local entry +
   `--model-base-url`, iceman/ple-judge, `--trials 1 --attempts 1`); save the Kaggle overview
   wording/screenshot in `evidence/`; record the kit warnings and the explanation in README +
   §7. `[TODO]`
4. **Ablation knobs:** `DISABLE_*` is implemented in `serve.py` (uncommitted at 20:00; harness-dev
   owns the commit). Confirm it is committed before A0–A4; record `--ablation A0..A4` in
   `run_meta`; no `VERIFY_FANOUT` / `MAX_FIX_ROUNDS` / worker max-tool-rounds env exists — drop
   C1/C2 unless added. Budget ladder = `TASK_BUDGET_SEC`.
5. **Role policy / mirror:** current entry = iceman worker + verifier, `ple-judge` = subq;
   `MIRROR_TOOL_RESULTS=auto` local-only. For C3, keep role policy identical across compared
   models (e.g. worker=verifier=model); decide whether subq (mirror on) and muse (probe first) get
   full A0/A4 pairs. `VERIFIER_MODEL` removed before final submission.
6. **Repo URL/org + 40-char SHA + target `google-cloud/<id>`** for header, cover, Project Links
   `[TODO]`. Harness HEAD is `5bd8682` with `serve.py` dirty at 20:00 (sha `53f119c9…`); commit
   and freeze a clean SHA before the artifact run/writeup.
7. **`harness.py` / README / LICENSE:** `harness.py` now exists (re-exports `solve`, `run_task`,
   `Agent`, `Budget`, …); README rewritten (367 lines); LICENSE Apache-2.0 present. Verify
   `kit files` accepts the repo layout; `SUBMISSION-README` still needs final target-model steps.
8. **Warroom:** `requiredFiles` already points at `pele-writeup/writeup.md` + `figures/figure{1,2,3}_*.png`
   (lead updated 19:36). Independent verification + `add_claim`/`verify_claim` (≥3) still
   `[TODO]` once numbers land.
9. **Kaggle mechanics `[TODO: verify]`:** word-count behaviour, cover dimensions (1200×630),
   Project Links fields, exact deadline timezone; overview-page wording re: local-model
   artifacts (save screenshot).
10. **Triage owner:** host-run failures (240 s now, 1,500 s soon) + eventual full-29 triage →
    `evidence/failures.csv`; refresh `host_runs_index.json`. `failures.calibration.csv` has the
    first row.

## 15. Appendix — shorthand glossary for the writer (not part of the word count)

- **Dev mean (29):** mean of per-task scores over all 29 public dev tasks; missing/unmeasured
  tasks count 0. Only a run with all 29 task rows is a dev mean; `--tasks` runs are subsets.
- **A0 / A1 / A2 / A3 / A4:** attenuation by `DISABLE_*` env switches — A0 all four off; A1 plan
  only; A2 +preflight; A3 +verify (repair off); A4 full. A2/A3 are detection-only (repair
  disabled), so score Δ≈0 is expected; A3→A4 is the repair effect. **B1/B2/B4:** A4 at
  `TASK_BUDGET_SEC` 1200/1800/6000 (B3 = A4 at 3600). **X_<model>_*:** cross-model runs.
  **R0:** optional stock `local-model` reference (6-h cap, not budget-matched).
- **Verifier conversations:** one fresh, read-only verifier per round, up to three (round 1,
  round 2/re-verify, final re-check); there is no parallel fan-out and no separate planner role
  (the plan is `record_plan` inside the worker thread).
- **Host run:** single dev task through `tools/real_task_runner.py` (bwrap, no Docker) → raw
  `evidence/host-runs/<run-id>/result.json`; graded separately by `tools/host_grade.py` →
  `evidence/host-grade/<run-id>/summary.json`; curated index `evidence/host_runs_index.json`.
  Not a 29-task mean and not an `eval/run.py` artifact run.
- **MIRROR_TOOL_RESULTS=auto:** local-dev only; appends tool outputs as a text user message for
  `openai-compatible` entries (on) and is off for `google-cloud` (standard tool messages).
- **Checks / rubric / checks-judge:** programmatic grader / LLM-judge rubric / both.
- **World task:** a task whose environment runs 8–16 MCP app servers (email, docs, CAD, tracking,
  wiki, ...); app state is part of the deliverable.
- **Model calls:** completed `POST /v1/chat/completions` requests in the proxy log for that model
  during the run window (retries counted separately).
- **Wall hours:** Σ per-task agent execution seconds / 3600 (`wall_hours` in
  `runs_summary.csv`); actual run elapsed time is `wall_clock_sec` in `run_meta.json`.
- **Local judge:** `ple-judge` → subq-savant-1.4-free; approximates the leaderboard judge
  (Claude Opus 5.5) for `rubric`/`checks-judge` tasks only.
- **Free-base model:** an OpenCode Go free model used for local dev only; **not** submission-valid
  for artifacts.
