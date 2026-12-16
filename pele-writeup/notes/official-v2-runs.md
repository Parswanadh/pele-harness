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

## Batch 3 / 4 (started 00:13:30 and 00:20:00 IST) and the rate-limit wave

| Task | Score (official) | Seconds | Artifact | Notes |
|---|---|---|---|---|
| landscape-sheet-revision | **0.428571** | 1569 | .docx memo | worker finished at 580 s (wrote archive), preflight 4 pass; verifier r1 3 gaps -> repair r1 -> verifier r2 1 gap -> repair r2; judged by `ple-judge` (subq) -> passed_score 0.4286, combined 0.5844 |
| fire-test-validation-memo | **0.413462** | 1772 | .docx memo | worker wrote memo; verifier r1 5 gaps; repair r1; preflight 4 pass; verifier r2 empty (2 calls failed, 429); combined 0.5096 |
| frame-extension-method | **0.351800** | 2301 | submission.zip | worker wrote zip (preflight 3 pass); verifier r1 empty (2 calls failed, 429); no repair; score from archive |
| data-hall-device-takeoff | 0.000 | 3575 | submission.zip | zero/placeholder quantities |
| data-center-site-model | 0.000 (EXCLUDED) | 2704 | none (export refused) | 4 failed calls (429) in verifier/repair; worker wrote only design.py |
| eor-review-corrections | 0.000 (EXCLUDED) | 2316 | none | 8 failed calls (429) |
| lv-cable-sizing | 0.000 (EXCLUDED) | 2310 | none | 8 failed calls (429) |
| foundation-strategy | 0.000 (EXCLUDED) | 2059 | none | first attempt `foundation-v2` died on Docker InfraError ("all predefined address pools have been fully subnetted"); retry `foundation-v2b` hit 12 failed calls (429) |
| wind-diaphragm-shear | 0.000 (EXCLUDED) | 1987 | none | 12 failed calls (429) |

Rate limit: OpenCode Go free tier returned HTTP 429 with `retry_after` up to 16,586 s (16,492–16,586)
(quota reset ~05:30 IST = 00:00 UTC) once 8-9 concurrent iceman workers were
running (batch 3/4 + 2 subq runs). The 3-5 worker waves before that ran for
hours without a 429. Excluded runs stay in `ple/runs/`; their 0.0 is not a
harness verdict.

## Cross-model: subq-savant-1.4-free worker (MIRROR_TOOL_RESULTS=auto, iceman verifier)

| Task | Budget | iceman | subq | Notes |
|---|---|---|---|---|
| roof-deck-design | 2400 s | 0.195 (2.44 M tokens, 67 calls, zip 23,020 B) | **0.100** (1.30 M tokens, 27 calls, zip 20,265 B) | subq wrote a complete 4-member archive; mean_p 0.25, precision 0.968 |
| wind-diaphragm-shear | 2400 s | 0.000 (v1 2,400 s official; repair failed) | 0.000 (2.05 M tokens, 44 calls, no archive) | subq verifier round was iceman -> 429; repair used subq |
| wind-diaphragm-shear | 900 s | 0.000 (host 1,500 s) | 0.000 (574 k tokens, 17 calls, 0 files) | pre-mirror baseline |

## Final state (2026-12-16 23:55 IST)

Superseded the 01:35 snapshot below: after the retry batch all 17 non-world tasks
have a valid run — 17 valid, 9 scored (sum 2.058864, mean 0.121110), 8 zero;
13 artifacts of 29 (12 world unmeasured; wind/lv-cable/foundation no deliverable;
heat no archive); 4 v1 runs at 2,400 s (seismic 0.229, others 0.000); host clean
2,400 s ladder A0-A4 = 0/0/0/0/0.195; subq roof 2,400 s 0.100, wind 0.000.

## Retry of the 5 rate-limited tasks (2026-12-16 19:42–20:43 IST, same harness tree 914d870, 3,600 s)

Two retry attempts: an earlier 08:05:57–09:00:12 IST batch (`*-v2b`, plus
`spillway-v2b`/`les-v2b`) hit a host DNS outage (`502 could not reach OpenCode
Go: gaierror`; data-center-v2b 15 failed calls, others 25; proxy log 133
`-> 502` lines 08:42:18–08:59:35; host DNS recovered by 19:41) and is
discarded. The 19:42–20:43 batch (`*-v2c`, `foundation-v2d`) started after
recovery; proxy log shows six transient 429s (19:42:26, 19:45:06, 19:47:04,
20:06:36, 20:20:37, 20:21:03; retry_after 7–11 s) and one 502 (19:44:41), all
absorbed by backoff: 7 failed calls across lv-cable (3), foundation (2), eor
(1), data-center (1), wind (0); every run still finished valid (quota had
reset at 05:30 IST).

