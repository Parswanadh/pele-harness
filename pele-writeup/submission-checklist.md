# Stage 1 submission checklist — PELE

**Freeze:** 2026-12-29. **Deadline:** 2027-01-05. **Written:** 2026-12-15; **updated 20:15 IST**
(actual harness, host runs, local-model artifact policy, writeup paths, warroom paths).
**Scope:** the checkboxes below are the final-submission gates for the **repo**, **artifacts**,
**writeup + figures + cover**, **40-char SHA / Project Links**, and **Kaggle submission**. The three
required figures and the 2,000-word writeup are Stage-1 deliverables that `kit check` does **not**
check (`notes/kit-requirements.md` §6.4, §6.7).

**Key update — artifact policy (per Kaggle overview page, lead 2026-12-15):** artifacts generated
by `eval/run.py` with a **local/personal-API model are allowed** provided the local model and judge
are documented. Switching `submission.yaml`'s `model_api` to the target `google-cloud/<id>` before
the final commit is permitted but changes the harness digest, so `kit` warns "harness changed" /
"made by an earlier harness" — **expected**, record the warnings and the explanation. Sponsor-model
access is blocked locally (no GCP billing; Google API free-tier quota 0/503), so the plan is
**free-model artifacts (iceman worker+verifier, `ple-judge` = subq) + explicit documentation**
unless access appears. Save the Kaggle overview wording/screenshot in `evidence/` `[TODO: lead]`.

**Legend:** `[ ]` to do · `[x]` done · `[BLOCKING]` stops submission · `[TODO: verify]` read the
live Kaggle page / the actual repo before ticking. Sources: `notes/kit-requirements.md` §1–§3,
§6; `notes/harness-architecture.md` §6.5; `reports/hackathon-top5.md`; workspace `AGENTS.md`.

---

## 0. Timeline (today = 2026-12-15; 14 days to freeze, 21 to deadline)

| When | Gate | What must be true |
|---|---|---|
| **Now (Dec 15, 20:15)** | Harness implemented; mock 4/4 PASS; 70+41 tests pass; 240 s real host run done; 1,500 s run in progress | `harness.py`/`preflight.py`/README exist; `DISABLE_*` present uncommitted; **no artifacts, no full-29 run**; host grader validated; 240 s run = no deliverable, G-01 caught by preflight |
| **Dec 15–16** | 1,500 s host run + grade; host contrasts (A0 vs A4; subq±mirror); `DISABLE_*` committed; full-29 route decided | host runs fed into `host_runs_index.json`, `failures.calibration.csv`, §5/§6/Table 4; clean harness SHA |
| **Dec 16–19** | Full-29 A0/A4 if a Docker host exists; otherwise lock writeup to host-run evidence | Tables 1–2 dev means from `eval/run.py` full runs, or explicit `[not measured]`; host-run A0/A4 contrast |
| **Dec 19–22** | **Artifact run** with local entry + `--model-base-url`; `kit artifacts`; commit; switch `model_api` to target; push | artifacts from `eval/run.py` on final harness; expected "harness changed" warning recorded; 40-char SHA; local model + judge documented |
| **Dec 22–25** | Cross-model / ablation / triage as time allows; fill Tables 1–3; regenerate figures | every number in tables/figures traceable; triage coverage stated |
| **Dec 26–27** | Writeup + cover + Project Links + Kaggle submission | `check_wordcount` ≤ 1,850 (hard < 2,000); 3 figures; cover; SHA at top; confirmation saved |
| **Dec 28** | Independent verification / buffer | another agent verifies evidence + links + word count; warroom claims verified (≥3); gate; snapshot |
| **Dec 29** | **FREEZE** | no scope changes, no harness edits, no new experiments — packaging, writeup, submission only |
| **Jan 5** | **Deadline** | submit before Dec 29; do not rely on the final day/timezone |

---

## 1. Repository (public GitHub, own git repo at its root)

### 1.1 Location and provenance
- [ ] `pele-harness/` is the root of its **own** git repo (not inside the `ple` clone; not a subfolder). `[BLOCKING]`
- [ ] Public GitHub repo created; `origin` points at it; `git ls-remote origin` shows the submitted commit.
- [ ] Final commit is a **40-char SHA** (full hex; not a short SHA, not a branch/tag). Record:
      `git -C pele-harness rev-parse HEAD` → `________________` (40 chars) `[TODO: fill]`
