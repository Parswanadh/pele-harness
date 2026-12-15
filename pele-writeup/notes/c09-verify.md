# C-09 verification (first official Docker dev runs)

Verifier: `host-grader`. **Verdict: VERIFIED.** Record:
[`evidence/host-grade/seismic-a4-2400-artifact-verify/VERIFICATION.md`](../evidence/host-grade/seismic-a4-2400-artifact-verify/VERIFICATION.md)
+ `verification.json`.

What ran: `tools/grade_host_task.sh --task seismic-diaphragm-shear --submission
ple/runs/seismic-a4-2400/attempt1/jobs/dev/seismic-diaphragm-shear__6yr7Asy/artifacts/filesystem/final_batch4__structural_task6_seismic_diaphragm_shear__blind/output/submission.zip
--out evidence/host-grade/seismic-a4-2400-artifact-verify` (bwrap, rc 0, 5.28 s, peak
115.8 MB).

Result [MEASURED]:
- Host re-grade reproduces the Docker-captured verifier **byte-for-byte** on all 8 shared
  files (`reward.txt`, `reward.delivered.txt`, `paper_score.json`, `paper_score.log`,
  `metrics.json`, `client_metrics.json`, `artifacts.json`, `verifier.log`): `reward.txt`
  `0.22857142857142859`, delivered `0.13069698467622343`, paper_score reward
  `0.2285714285714286` / grader `0.13069698467622343` / items 7, `mean_p=0.5714`,
  `mean_h=0.6871`, `O'=0.6739`. Docker has an extra `test-stdout.txt`; host_grade does not
  create it. `results.json` `0.228571` is the 6-dp rounding. Host-vs-Docker equality for
  this task is exact.
- Artifact: 37,565 B, sha `e06470e0745f70e10a9bcfc892736fe8fae971795a6bbf3b93368fb052f6e5be`,
  5 root members; identical across `attempt1/.../artifacts/`, `deliverables/`, and exported
  `artifacts/seismic-diaphragm-shear/files/`.
- Harness: `export.json` + `artifacts/manifest.json` record commit `15d7b3d…`, clean, image
  `plebench-serve:a491b4aba360ad5e`, `serve.py` blob = 15d7b3d (sha 94a63944); 15d7b3d
  committed 21:26:07, env setup 21:27:30, next commit 1809728 at 21:49:13. (Image not on host
  now; identity from export/manifest + timing.)
- Seismic deliverable came from repair round 1: `agent/serve.log` shows missing zip at plan →
  preflight fail → verifier round 1 gap → round 1 repair start/done → preflight 3 pass →
  round 2 (3 open gaps; logged raw excerpt starts with a `[FIXED]` recap item, filtered by
  15d7b3d; tested) → round 2 repair skipped (32 s left). Zip member mtimes 21:59–22:04.
- wind / roof-deck: no deliverable tree captured; verifier `ERR_NO_SUBMISSION`, reward 0.0;
  `results.json` 0.0. mep-routing: `output/solution.py` captured at **33,021 B** (not
  31,813 B as in the request; all copies 33,021 B, no 31,813 B file under `ple/runs`);
  grader ran it → `valid=1.0`, `exec_status=ERR_CLASH`, `clash_count=89`,
  `gate_1_no_hard_clash=false`, `combined_score=0.0`; `results.json` 0.0.

Warroom: `verify_claim id=C-09 verified_by=host-grader evidence=ple/runs/seismic-a4-2400/results.json`.
