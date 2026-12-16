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
- `evidence/failures.csv`: 71 triaged rows / 97 incidents (task, model, config,
  category, count, severity, evidence path, note); categories: calculation/method
  24, missing deliverable 20, format/registration 13, misread drawing callout 8,
  stopped early 8, crash/timeout (429/outage) 7, wrong code clause 4, unit 1,
  not run 12.
- `evidence/runs/`: 38 runs wrapped for the figure scripts (17 valid official
  v2/v2c + 4 v1 + 17 host; official runs copied by `record_run.py`);
  `evidence/runs_index.json` holds labels and provenance.
- `evidence/host-runs/` + `evidence/host-grade/`: raw bwrap host runs and
  independent re-grades (`VERIFICATION.md` in each re-grade dir).
- `notes/`: verification records (`c08`...`c13-verify.md`), official run log
  (`official-v2-runs.md`: retries, 429/DNS outage details, world-task attempts),
  host-grader/host-run/host-test notes.
- `evidence/kit-final.log`: `kit validate` ok (`google-cloud/claude-opus-5-5`,
  egress none) and `kit artifacts` rc 0, 13 of 29 usable, 16 missing (12 world
  unmeasured + wind/lv-cable/foundation no deliverable + heat no archive).
- `evidence/kit-check-local-20261216.log`: `kit check --cancel-test` 8/8 stages
  on the local-dev config at 914d870.

Scored claims exclude nothing now: all 17 non-world tasks have a valid 3,600 s
run after retrying the five first attempts that hit HTTP 429 (retry-after up to
16,586 s) or the earlier 08:05 host DNS outage. First attempts are recorded as
`crash_timeout` rows; the retried runs (`*-v2c`, `foundation-v2d`) are the ones
in the mean. World tasks: 12 unmeasured (spillway & les attempted; 9.3 GB
images build with `docker build --network host`, but Harbor's per-trial compose
build fails over the slow container bridge). Raw logs stay in the workspace
under `ple/runs/`; excluded first attempts and failed world attempts are kept
there for audit.