- [ ] `git -C pele-harness status --porcelain` is **empty** at the final SHA (no uncommitted changes,
      no untracked non-ignored files, no `assume-unchanged`/`skip-worktree` flags). `[BLOCKING]`
- [ ] Working tree at the final SHA equals what `kit check`/`kit artifacts` reviewed (they read the
      working tree, not the commit; commit once they pass, then re-run `kit check`).
- [ ] Repo size incl. `.git` ≤ **1 GiB**; branch history warning at 512 MiB; squash old artifact runs
      if history bloats (`du -sh pele-harness/.git`). `[TODO: measure]`
- [ ] No **Git LFS** for harness files or artifacts; no symlinks with `core.symlinks=false`; no
      submodules unless public `https://` and fetched. `[BLOCKING if violated]`

### 1.2 Root files (the Stage-1 repo recipe)
- [ ] `submission.yaml` at repo root (fixed name; not in a subfolder). `[BLOCKING]`
- [ ] `serve.py` at repo root (entry named by `serve:`; `{src}/serve.py` exists). `[BLOCKING]`
- [x] `harness.py` at repo root — **exists** (re-exports `solve`, `run_task`, `Agent`, `Budget`,
      `role_model`, manifest/gap/final helpers from `serve.py`; runnable as `python harness.py`).
      `serve.py` remains the `serve:` entry. Verify it matches the final commit.
- [ ] `README.md` — **rewritten 20:00** (367 lines: design, stages, preflight checks, verifier
      read-only guarantees, budget schedule, tools/MCP, local-dev mirror, env vars, tests, known
      limits). Before the final SHA: update the final target-model/local-artifact steps and the
      "harness changed" warning explanation. Attribution for Apache-2.0 sample code is present.
- [ ] `LICENSE` at repo root — **Apache-2.0** (copy `ple/LICENSE`; keep Apache headers on copied
      sample code) or MIT. `[BLOCKING for Stage-1 completeness]`
- [ ] `requirements.txt`, `serve.py`/`harness.py` modules, `taskbridge.py` (if used), `preflight.py`
      (or equivalent), `.gitignore` (ignores `*.env`, `.venv/`, `__pycache__/`, `*.pyc`, `runs/`).
- [ ] **No secrets**: no `local.env`, `.env`, API keys, tokens, `OPENCODE_API_KEY`, proxy URLs with
      credentials, or key-like strings (`sk-`, `AIza`, `hf_`, `ghp_`, `BEGIN PRIVATE KEY`) in tracked
      files; `kit check` key-scans and **fails** on key-like strings in harness files. `[BLOCKING]`
- [ ] No `runs/` or `local.env` committed; no `.venv` committed; no `__pycache__`; no proxy script
      that embeds the upstream key.
- [ ] Do **not** add the writeup/figures/evidence into `pele-harness/` **after** the artifact run:
      any tracked-file change alters `harness.tree` and the manifest/provenance warnings
      (`kit artifacts`: "the harness changed after these artifacts were made"). Keep the writeup
      package in `pele-writeup/` (or publish it separately) and link to it from the writeup.
      **Exception:** if the team decides the writeup/figures belong in the repo, add them **before**
      the final commit + artifact run, and rerun artifacts after.

### 1.3 `submission.yaml` (current local form → final form)
- [ ] Only allowed top-level keys: `name`, `model_api`, `model_base_url` (local only, not for
      google-cloud), `install`, `serve`, `env`; file ≤ 16 KiB; valid YAML; UTF-8.
- [ ] `name`: 2–39 chars `[a-z0-9-]`, starts with letter/digit (`pele-harness`).
- [ ] **Current local entry** (for the artifact run): `model_api: openai-compatible/iceman-contributor-free`,
      `model_base_url: https://llm.example.org/v1` (overridden by `--model-base-url
      http://localhost:4010/v1`), `env`: `MAX_OUTPUT_TOKENS=16000`, `COMPACT_AT_TOKENS=150000`,
      `CONTEXT_WINDOW=4194304`, `TASK_BUDGET_SEC=3600`, `VERIFIER_MODEL=iceman-contributor-free`,
      `PYTHONDONTWRITEBYTECODE=1`. **This is what produces the artifacts** (documented local model
      + judge `ple-judge`).
- [ ] **Final form**: `model_api: google-cloud/<id>` — one of the 11 ids in the kit:
      `gemini-4-argon`, `gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`, `gemini-3.8-flash`,
      `gemini-3.1-pro-preview`, `claude-opus-5-5`, `gpt-oss-120b`, `glm-5.2`, `gemma-4-26b`,
      `llama-4-maverick`. Chosen target: `________________` `[TODO: fill; A/B from §3]`.
      `[BLOCKING]` (non-`google-cloud` entries are `own-model` and never ready).
