# C-10 verification (clean 2,400 s ablation ladder, harness 914d870)

Verifier: `host-grader`. **Verdict: VERIFIED.** Records:
[`evidence/host-grade/roof-deck-design-iceman-budget2400-v2-A4-verify/VERIFICATION.md`](../evidence/host-grade/roof-deck-design-iceman-budget2400-v2-A4-verify/VERIFICATION.md)
+ `verification.json`.

- A4 re-grade (`tools/grade_host_task.sh --task roof-deck-design --submission
  evidence/host-runs/roof-deck-design-iceman-budget2400-v2-A4/submission.zip --out
  evidence/host-grade/roof-deck-design-iceman-budget2400-v2-A4-verify`, bwrap, rc 0, 0.97 s,
  57.1 MB): official **0.195238** (`reward.txt` text `0.19523799999999999`), grader
  **0.095408**, `mean_p=0.48809523809523814` (0.488), 6 items, precision 0.833,
  `exec_status=ok`, `parse_ok=true`, `valid=1`; all 8 `verifier/` files byte-identical to the
  lead's A4 run; artifact sha `35470d8c…` (23,020 B, 4 members) identical host-run /
  lead-staged / verify-staged / `result.json`.
- A0–A3: no `*.zip` anywhere, `deliverable_complete=false`, listing `(no submission.zip
  produced)`; 0.000 via the validated `ERR_NO_SUBMISSION` path. All five started
  `22:19:50 IST` with git head `914d870`, dirty=false, serve.py `a6e79db6…` before=after,
  changed=false — clean harness, no mid-run change. Elapsed/tokens match: A0 1484.34 s/1.86M,
  A1 1464.85 s/1.96M, A2 1494.82 s/2.44M, A3 1553.75 s/1.76M, A4 2336.54 s/2.44M.
- A4 provenance: worker wrote the zip (build scripts at t=1190.8/1425.1, zip mtime 22:43;
  read-only unzip afterward); repair round 1 did not rewrite it. `harness.log`: preflight
  missing → plan → verifier r1 6 gaps → repair r1 → verifier r2 7 gaps → r2 skipped (left=63 s).
  "worker wrote it" confirmed.
