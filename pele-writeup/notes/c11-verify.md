# C-11 verification (official Docker dev runs on 914d870, 3,600 s)

Verifier: `host-grader`. **Verdict: VERIFIED WITH CORRECTIONS** (scores, seconds, harness,
provenance and 4-task artifact capture confirmed; 3 secondary numbers corrected). Record:
[`evidence/host-grade/seismic-v2-artifact-verify/VERIFICATION.md`](../evidence/host-grade/seismic-v2-artifact-verify/VERIFICATION.md)
+ `verification.json`; per-task notes in `roof-v2-artifact-verify/` and `cooling-v2-artifact-verify/`.

Confirmed [MEASURED]:
- `results.json`/harbor: roof **0.17381**/3575 s, cooling **0.163889**/3575 s, seismic
  **0.164706**/3575 s, mep-routing **0.000**/3470 s; all complete/measured/ok.
- Artifacts: roof zip 24,095 B (`a65fa1dd…`), cooling 24,783 B (`2d2e12e7…`), seismic 42,470 B
  (`c818de72…`); hashes identical between `attempt1/.../artifacts/` and exported `artifacts/`.
- Host re-grades: **roof** and **cooling** are **byte-identical to the Docker-captured verifier
  on all 8 shared files** (Docker extra `test-stdout.txt`); **seismic** `reward.txt`
  `0.16470588235294117` both, delivered `0.067820069204152247` both, `paper_score.json`,
  `artifacts.json`, `verifier.log` identical — only 6 diagnostic `why` lists in
  `client_metrics.json`/`metrics.json` differ (truncated `fail[:2]` uplift panels; two host runs
  also differ from each other; grader diagnostic nondeterminism, no score effect).
- Harness: all four v2 manifests commit `914d870…`, dirty=false, serve blob `0f158c42…`
  (sha `a6e79db6…`), image `plebench-serve:58f89933269cfcc6`, runs started 22:08:48–49 IST.
- Provenance (`agent/serve.log`): roof & seismic archives created in **repair round 1**
  (preflight missing zip → verifier r1 missing-deliverable gap → repair r1 → preflight 4/3 pass);
  cooling zip written by **worker** (preflight 4 pass at plan), repairs improved it; mep worker
  wrote `solution.py`, repair r1, r2 empty → `ERR_CLASH` 348 clashes → 0.0.
- Export: `pele-harness/artifacts/manifest.json` has exactly **4** tasks (roof, cooling, seismic,
  mep-routing; 4 of 29), all files present, git blob hashes match manifest, `deleted=[]`,
  `skipped=[]`, no refusal marker.
- Metrics: roof `mean_p=0.4345238` (0.4345), 6 items; cooling `mean_p=0.4097222` (0.410 by
  recomputation; forfeits R06/R16/R17 → H05/H09/H10 not counted, matches `missing_hard_binding`);
  seismic `mean_p=0.4117647` (0.4118), `mean_h=0.38095` (0.381); mep `ERR_CLASH`, 348 clashes,
  `violation_rate=0.2213`, unserved rows C/D/E/F, `reward.json=0.0`.

Corrections reported to lead:
1. **mep-routing `solution.py` = 50,383 B (sha `a9e42ea5…`), not 48,820 B** — all copies are
   50,383 B; no 48,820 B file under `ple/runs`; 48,820 B is likely the pre-repair size.
2. **roof-v2 precision = 0.907** (`register_precision=0.9074074`, 54 filed / 5 wrong; paper note
   `prec=0.907`), not 0.83 (0.83 is C-10 A4's 0.833).
3. **"13/21 hard families failed" → 13/21 hard families not engineered** (mean_h = 8/21 = 0.381);
   only 1–2 hard families are actually unsatisfied per scenario (`F7_BASE_ANCHOR`, plus
   `F1_DECK_SHEAR` in S10; none in S12); the other 12 are satisfied-but-unregistered.
4. "roof 0.173810" = `results.json` 0.17381 (display only).

Host_grade cosmetic note: cooling summary classification is `graded_unparseable` because that
grader omits `parse_ok`; `clean_pipeline=true`, exit 0, reward/paper_score identical to Docker.