- [ ] **No `model_base_url`** for the `google-cloud` entry; no proxy URL; no `VERIFIER_MODEL`,
      `PLANNER_MODEL`, `REPAIR_MODEL`, free-model ids, or `JUDGE_*` in `env`.
- [ ] `env` values are **quoted strings** (`"3600"`, `"true"`); no reserved names (`PORT`, `HOME`,
      `MODEL_*`, `OPENAI_*`, `ANTHROPIC_*`, `GEMINI_*`, `*_PROXY`); no `${...}`, newlines, or keys.
- [ ] `install` ≤ 30 min; installs all runtime deps under `/opt/harness`; `serve` runs
      `/opt/harness/venv/bin/python {src}/serve.py` (or equivalent) and accepts a WebSocket on
      `0.0.0.0:$PORT` within 120 s.
- [ ] `PYTHONDONTWRITEBYTECODE: "1"` in `env` (read-only `/opt/harness`); `TASK_BUDGET_SEC` set to
      the final target (3600); `MAX_OUTPUT_TOKENS` / `COMPACT_AT_TOKENS` / `CONTEXT_WINDOW` matched
      to the chosen model (`claude-opus-5-5`: no forced tool choice / temperature; `gpt-oss`:
      131k window; see `notes/harness-architecture.md` §5.3).
- [ ] `model_api` matches the model the harness **actually calls** (the key is scoped; wrong model →
      403 in evaluation). `[BLOCKING]`

---

## 2. Artifacts and `kit` gates

### 2.1 How the artifacts must be produced (updated policy)

- [ ] `artifacts/` is generated by **`eval/run.py pele-harness`** (NOT `--url`, NOT the host runner,
      NOT hand-made, NOT another harness). `[BLOCKING]`
- [ ] Per the Kaggle overview page, **local/personal-API-model artifacts are allowed** if the local
      model and judge are documented. Current local entry: `openai-compatible/iceman-contributor-free`
      (worker + verifier), judge `ple-judge` = `subq-savant-1.4-free`, proxy `:4010`. Document both
      in README + writeup §7 + the artifact-run record. `[TODO: save overview screenshot]`
- [ ] The artifact run uses the **final harness** commit and the local `submission.yaml`; no harness
      edit after the run (`kit artifacts` will warn "harness changed" only after the target-model
      switch — see below). Commit harness + artifacts together.
- [ ] After the artifact commit, switch `submission.yaml` to the target `google-cloud/<id>` (remove
      `model_base_url`, `VERIFIER_MODEL`, local env; keep `TASK_BUDGET_SEC`,
      `PYTHONDONTWRITEBYTECODE`, model-window env), commit, push. `kit` will then warn
      "harness changed" / "made by an earlier harness"/manifest mismatch — **expected**; record
      the warnings and the explanation (local-model artifacts, documented; target model declared)
      in `evidence/` and §7. Do **not** regenerate artifacts with the free model after the switch;
      do **not** edit artifacts by hand.
- [ ] If sponsor-model access appears before the artifact run: prefer running artifacts with the
      declared `google-cloud/<id>` endpoint (no local overrides); the "harness changed" caveat and
      the 6-h-cap mismatch disappear; regenerate artifacts after the switch.
- [ ] All **29/29** dev tasks usable if feasible. Partial is accepted; each missing/invalid task
      scores **0**; report `artifacts: X of 29 dev tasks usable`.
- [ ] `artifacts/` unpacked (not `artifacts.zip`), committed (not gitignored, not LFS), tracked in
      git, with `manifest.json`, `.gitattributes`, `.gitignore` written by the kit (do not edit).
- [ ] Limits: whole `artifacts/` ≤ **512 MiB** / ≤ **10,000** files; per task ≤ 256 MiB / 2,000
      files; per file ≤ 95 MiB; `final_message.md` ≤ 1 MiB; trajectory ≤ 32 MiB; no symlinks; no
      bad paths; no case collisions; no empty task folders.
- [ ] No key-like strings inside artifacts; no stale `.plebench-` leftovers.

### 2.2 Commands (run from the `ple` repo root; `local.env` outside the entry)

