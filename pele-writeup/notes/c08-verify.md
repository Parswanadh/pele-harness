# C-08 verification (`roof-deck-design` ablation ladder)

Verifier: `host-grader`. **Verdict: NOT VERIFIED AS STATED** — A1 reward and A0/A2/A3
absence are confirmed; the "all v1 harness 15d7b3d" premise is refuted by the runs' own
`result.json`. Record:
[`evidence/host-grade/roof-deck-design-iceman-budget1800-A1-verify/VERIFICATION.md`](../evidence/host-grade/roof-deck-design-iceman-budget1800-A1-verify/VERIFICATION.md)
+ `verification.json`.

Confirmed [MEASURED]: A1 re-grade (`tools/grade_host_task.sh ... --out
evidence/host-grade/roof-deck-design-iceman-budget1800-A1-verify`, bwrap, 1.12 s, 55.2 MB) →
`reward.txt` 0.178571 (`0.17857100000000001`), `reward.delivered.txt` 0.079847, `mean_p`
0.4464285714285714 (0.446429), 6 items, `parse_ok=true`, `valid=1`; all 8 `verifier/` files
byte-identical to the lead's A1 run; artifact sha `52817c8f…` (30,221 B, 4 members) equal
across host-run zip, lead staged, my staged, `result.json`. A0/A2/A3: no zip anywhere,
`deliverable_complete=false`, listing `(no submission.zip produced)`; 0.0 follows from the
validated no-submission path. A1 worker wrote the zip itself (preflight/verify/repair
disabled; 40 exec, 0 write_file; zip mtime 22:10); A4 = `...-fixed` (C-07), repair round 1.

Blocker: the ladder is not on a frozen v1 harness. `serve.py` sha by commit:
`29323a5`=9cb6a1a9, `15d7b3d`=94a63944, `1809728`=ae78dd89, `914d870`=a6e79db. result.json:
- A0, A3: started 21:29:56 at git head **15d7b3d** (94a63944) but `serve.py` changed mid-run
  to 1809728 (ae78dd89), `changed=true`.
- A1, A2: started 21:54:10 at git head **1809728 (v2)** (ae78dd89), changed mid-run at 22:04
  to 914d870 (a6e79db), `changed=true`.
- A4: ran 20:50:34 at **29323a5** (9cb6a1a9, pre-15d7b3d), unchanged.

So A1/A2 ran v2 1809728, not v1 15d7b3d; A0/A3 started on 15d7b3d with a mid-run change;
A4 ran pre-15d7b3d. Across-ladder differences are confounded with harness version.
Recommend the lead amend/readd C-08 with these heads (or rerun on a frozen harness); I did
not verify C-08 in warroom.
