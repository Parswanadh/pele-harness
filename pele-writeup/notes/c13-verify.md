# C-13 independent verification — final PELE Stage 1 state (17/17 non-world, 13/29 artifacts, repo @ e179c9b)

Verifier: `host-grader`, 2026-12-16 23:48–2026-12-17 00:05 IST. Evidence: `notes/official-v2-runs.md`,
`ple/runs/*`, `pele-harness` @ `e179c9b`, `pele-writeup/`, `/tmp/opencode_proxy.log`, docker state,
`evidence/host-grade/c13-verify/{checks.json,kit-validate.out,kit-artifacts.out}`.
C-12 was held at `claim.added` and is **rejected as superseded** by C-13.

## Verdict: **VERIFIED WITH CORRECTIONS**. The C-13 claim is confirmed on every numeric item it
asserts; the notes/README/world narrative has stale or unreproducible supporting details listed below.

## Confirmed [MEASURED]

1. **17 selected runs (all 17 non-world tasks):** roof 0.17381/3575 s, cooling 0.163889/3575 s,
   seismic 0.164706/3575 s, division 0.126495/3576 s, mv 0.113778/3434 s, landscape 0.428571/1569 s,
   fire-test 0.413462/1772 s, frame-ext 0.3518/2301 s, **eor-v2c 0.122353/3575 s**; zeros:
   mep-routing 0/3470 s, takeoff 0/3575 s, heat 0/3574 s, mep-offset 0/3576 s,
   **wind-v2c 0/3574 s, lv-cable-v2c 0/3574 s, foundation-v2d 0/3574 s, data-center-v2c 0/3576 s**.
   Sum 2.058864; mean /17 = 0.12110965 → **0.121110** ✓; 9 scored, 8 zero ✓.
2. **eor-v2c** (`verifier/grade.json`): reward 0.12235294117647062 = 0.4×mean_p; **34 items**;
   mean_p 0.3058823529411765 (**0.30588**); mean_p_squared 0.1035294117647059; combined
   0.04141176470588236 (**0.04141**); register_recall_hard 0.6470588235294118 (**0.64706**);
   precision 1.0 (22 rows, 0 wrong); plan_cost 167,393.73; 8 bundles; 11 days; judge `ple-judge`
   (openai, ok, 1 call/100.6 s); exec ok, valid 1.0. Zip **20,352 B**, sha256
   `f8dbef0a3accebbeee89f43e2697a0c39524c50aa0713badfc0efda217418d39`, 7 members
   (disposition_register.csv, sheet_index.csv, revision_log.csv, issue_plan.csv,
   continuation_sheet.md, constraint_register.xlsx, design_basis.md). `serve.log`: preflight 4/0;
   verifier r1 3 gaps → repair r1 → r2 8 gaps → repair r2 → preflight 4/0; worker + repair r2.
3. **data-center-v2c:** model.ifc **12,861 B**, sha256 `2875b102b99c5891…`; preflight 4 pass/0 fail;
   grader `EXTRACTION_FAILED`, 7/7 items `no_body` (DH_P1, DH_P2, SUB, GEN, CTP, BRM, RET);
   combined 0.0, valid 0.0, reward 0.0. ✓
4. **wind-v2c / lv-cable-v2c / foundation-v2d:** 0.000 at 3574 s; preflight `0 pass / 1 fail`, no
   deliverable, no artifact; summaries claim "Delivered (best-effort, partial/approximate)" /
   "Delivered (final)" / "Delivered (verified)" while their bodies concede not created / not
   delivered (foundation even claims "created and verified") — matches the claim. ✓
5. **Artifacts = 13 of 29** (`pele-harness/artifacts/`): 13 dirs; `manifest.json` 13 tasks
   (`harness commit 914d8702504a…`, tree `d8c3df8af44a82df…`, dirty=false, created
   2026-12-16T18:04:23Z); **42 tracked files**; all 13 artifact files sha256-equal across repo /
   run export / trial artifacts, git blobs match manifest, `deleted=[]`, `skipped=[]`. New:
   `eor-review-corrections/.../submission.zip` 20,352 B sha `f8dbef0a…`;
   `data-center-site-model/files/app/files/frontier__DCBim__p6_002/submission/model.ifc` 12,861 B
   sha `2875b102…`. Missing 16 = 12 world + wind/lv-cable/foundation + heat. ✓
6. **Repo:** HEAD = remote `master` = `e179c9bd31647bb29e5bdb150ca33c7200dcea76`; `git status` clean
   before/after kit; commits `a50f74f` (D, 17/17 + 13 artifacts + failures + world README) and
   `e179c9b` (E, kit log); writeup header SHA `e179c9b` ✓.
7. **Writeup:** 1,966 conservative words / 2,103 raw `wc -w` (limit 2000/target 1850/buffer 34);
   no TODO/placeholder; headline/§5/§7 numbers match measured: 17 valid, 9 scored, 8 zero,
   mean 0.121, eor 0.122, 13 of 29, failure counts 24/20/13/8/8/7/4/1 + 12 not run = 97 ✓.
   §7 fix A confirmed ("13 of 29 task folders (12 world unmeasured; wind/lv-cable/foundation no
   deliverable; heat no archive)"); B fixed (KAGGLE-SUBMISSION rewritten: writeup is workspace-only,
   not in repo; repo = evidence pack/figures); `git cat-file -e HEAD:pele-writeup/writeup.md` fails
   by design (README explains), root/repo `pele-writeup/` otherwise match.