```bash
cd /home/parshu/projects/kaggle/ple
curl -s http://localhost:4010/health            # proxy must be up for the local model
uv run python -m kit validate ../pele-harness

# 1) artifact run with the CURRENT local entry (iceman + ple-judge, proxy :4010):
#    local openai-compatible entries need --model-base-url; run WITHOUT --no-export.
uv run python eval/run.py ../pele-harness --env-file ../local.env \
  --model-base-url http://localhost:4010/v1 \
  --trials 1 --attempts 1 \
  --out /home/parshu/projects/kaggle/ple/runs/final-artifacts-$(date +%m%d)
#    (or run missing/heavy tasks with --tasks, then `kit artifacts --from <run>` to merge)

# 2) review + commit harness and artifacts together:
uv run python -m kit artifacts ../pele-harness
git -C ../pele-harness add -A
git -C ../pele-harness commit -m "artifacts: local-model run (iceman worker+verifier, ple-judge)"
git -C ../pele-harness status --porcelain        # expect clean

# 3) switch submission.yaml to target google-cloud/<id> (no model_base_url/VERIFIER_MODEL/local
#    env; keep TASK_BUDGET_SEC etc.), commit + push; record the SHA.
git -C ../pele-harness add submission.yaml README.md
git -C ../pele-harness commit -m "submission: google-cloud/<id> target; local-model artifacts documented"
git -C ../pele-harness push
git -C ../pele-harness rev-parse HEAD            # 40-char SHA -> writeup + Project Links

# 4) kit checks: record the EXACT output. Local entry -> own-model/not ready (expected).
uv run python -m kit check ../pele-harness --env-file ../local.env \
  --model-base-url http://localhost:4010/v1 --cancel-test 2>&1 | tee ../pele-writeup/evidence/kit-check-local.log
#    target google-cloud entry without sponsor endpoint -> model-probe failure (expected here);
#    with a sponsor proxy: --env-file ../final.env (MODEL_PROXY_URL/KEY) -> aim for ready.
#    Do NOT claim "ready to submit" unless it prints so.

# 5) optional offline preview of the committed artifacts (needs judge; local-only signal):
uv run python eval/run.py --artifacts ../pele-harness --env-file ../local.env \
  --out /home/parshu/projects/kaggle/ple/runs/final-replay-$(date +%m%d)
```

### 2.3 What "pass" looks like (update for local-model artifacts)

- [ ] `kit artifacts ../pele-harness` exits **0**; read warnings. Expected with the documented
      local-model plan: "harness changed" / "made by an earlier harness"/manifest mismatch after the
      target-model switch — record the exact lines and the explanation; **unexpected** (treat as
      failures in spirit): missing tasks, uncommitted files under artifacts, stale index, corrupt or
      ignored artifacts, size limits.
- [ ] Manifest recorded: `manifest.harness.model_api` = `openai-compatible/iceman-contributor-free`,
      `harness.tree` = local artifact-run tree, `harness.dirty` false; artifact count
      (`artifacts: X of 29 dev tasks usable`) and `kit artifacts` output saved in `evidence/`.
- [ ] `kit check`:
      - local entry → `own-model` / not ready; stages up to artifacts pass; log saved
        `evidence/kit-check-local.log`;
      - target `google-cloud` entry: `ready to submit` **only if** a real sponsor endpoint answers
        the model probe; without it, record the probe failure and rely on the Kaggle overview
        local-artifact allowance + documentation (escalate if the lead finds a proxy).
- [ ] Post-switch repo state: `submission.yaml` declares `google-cloud/<id>`; no `model_base_url`,
      no `VERIFIER_MODEL`, no local/free model ids, no keys; `harness.py`, `serve.py`, `README.md`,
      `LICENSE`, `artifacts/` present; clean tree; 40-char SHA pushed.
- [ ] `git check-ignore -v pele-harness/artifacts/manifest.json` → not ignored;
      `git ls-files pele-harness/artifacts | wc -l` matches file count; repo ≤ 1 GiB.
- [ ] Optional `eval/run.py --artifacts` preview score recorded (local judge only) `[TODO]`.
- [ ] Kaggle overview wording on local-model artifacts saved/screenshot in `evidence/` `[TODO]`.

### 2.4 Common failure modes (updated)

