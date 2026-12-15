# Official `eval/run.py` Docker dev runs — v2 harness (914d870), budget 3,600 s, iceman

All four runs used `pele-harness` at `914d870` (serve.py `a6e79db6…`), image
`plebench-serve:58f89933269cfcc6`, `--model-base-url http://localhost:4010/v1`
(OpenCode Go `iceman-contributor-free` worker/verifier; `ple-judge` = subq judge),
`--tasks <id> --trials 1 --no-export`, started 2026-12-15 22:08:37 IST.
Logs: `evidence/eval-<short>-v2.log`; runs: `ple/runs/<short>-v2/`.

| Task | Score (official) | Seconds | Tokens in / out / cache | Artifact | Repair role |
|---|---|---|---|---|---|
| roof-deck-design | **0.173810** | 3575 | 4,074,618 / 192,411 / 3,098,112 | `output/submission.zip` 24,095 B | worker 0 files; repair r1 wrote zip; r2 improved; not re-verified |
| cooling-water-flush-plan | **0.163889** | 3575 | 4,458,409 / 197,343 / 3,365,376 | `output/submission.zip` 24,783 B | worker wrote zip; repair r1/r2 improved; not re-verified |
| seismic-diaphragm-shear | **0.164706** | 3575 | 3,086,107 / 194,285 / 2,052,096 | `output/submission.zip` 42,470 B | worker wrote 5 files, no zip; repair r1 zipped; r2 [FIXED] recap without PASS → conservative gap; not re-verified |
| data-hall-mep-routing | 0.000 | 3470 | 3,232,871 / 161,589 / 2,509,312 | `output/solution.py` 50,383 B | worker wrote script; verifier 4 gaps; repair r1; verifier r2 empty; grader ERR_CLASH 348 clashes |

Grader details (corrected by host-grader verification, notes/c11-verify.md): roof
mean_p 0.4345, 6 items, precision 0.907; cooling mean_p 0.410, hard_pass_rate 0,
forfeits R06/R16/R17; seismic mean_p 0.4118, mean_h 0.381 (8/21 hard families
engineered; 12 satisfied-but-unregistered, 1-2 unsatisfied: F7_BASE_ANCHOR in
S02/S03/S05/S08/S09/S10 and F1_DECK_SHEAR in S10), hard_feasible_all False; mep
exec_status=ERR_CLASH, clash_count=348, violation_rate 0.221, gate_2 unserved
rows C/D/E/F. Host re-grades of roof-v2, cooling-v2 and seismic-v2 artifacts
reproduce the Docker rewards (roof/cooling byte-identical; seismic identical on
all score fields, 6 diagnostic why-lists differ).

Artifacts copied into `pele-harness/artifacts/` via `uv run python -m kit artifacts
../pele-harness --from runs/<short>-v2` (4 of 29 dev tasks usable at that point).

## Batch 2 (started 23:11:40 IST; nine v2 runs total after this batch)

| Task | Score (official) | Seconds | Artifact | Notes |
|---|---|---|---|---|
| division-26-specifications | **0.126495** | 3576 | submission.zip | mean_p 0.3235; register forfeit 3/4 sections; 8 verifier gaps at r2; preflight 3 pass |
| mv-conveyance-study | **0.113778** | 3434 | submission.zip | mean_p 0.2949, mean_h 0.431; register forfeit 5/5 circuits; preflight 4 pass |
| data-hall-device-takeoff | 0.000 | 3575 | submission.zip | quantities zero/placeholder; exact-count/cost fail |
| heat-rejection-life-cycle-cost | 0.000 | 3574 | none (empty artifact, export refused, exit 1) | worker 0 files; repair r2 still no zip; ERR_NO_SUBMISSION |
| data-hall-mep-routing-offset | 0.000 | 3576 | solution.py | preflight 10 pass; IFC unit-inconsistent (mixed 1000x placements); ERR_VALIDATE |

Batch 2 artifacts copied: division, takeoff, mv, mep-offset (8 of 29 usable in `pele-harness/artifacts/` after batch 2).