8. **failures.csv / Figure 3:** 71 rows, sum 97; categories 24 calc, 20 missing (19 iceman + 1
   subq), 13 format, 8 misread, 8 stopped (7+1), 7 crash, 4 wrong, 1 unit, 12 unmeasured ✓;
   **59/59 evidence path tokens resolve** (fix C; previously 9 broken); new rows: eor crash 1 +
   wrong_code 2 + calc 2; data-center crash 1 + format 1; wind/lv-cable/foundation stopped+missing
   each; figures/counts/summary regenerated 23:44–45 IST.
9. **Kit:** `kit validate` rc 0 `ok: pele-harness, google-cloud/claude-opus-5-5 (Claude Opus 5.5);
   egress none`; `kit artifacts` rc 0, **13 of 29 usable, 16 missing**, only warnings = missing
   folders + harness-changed ("50 more"); manifest SHA unchanged; worktree clean. Committed
   `kit-final.log` (summary: 13/29, 16 missing, 50 more, header `@a50f74f`) matches current output
   on those lines. D fixed: notes/README/writeup say "up to 16,586 s (16,492–16,586)". F: Table 1
   "17 host + 21 official" = 17 host + 21 valid official runs (17 v2/v2c + 4 v1), consistent with
   the Coverage line.
10. **World attempts (5 dirs):** spillway-v2, spillway-v2b, spillway-v2c, les-v2, les-v2b all
   0.0 / `complete=false` / unmeasured / nothing exported. spillway-v2c attempt1 23:27:13–23:38:50
   `RuntimeError: Docker compose command failed` (job.log: pip `meson==1.2.1` not found → pandas
   build failed); attempt2 23:39:01–~23:44 `RuntimeError: Docker compose command failed` (compose
   `cp main:…`, "no container found for service main"; result CancelledError). spillway-v2 and
   les-v2/les-v2b `image did not build: … exit code 1`; spillway-v2b `Canceled: context canceled`.
   Spillway image exists: `plebench-task-emergency-spillway-check:b320148b11f48aa199e8` 9.27 GB
   (`docker images`; inspect `.Size` 2.38 GB); no LES image present. ✓ as "0.0/not-built/not-exported".

## Corrections (C-13 claim is right; supporting docs/notes need fixes)

**A. `notes/official-v2-runs.md` (C-13 evidence) closing says "artifacts 12 of 29" (line 95).**
Actual and copied = **13 of 29** (42 tracked artifact files; claim says 13 ✓). Also the notes have
**no world-task section** (only "non-world"/"world pending"); README's "Scripts/notes:
notes/official-v2-runs.md" points here for world and finds none.

**B. Retry-window claims in notes are wrong.** "proxy 200s throughout; no 429s" → measured **6
429s** (19:42:26 ra=11, 19:45:06 ra=7, 19:47:04 ra=9, 20:06:36 ra=11, 20:20:37 ra=8, 20:21:03 ra=9)
+ **1 502** (19:44:41); harness logs show 7 failed calls recovered by backoff (lv-cable 3 incl.
Bad Gateway, foundation 2, eor 1, data-center 1, wind 0); all 5 runs still valid. Root README
repeats "with no 429s". DNS batch: "08:05–08:45" is actually 08:05:57–09:00:12 IST (502s
08:42:18–08:59:35); "25 failed calls per run" is 25 for wind/eor/lv-cable/foundation but **15**
for data-center-v2b; "137 502s through 08:59" is **133** `-> 502` 08:42:18–08:59:35 (+1 at
19:44:41 = 134 total).

**C. `pele-writeup/README.md` (tracked, untouched since 67809d2) is stale:** still says
"Excluded from scored claims: 5 official 3,600 s runs hit 429 (retry-after 16,492 s) … (wind-v2,
eor, lv-cable, foundation-v2b, data-center)"; those 5 now have valid retry runs; no 13/29, eor,
retry or world mention. Root `pele-harness/README.md` *was* updated (evidence section).

**D. `pele-writeup/evidence/kit-final-artifacts.log` (tracked; root copy too) is stale full output:**
says 11/29, 18 missing, "48 more", old ok/missing list; recaptured `kit-final.log` is only a
summary (13/29, 16 missing, 50 more; header `@a50f74f`, while HEAD is `e179c9b` after E added the
log). Update/delete the stale full log or note it is superseded.

**E. World narrative specifics not reproducible from stored logs.** "9.3 GB images build (~40 min)
with `docker build --network host` … default container bridge measured **38 KB/s vs 3 MB/s**":
`38 KB/s` occurs in no log/note; build logs show 1.1–3.0 MB/s apt downloads; `--network host` is not
logged; spillway build log birth 20:10:02 → image 20:58:19 / mtime 21:06:37 (~48–56 min), LES log
birth 20:03:00 → mtime 23:43:53 canceled (`BUILD_EXIT=130`, no image). 9.27 GB spillway image and
compose RuntimeError are evidenced; the 38 KB/s comparison and "both ~40 min" are not.

**F. Writeup §5** "Five first attempts hit HTTP 429 … or a host DNS outage; retries after reset
gave …": all five first attempts hit 429; the DNS outage hit the separate 08:05 `*-v2b` retry batch
(discarded); then `*-v2c`/`foundation-v2d` succeeded. Minor wording; the rest of §5/§7 is right.

Evidenced record: `checks.json`; kit outputs in this dir; [`notes/c13-verify.md`](../../../notes/c13-verify.md).