| Symptom | Cause | Fix / reading |
|---|---|---|
| `not ready: ... own-model` (local entry) | `model_api` is `openai-compatible/*` | expected for the local artifact run; don't claim ready; switch to target `google-cloud/<id>` for the final submission |
| model-probe failure after target switch, no sponsor proxy | no endpoint serving the declared model | expected in the blocked-sponsor situation; record; rely on documented local-model artifacts per Kaggle overview; escalate if access appears |
| "harness changed after these artifacts were made" | `submission.yaml`/README switched to target after the artifact run | **expected**; keep the explanation + warning in evidence/README/§7; do not regenerate with the free model after the switch |
| "made by an earlier harness" (task) | artifacts from an older commit than HEAD | ensure artifacts came from the final harness commit; if a task was re-run, `kit artifacts --from <run>` |
| `artifacts: N of 29` with N < 29 | missing/failed tasks | each missing = 0; re-run missing tasks, merge with `kit artifacts --from <run>`, commit |
| `kit check` fails `files` (superseded) | uncommitted files / key strings / LFS / symlink | commit; remove keys; no LFS/symlinks; clean `.gitignore` |
| artifact zip >/limits | huge deliverables | trim per limits; `eval/run.py` drops oversized trajectory, warns |
| artifacts ignored by git | `.gitignore` pattern | `git add -f artifacts`; check `kit artifacts` |
| `--no-smoke` never ready | smoke skipped | run without `--no-smoke` when seeking ready |
| `--cancel-test` skipped | task ended before cancel | rerun; record; `ready` needs it to run |

## 3. Writeup, figures, cover

### 3.1 Text (Kaggle writeup body) — **draft exists**
- [x] File: `pele-writeup/writeup.md` (single source; copy into Kaggle). Draft written
      2026-12-15 20:05; title, repo/SHA/target placeholders at top. **Current count: 1,843
      conservative words (`wc -w` 1,918)** — under the 1,850 target; Tables 1–3 are still `[TODO]`
      skeletons to insert (~200 words reserved), so re-count after filling.
- [ ] **≤ 2,000 words**; target `check_wordcount` ≤ **1,850**; count with:
      `python3 pele-writeup/check_wordcount.py pele-writeup/writeup.md` (markdown stripped, alnum
      tokens — the realistic count) and `wc -w pele-writeup/writeup.md` (an over-count when tables
      are present: `wc -w` counts `|` pipes and separator rows as words). `[BLOCKING if > 2,000 on
      either measure; trim to ≤ 1,850 on check_wordcount]`
- [ ] **Headline finding** is within the first ~200 words (before §1): current draft leads with
      host-side 4/4 scenarios + 70+41 tests + the 240 s `wind-diaphragm-shear` false-completion
      claim caught by preflight; replace/augment with the A0→A4 dev-mean + cross-model effect once
      Table 1/2 exist, and remove `[TODO]` from the headline **only** when those numbers do.
- [ ] **Table 4 is filled** from the 240 s host run (5-step engineer-vs-agent walkthrough).
      **Tables 1–3 are `[TODO]` skeletons** to fill from `runs_summary.csv` /
      `failures_summary.csv`; keep the 8-category taxonomy and the A0–A4 `DISABLE_*` mapping.
- [ ] All 5 rubric criteria addressed per `outline.md` §0: C1 real host-run failure +
      ablation/failed-ideas; C2 §6 walkthrough; C3 ≥2 models + Table 1 + helps-all-vs-one + target
      model; C4 budget/plateau/headroom; C5 plain language + headline + 3 figures + cover.
- [ ] Plain-language check: an ML researcher with no civil/mechanical/electrical background can
      follow it; gloss "governing edition", "callout", "unit shear", "MCP app", "checks/rubric";
      no unexplained abbreviations (PELE, MCP, IFC, AHJ, DXF, ...).
- [ ] Every quantitative claim tagged `[MEASURED]`/`[DERIVED]`/`[TODO]`; final text has no `[TODO]`
      (or an explicit "not measured" limitation); no number copied from notes prose without
      re-checking the raw file; no fabricated numbers; no hidden-task details.
- [ ] Consistent metric names: "dev mean (29)", "agent wall time", "model calls", "Δ vs A0".
- [ ] §7 states: local free models vs sponsor target, local judge ≠ leaderboard judge, one trial,
      host-vs-Docker, 240 s calibration caveat, artifact policy + "harness changed" warning, fair
      play.
- [ ] Word-count buffer: if `check_wordcount` > 1,850, cut §7/§8 prose; never delete evidence.

### 3.2 Required figures (3), cover, and **drafted state**
- [x] `figure1_architecture.png` (+ `.svg`): **regenerated for the actual implementation** (worker
      plan+execute → preflight → verifier → repair → final gate; model endpoint; MCP; evidence band;
      footer with `DISABLE_*`, budget thresholds, local-only mirror). Target-model label
      `[TODO: fill]` (`--target-model google-cloud/<id>`) and re-render before submission.
