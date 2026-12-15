# PELE Stage 1 evidence pack

Companion to the Kaggle writeup (source text: `../writeup.md` in the workspace;
not committed here so the commit SHA in its header can name the commit that
contains everything else). Reproduce the figures with:

```bash
/usr/bin/python3 make_figures.py --runs-dir evidence/runs \
  --runs-index evidence/runs_index.json --cover \
  --headline "Plan. Check. Verify. Repair." \
  --target-model "google-cloud/claude-opus-5-5"
```

- `figures/`: `figure1_architecture.png`, `figure2_score_vs_cost.png`,
  `figure3_failure_breakdown.png`, `cover.png` (1200x630), plus SVG/CSV.
- `evidence/failures.csv`: triaged failure incidents (task, model, config,
  category, count, severity, evidence path, note). Categories: misread drawing
  callout, wrong code clause, calculation/method error, unit error, stopped
  early, missing deliverable, format/registration, app-state action missing,
  crash/timeout (429 empties), plus `unmeasured` coverage markers.
- `evidence/runs/`: PLE-style per-run results + meta (host runs wrapped, official
  runs copied by `record_run.py`); `evidence/runs_index.json` holds labels.
- `evidence/host-runs/` + `evidence/host-grade/`: raw bwrap host runs and
  independent re-grades (`VERIFICATION.md` in each re-grade dir).
- `notes/`: independent verification records (`c08-verify.md` ... `c11-verify.md`),
  official run log (`official-v2-runs.md`), host-grader/host-run/host-test notes.

Excluded from scored claims: 5 official 3,600 s runs hit the OpenCode Go free
tier's HTTP 429 (retry-after 16,492 s) after 8-9 concurrent workers
(wind-v2, eor, lv-cable, foundation-v2b, data-center); raw logs stay in the
workspace under `ple/runs/`.