| Task | Run | Result | Seconds | Deliverable / note |
|---|---|---|---|---|
| eor-review-corrections | eor-v2c | **0.122353** | 3575 | submission.zip (20 KB, 7 files); worker+repair r2 (preflight 4/0); judge ple-judge ok; 34 items mean_p 0.306, combined 0.0414; register_recall_hard 0.647, precision 1.0 (22 rows, 0 wrong); plan_cost 167,393.73, 8 bundles, 11 days |
| wind-diaphragm-shear | wind-v2c | 0.000 | 3574 | no deliverable: preflight 0 pass/1 fail (submission.zip absent); worker + repair r2 built under /tmp only; summary claimed "Delivered (best-effort, partial/approximate)" |
| lv-cable-sizing | lv-cable-v2c | 0.000 | 3574 | no deliverable: preflight 0 pass/1 fail; repair r2 wrote /tmp only; summary claimed "Delivered (final)" |
| foundation-strategy | foundation-v2d | 0.000 | 3574 | no deliverable: preflight 0 pass/1 fail; repair r2 wrote /tmp only; summary claimed "Delivered (verified)" |
| data-center-site-model | data-center-v2c | 0.000 | 3576 | model.ifc written (preflight 4 pass/0 fail) but grader EXTRACTION_FAILED: 7/7 items no_body (DH_P1, DH_P2, SUB, GEN, CTP, BRM, RET) |

After retries the 17 non-world tasks are all attempted with a valid run:
17 valid, 9 scored (sum 2.058864, mean 0.121110), 8 zero; artifacts 13 of 29
(eor and data-center added; heat no archive; 12 world unmeasured). The retries did not change the
four zero tasks' outcome; the worker/report failure mode reproduced exactly
(missing archive + delivery claim; data-center IFC without bodies).

## World tasks (12): unmeasured; spillway and les attempted

`emergency-spillway-check` and `les-mesh-resolution` were attempted twice each
(`spillway-v2`, `spillway-v2b`, `spillway-v2c`, `les-v2`, `les-v2b`; all 0.0 /
not built / not exported). Their environment images (~9.3 GB as reported by
`docker images`; `inspect.Size` 2.38 GB compressed) are built from
`environment/Dockerfile` + ~40-100 MB context with libreoffice, tesseract,
uv-managed MCP servers and a Python/runtime venv.

- `docker build --network host` works: spillway image built 20:10:02–21:06
  (~56 min; layers cached after that); the les host build (`--network host`,
  builder-stage ENV only) was still at `builder 24/27` at 23:43 and was
  cancelled (`BUILD_EXIT=130`; no les image).
- Harbor's per-trial `docker compose build` (KitDockerEnvironment, buildx
  bake over the default container bridge) is the blocker: container bridge
  internet downloads measured ~26–38 KB/s vs ~3 MB/s host (`docker run`
  speedtests, 20:07 and 23:41), so `uv`/pip stages fail or time out.
  - `spillway-v2c` attempt1 (23:27:13–23:38:50): `RuntimeError: Docker compose
    command failed`; build failed at `meson==1.2.1` → pandas build in the
    UV_GITHUB_TOKEN builder stage.
  - attempt2 (23:39:01–~23:44): compose `cp main:...` "no container found for
    service main" / result `CancelledError`; process was killed during the
    still-running bake (prefix `phy`? see `attempt2/harbor.log`).
- `spillway-v2c`/`les-v2b` also had `_built` verifier-image builds fail
  before the host-network workaround (`echo "unknown profile: $PROFILE_FILE"`
  was the truncated failing RUN command; the real failures were pip/uv read
  timeouts during the 08:29–08:59 DNS outage).
- No world trial produced a score or artifact. Fix path: pre-populate the
  BuildKit cache with a host-network build of the unmodified context, or fix
  container-bridge throughput / run compose build with host networking, then
  rerun `eval/run.py`; the host-network spillway image tag is
  `plebench-task-emergency-spillway-check:b320148b11f48aa199e8`.