- [ ] `figure2_score_vs_cost.png` (+ `.svg`): placeholder "no runs yet" until `eval/run.py` runs
      exist; then real full-29/partial runs only; hollow `[k/29]`; budget-ladder line; caption.
- [ ] `figure3_failure_breakdown.png` (+ `.svg`): placeholder "NO DATA YET"; the 240 s host-run
      labels live in `evidence/failures.calibration.csv` and are **not** the 29-task breakdown;
      fill `evidence/failures.csv` for the reference config then re-render; title/config filter
      matches the described run; counts match `failures_summary.csv`/Table 3.
- [ ] Figure captions self-contained and ≤ ~20 words (draft has all three); figures referenced by
      number; PNGs ≥ 3000 px wide at 200 dpi; no clipped/overlapping labels.
- [ ] `figures/cover.png` (1200×630): script updated to 5 flow chips (worker, preflight, verify,
      repair, final); render with `--cover --headline "<final headline>" --repo-sha <SHA>
      --target-model google-cloud/<id>`; no number not in tables/evidence; upload to Kaggle cover
      field; verify dimensions on the page `[TODO]`. (Separate from the 3 figures.)
- [ ] `make_figures.py` runs clean from a fresh shell; `runs_summary.csv`, `failures_summary.csv`,
      `figure3_counts.csv` regenerated; `figures/` is the exact set embedded.
- [ ] Interpreter: `/usr/bin/python3` (mpl 3.10.9) or `/home/parshu/miniconda3/bin/python3`
      (mpl 3.11.0); default `python3` (3.14) lacks matplotlib and prints instructions (exit 2).
      Note the interpreter used in README/evidence.

### 3.3 Traceability (updated for host runs)
- [ ] `evidence/runs/` (when full-29/subset eval runs exist): `results.json` + `run_meta.json`;
      raw run dirs exist under `ple/runs/`.
- [ ] `evidence/host_runs_index.json` refreshed (`python3 record_run.py host-index`); cited host
      runs have raw `result.json` (+ graded `summary.json` when graded); 240 s run evidence copied
      under `evidence/host-runs/wind-diaphragm-shear-iceman-budget240-20261215-2001/`.
- [ ] `evidence/host-smoke/` (smoke + deliverable/noop/cancel results, log), `evidence/test_preflight.log`
      (70 tests OK), `evidence/test_budget.log` (41 tests OK), `evidence/host-test.md` copied.
- [ ] `evidence/failures.calibration.csv` for early host-run labels; `evidence/failures.csv` with
      evidence locators for the reference config; triaged coverage stated in §5 (host vs full-29).
- [ ] `evidence/runs_index.json` has `model_calls`, `budget`, `ablation`, `commit`, `cost_usd`;
      `runs_summary.csv` shows `partial == False` for every Table 1 run and
      `score_reported == dev_mean_29`.
- [ ] Table 2 Δ/task transitions from `record_run.py diff`; Table 1 from `runs_summary.csv`;
      Table 3 from `failures_summary.csv`; headline from Table 2/Fig. 2/3 or the host-run evidence.

## 4. 40-char SHA, Project Links, and the top-of-writeup line

- [ ] Final harness SHA = `git -C pele-harness rev-parse HEAD` → `________________________________________`
      (40 hex chars). `[TODO: fill]` `[BLOCKING]`
- [ ] The SHA is **pushed** to the public GitHub repo and equals the remote HEAD at submission time
      (`git ls-remote origin HEAD`); no newer unpushed commits; the commit contains
      `submission.yaml` (final `google-cloud/<id>`), `serve.py`, `harness.py`, `README.md`,
      `LICENSE`, `artifacts/`.
- [ ] The **same** 40-char SHA appears: (a) at the top of the writeup, (b) under Kaggle
      **Project Links**, (c) in `figures/cover.png` `--repo-sha` if used, (d) in the final report.
- [ ] Kaggle **Project Links** set: GitHub repo URL (public) + optional evidence/figures link;
      verify clickable + public (open in a logged-out/incognito window). `[TODO: verify fields on
      live Kaggle page]`
- [ ] The writeup/figures/evidence package lives in `pele-writeup/` (NOT in `pele-harness/` after
      the artifact run — that would change `harness.tree`). Publish it separately or link the
      evidence paths from the writeup; `warroom/config.json` `requiredFiles` already points at
      `pele-writeup/writeup.md` + `figures/figure{1,2,3}_*.png` (lead updated 19:36). If the
      package is not published, say the evidence folder is available on request and keep every
      cited claim reproducible from `pele-writeup/evidence/`.
- [ ] No short SHA, no branch name, no "latest" link in place of the 40-char SHA.

---

## 5. Kaggle submission mechanics `[TODO: verify on live page while signed in]`

The site says entries are submitted on Kaggle (`kaggle.com/competitions/physical-engineerings-last-exam`),
Stage 1 = writeup + repo link + figures + cover; the repo docs do not spell out the form fields
(`notes/kit-requirements.md` §6.4). Verify while signed in and record screenshots:
- [ ] Team/account: correct team, rules accepted; competition join confirmed.
- [ ] Kaggle **Writeup** created: title, body (≤ 2,000 words), cover image uploaded, figures
      embedded/attached, Project Links set (repo + SHA).
- [ ] Submission actually recorded: click Submit/Save; confirm the writeup appears under the
      competition's **My Submissions / Writeups** and any required "submit" step is complete
      (saving a draft ≠ submitting).
- [ ] Confirmation captured: URL + timestamp + screenshot; save in `pele-writeup/evidence/` or
      notes; record with `warroom submit` if the team uses it.
- [ ] Target model in `submission.yaml` matches the model named in the writeup/Table 1
      (`google-cloud/<id>`).
- [ ] Deadline/time zone confirmed from the official page (assume no extension; submit by Dec 28–29).
- [ ] Kaggle's word-count behaviour checked (does it count tables/captions/pipes?); our
      `check_wordcount` stays ≤ 1,850 and `wc -w` is reported too — keep both below 2,000 if possible.
- [ ] Stage-2 requirements understood: Top 100; hidden 56 tasks; 3 runs/harness/model; organizer-paid
      model/eval compute; key scoped to declared model; no web/third-party endpoints.

---

## 6. Independent verification and warroom (no self-verification)

- [ ] A **different agent** (critic/lead, not the author) verifies: (a) headline/Table 1/2/3
      numbers against `runs_summary.csv`/`failures_summary.csv`/raw `results.json`; (b) the 40-char
      SHA and Project Links; (c) word count + figure regeneration; (d) artifact manifest provenance
      (`model_api`, `tree`, `dirty`). Record in `warroom` (`add_claim` → `verify_claim` by a
      different agent; ≥ 3 verified claims per `warroom/config.json`; `gate`).
- [ ] `warroom status`/`gate` clean before submission; `warroom submit` recorded after the Kaggle
      submission (channel/ref).
- [x] **Warroom paths updated (lead, 19:36):** `warroom/config.json` `requiredFiles` now lists
      `pele-writeup/writeup.md` and `pele-writeup/figures/figure{1,2,3}_*.png` (plus
      `pele-harness/{submission.yaml,serve.py,harness.py,LICENSE,artifacts}`). Verify `warroom gate`
      passes; do not add the writeup package to `pele-harness/` after the artifact run.
- [ ] Evidence claims to verify (≥3): (i) 240 s host-run outcome (no deliverable, G-01, verifier/
      repair skipped) against `evidence/host-runs/.../result.json` + `notes/host-grade.md §4`;
      (ii) host-smoke numbers against `evidence/host-smoke/*.json`; (iii) once they exist, Table 1/2
      dev means against `runs_summary.csv` and manifest/artifact provenance; (iv) 40-char SHA,
      word count, figures.
- [ ] Final snapshot: tar/checksum writeup + figures + evidence + final SHA + confirmation
      (`pele-writeup/evidence/final-snapshot-<date>.txt`).

---

## 7. Freeze (Dec 29) and deadline (Jan 5)

- [ ] **Dec 29 freeze:** no new experiments, no harness edits, no scope changes; only packaging,
      writeup/cover fixes, link checks, and submission.
- [ ] After freeze: rerun `make_figures.py` only if evidence/figures are wrong (and then re-verify
      the 3 figures + captions); do not touch `pele-harness/` or re-run artifacts.
- [ ] If a `[BLOCKING]` item is still open at freeze, escalate immediately — a submission with a
      documented `[not measured]` limitation or partial artifacts is still better than a missed
      deadline, but an invalid artifact set or missing SHA means no valid entry.
- [ ] Submit before the last day; save confirmation; `warroom gate`/`submit`; final report to the
      user with the SHA, links, artifact count, word count, and open `[TODO]` items.

---

## 8. Final sign-off (copy-paste)

```
PELE Stage 1 — final sign-off                    date: __________  by: __________
Repo:            github.com/____________________ @ <40-char SHA: ________________________________________>
Commit contains: submission.yaml(gcloud/<id>) [ ]  serve.py [ ]  harness.py [ ]  README.md [ ]  LICENSE [ ]  artifacts/ [ ]  clean tree [ ]
Target model:    google-cloud/__________________ (matches closed writeup + cover)
Artifact model:  local openai-compatible/iceman-contributor-free + judge ple-judge, documented [ ]   OR sponsor google-cloud/<id> [ ]
kit artifacts:   exit 0 [ ]    artifacts: ____ of 29 dev tasks usable [ ]   size ____ MiB / ____ files [ ]
manifest:        harness.model_api = ____________  harness.tree = ____________  dirty false [ ]  artifacts committed [ ]
kit check:       local entry own-model/not-ready [ ]  target entry: ready [ ] / probe blocked (recorded) [ ]   logs saved [ ]
"harness changed" warning after target switch recorded + explained in README/§7 [ ]  (or sponsor artifacts, no warning [ ])
Figures:         figure1_architecture [ ]  figure2_score_vs_cost [ ]  figure3_failure_breakdown [ ]  cover.png [ ]  regenerated after final evidence [ ]
Writeup:         check_wordcount = ____ (≤1,850) [ ]  wc -w = ____ (info; ≤2,000 if possible) [ ]  headline at top [ ]  no [TODO] [ ]  all 5 criteria [ ]
Tables:          Table 1 __/4 rows [ ]  Table 2 __/9 rows [ ]  Table 3 __/8 rows [ ]  Table 4 filled [ ]  (unfilled rows marked [not measured] with a sentence)
Links:           SHA at top of writeup [ ]  Project Links set [ ]  public repo verified logged-out [ ]  evidence link [ ]
Kaggle:          writeup submitted [ ]  cover uploaded [ ]  confirmation saved [ ]  deadline/timezone verified [ ]
Warroom:         claims verified by different agent (≥3) [ ]  gate [ ]  submit recorded [ ]
Host evidence:   1500 s run graded + indexed [ ]  240 s row triaged [ ]  full-29 triage (if any) [ ]  other host contrasts [ ]
Open [BLOCKING]: ________________________________________________________________________________
Open [TODO]:     ________________________________________________________________________________
```

---

## 9. Open items that need a human decision now (updated 20:15 IST)

1. **Artifact run + target switch plan** — per the Kaggle overview page, local-model artifacts from
   `eval/run.py` are allowed with the local model + judge documented; switching `model_api` to the
   target `google-cloud/<id>` before commit is permitted (kit warns "harness changed"). Sponsor
   access is blocked (no GCP billing; free-tier quota 0/503), so the plan is **local-model
   artifacts + documentation** unless access appears. Save the overview wording/screenshot in
   `evidence/`; assign an owner/date for the artifact run (needs Docker + images + judge; 29 tasks;
   ~8–20 h est.). `[TODO]`
2. **Repository URL + final 40-char SHA + target `google-cloud/<id>`** — needed for Project Links,
   top of writeup, cover, artifact switch. Harness HEAD is `5bd8682` with `serve.py` dirty at
   20:00 (`53f119c9…`); commit the ablation switches (`DISABLE_*`) + final README, then freeze a
   clean SHA before the artifact run.
3. **Full-29 / cross-model / ablation evidence** — `ple/runs/` is empty; host runs cover
   `wind-diaphragm-shear` only. Decide: full-29 `eval/run.py` A0/A4 on a Docker host, or host-run
   contrasts + `[not measured]` dev-mean cells. `[TODO]`
4. **1,500 s host run** — lands ~20:30; who grades (`tools/grade_host_task.sh`), indexes
   (`record_run.py host-index`), and updates §5/§6/Table 4/headline? Which 2–3 contrast tasks next?
5. **Triage owner** — 240 s row is in `evidence/failures.calibration.csv`; 1,500 s + contrasts +
   any full-29 → `evidence/failures.csv`; keep host coverage separate from 29-task coverage.
6. **`--repo-sha` on cover** — regenerate after the final commit; do not print a pre-final SHA.
7. **Kaggle mechanics `[TODO: verify]`** — writeup form fields, word counting, cover dimensions,
   Project Links fields, exact deadline timezone, and the local-artifact allowance wording; read
   the live page while signed in.
8. **Warroom** — `requiredFiles` updated; run `warroom gate`; verify ≥3 claims by a different agent
   before `submit`.
