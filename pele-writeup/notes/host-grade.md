# Host-side grading for `wind-diaphragm-shear` (no Docker)

**Status (2026-12-15 ~20:30 IST):** the host grader is built and validated — empty/invalid
artifacts grade cleanly to `0.0`, a synthetic partial package grades to official
`0.24444444444444446` (grader `0.14938271604938277`), and `bwrap` vs `rewrite` outputs are
byte-identical. The real `wind-diaphragm-shear` dev score is **[NOT MEASURED]**: both
host-run attempts (240 s and 1500 s) ended with **no `submission.zip`** (see §4), so there
was nothing to grade; the command to grade a future zip is in §4. `roof-deck-design` and
`division-26-specifications` smoke-test OK via `--task`; see "Genericity" for the other
verifier families.

Goal: get the task's real 0-1 dev reward without starting a Docker verifier container, by
running the task's own verifier chain on the host:

```
tests/test.sh
  -> tests/delivered_test.sh
  -> tests/harbor_adapter.py --config tests/adapter_config.json
  -> tests/corrino/structural_task5_wind_diaphragm_shear/grading/verification/run_grade.py
  -> tests/paper_score.py score ... ; tests/paper_score.py apply-native ...
```

Everything below was measured in this session; raw outputs are under
[`evidence/host-grade/`](../evidence/host-grade/). The tool is
[`tools/host_grade.py`](../tools/host_grade.py); the convenience wrapper is
[`tools/grade_host_task.sh`](../tools/grade_host_task.sh). No task file was edited and nothing
was committed.

## TL;DR — commands

```bash
cd /home/parshu/projects/kaggle

# grade the newest evidence/host-runs/*/submission.zip (auto-picked by mtime)
tools/grade_host_task.sh

# or explicitly
tools/grade_host_task.sh --submission evidence/host-runs/<run>/submission.zip

# directly, choosing the evidence dir
tools/host_grade.py --task wind-diaphragm-shear \
  --submission evidence/host-runs/<run>/submission.zip \
  --out evidence/host-grade/wind-diaphragm-shear-<label>

# no bubblewrap available / blocked: path-rewriting fallback (same verifier chain in copies)
tools/host_grade.py --task wind-diaphragm-shear --submission <zip> --mode rewrite
```

Exit status of both tools: `0` = pipeline graded cleanly (includes a 0.0 reward, a missing
artifact, and candidate-broke-grader); `1` = pipeline failure (`GRADER_FAILED`, host timeout,
no reward); `2` = usage error. `--allow-missing` on the wrapper runs the no-artifact path when
no host-run zip exists.

Each run writes `<out>/`:

| path | contents |
|---|---|
| `verifier/` | the raw `/logs/verifier` contents: `reward.txt`, `reward.delivered.txt`, `paper_score.json`, `metrics.json`, `client_metrics.json`, `artifacts.json`, `verifier.log`, `paper_score.log`, flags (`GRADER_FAILED.txt`, `CANDIDATE_BROKE_GRADER.txt`, `artifact_refused.txt`) when present |
| `run.meta.json` | task/tests/venv paths, mode, exact command, return code, wall time, peak child RSS, host `MemAvailable` before/after, submission sha256/size |
| `run.stdout.txt`, `run.stderr.txt` | stdout/stderr of the `test.sh` process (grader stdout itself is in `verifier/verifier.log`) |
| `summary.json` | parsed result: classification, rewards, statuses, paper-score record, metrics, register summary, per-scenario failed/unregistered lists, parse errors, flags |
| `artifact/output/submission.zip` | the exact staged copy that was graded |
| `sandbox/` | rewrite mode only: the copied+path-rewritten tests tree (audit trail) |

Default `--out` is `evidence/host-grade/<task>-<timestamp>/` (`wind-diaphragm-shear-YYYYMMDD-HHMMSS`).

## How it works

### Mode `bwrap` (default; `auto` picks it when the probe succeeds)

`bwrap` 0.9.0 is installed and its unprivileged user-namespace probe succeeds on this host
[MEASURED: `bwrap --ro-bind / / --dev /dev --proc /proc true` → rc 0]. The verifier image's
absolute paths are recreated with bind mounts, so the shipped scripts run **unmodified**:

| sandbox path | host source | mode |
|---|---|---|
| `/tests` | `<task>/tests` | ro-bind |
| `/filesystem/final_batch4__structural_task5_wind_diaphragm_shear__blind/output` | `<out>/artifact/output` (holds `submission.zip`) | bind |
| `/logs/verifier` | `<out>/verifier` | bind |
| `/home/parshu/projects/kaggle/.venvs/ple-task` | same path | ro-bind |
| `/usr`, `/etc`, `/opt`, `/usr/local` | same path | ro-bind |
| `/proc`, `/dev`, `/tmp` | proc/dev/tmpfs | — |
| `/bin`, `/sbin`, `/lib`, `/lib64` | symlinks to `usr/*` | — |

`/filesystem/...` parents and the other candidate path are absent, exactly as in the verifier
container. Network is unshared (`--unshare-net`, matching `network_mode = "no-network"`), and
`--die-with-parent` + a new process group let `--timeout` kill the whole sandbox on overrun.
Environment is cleared and rebuilt from the verifier Dockerfile's ENV plus
`PATH=<venv>/bin:/usr/local/bin:/usr/bin:/bin`, `HOME=/tmp`, `TMPDIR=/tmp`,
`LANG=LC_ALL=C.UTF-8`, `MPLCONFIGDIR=/tmp/matplotlib`, `PYTHONNOUSERSITE=1`.

The grader is run by `harbor_adapter.py` as `[sys.executable, "-B", .../run_grade.py, ...]`;
with the venv first on `PATH`, `python`/`python3` are the venv's CPython 3.12.3, so
`sys.executable` is the venv interpreter. `test.sh`'s helper calls are:

* `python3 -I -S -c 'import json, sys; ...'` — stdlib only; `-S` skips `site`; works.
* `python3 -I -B paper_score.py ...` — `-I` ignores `PYTHONPATH`/user site; the venv is still
  found because venv detection uses the executable path + adjacent `pyvenv.cfg`, not
  `PYTHONPATH`. Verified both `python -I -c 'import openpyxl, numpy'` and
  `python -I -S -c 'import json, zipfile'` succeed [MEASURED, `/home/parshu/projects/kaggle/.venvs/ple-task/bin/python`].
* `python -B` for `delivered_test.sh` and the adapter: venv site-packages on the normal path.
* `bash`, `find`, `rm`, `mktemp`, `timeout` from `/usr/bin`; `mktemp`/`timeout` are coreutils.

### Mode `rewrite` (fallback)

Used automatically when the `bwrap` probe fails, or with `--mode rewrite`. The tests tree is
copied to `<out>/sandbox/tests`; the copies of `test.sh`, `delivered_test.sh`,
`harbor_adapter.py` and `adapter_config.json` have `/tests`, `/logs/verifier` and the
`/filesystem/.../submission.zip` candidate path rewritten to the sandbox paths (single-pass
placeholder replacement so inserted paths are never re-replaced). `adapter_config.json` is
rewritten structurally (grader path + `candidate_paths`). The task's original files are never
written. The grader, adapter and paper-score code paths are identical; only path strings
differ. This mode needs a whitespace-free `--out` path and does not unshare the network.
The `test.sh` canary branch, if ever reached, runs against the rewritten config.

### Why the results are trustworthy in `bwrap` mode

* The four verifier scripts and the whole `corrino/` grading package are the task's original
  files, read-only bind-mounted at `/tests`; only the interpreter environment and the three
  data paths differ from the image.
* The grader imports only `numpy`, `scipy.sparse`/`splu`, `openpyxl`, `ezdxf`, `pymupdf`,
  `reportlab` (plus stdlib); grep of `tests/corrino/**/*.py` finds no `subprocess`,
  `os.system`, `shutil.which` or `popen` [MEASURED: `grep -rnE 'subprocess|os\.system|shutil\.which|popen'` → no matches].
  It does not call `jq`, poppler, `zip`/`unzip`, `file` or any apt tool.
* Two independent execution paths (`bwrap` and `rewrite`) produce **byte-identical**
  `reward.txt`, `reward.delivered.txt`, `metrics.json`, `client_metrics.json`,
  `paper_score.json`, `artifacts.json` and `verifier.log` on both the empty zip and the
  synthetic zip [MEASURED: `diff -q`, see validation below].

What is *not* identical to Docker is listed under "Limitations vs Docker verifier".

## Environment

### Task venv

* Path: `/home/parshu/projects/kaggle/.venvs/ple-task` (created by the host-runner agent
  from `environment/requirements.txt`; I only consumed it).
* Size: `664M` [MEASURED: `du -sh .venvs/ple-task`].
* Interpreter: CPython `3.12.3` from `/usr/bin/python3.12`, venv `pyvenv.cfg` has
  `home = /usr/bin`, `include-system-site-packages = false` [MEASURED].
* Install: `uv venv --python 3.12` + `uv pip install -r environment/requirements.txt`,
  `INSTALL_WALL_SEC=56.98`, `EXIT=0` [MEASURED from host-runner's `/tmp/ple-venv-install.log`].
* Packages: `tests/requirements.txt` has **42** pinned lines (the brief said 45; measured 42)
  [MEASURED: `grep -c . tests/requirements.txt`]. `uv pip check` → "Checked 42 packages …
  All installed packages are compatible" [MEASURED].
* Import smoke test (venv python): `openpyxl 3.1.5`, `ezdxf 1.4.4`, `reportlab 5.0.1`,
  `pdfplumber 0.11.10`, `pymupdf 1.28.2`, `python-docx 1.2.0`, `numpy 2.2.6`,
  `scipy 1.15.3`, `shapely 2.1.2`, `ifcopenshell 0.8.5`, `CoolProp 8.0.0`, `trimesh 5.1.0`,
  `lxml 6.1.3`, `matplotlib 3.11.2`, `pillow 12.3.0` — all import [MEASURED].
* I did **not** need to create `.venvs/ple-verifier`.

### Host tools

All apt tools from the image's Dockerfile are already on the host
[MEASURED: `command -v`]: `jq /usr/bin/jq`, `pdftotext /usr/bin/pdftotext`,
`pdfinfo /usr/bin/pdfinfo`, `zip /usr/bin/zip`, `unzip /usr/bin/unzip`,
`file /usr/bin/file`, plus `bwrap /usr/bin/bwrap`, `timeout`, `find`, `mktemp`, `bash`.
Nothing needed installing. For this task's grading path they are not used at all: `test.sh`
needs only `bash`, coreutils (`find`, `rm`, `mktemp`), `timeout`, `python3`/`python`; the
grader parses DXF/PDF/XLSX through Python libraries (`ezdxf`, `pymupdf`, `openpyxl`,
`reportlab`), not CLI tools.

### Host OS / memory

* Ubuntu 24.04.4 LTS, glibc 2.39, kernel 7.0.0-44-generic [MEASURED].
* `MemAvailable` during validation ranged ~0.9–3.1 GB [MEASURED: `free -m`, per-run
  `run.meta.json` `host.mem_available_mb_start/end`], because other agents share the laptop.
  Runs were done **one at a time**. Measured peak child RSS (`RUSAGE_CHILDREN.ru_maxrss`):
  empty zip `59.9MB`, wrong-contents zip `60.1MB`, missing artifact `20.8MB`, synthetic
  partial zip `160.9MB` [MEASURED, `run.meta.json` `run.peak_rss_mb`]. The real submission
  run is in "Validation" below.

## Validation

### 1. Empty / invalid inputs → 0.0 cleanly, not `GRADER_FAILED`

Commands:

```bash
tools/host_grade.py --submission evidence/host-grade/fixtures/empty.zip \
  --out evidence/host-grade/fixtures-run-empty
tools/host_grade.py --submission evidence/host-grade/fixtures/wrong_contents.zip \
  --out evidence/host-grade/fixtures-run-wrong
tools/host_grade.py --submission evidence/host-grade/fixtures/missing.zip \
  --out evidence/host-grade/fixtures-run-missing     # path does not exist: no artifact
```

Results [MEASURED; `summary.json`, `reward.txt`, `reward.delivered.txt`, `metrics.json`,
`client_metrics.json`, `paper_score.json` in each dir]:

| case | zip | classification | exec_status | parse_ok | valid | reward.txt (official) | reward.delivered.txt | GRADER_FAILED | wall |
|---|---|---|---|---|---|---|---|---|---|
| empty zip (22 B, no members) | `fixtures/empty.zip` | `graded_unparseable` | `ok` | `false` | `0.0` | `0` | `0` | no | 0.77 s |
| wrong contents (2 unrelated members) | `fixtures/wrong_contents.zip` | `graded_unparseable` | `ok` | `false` | `0.0` | `0` | `0` | no | 0.92 s |
| artifact absent | nonexistent path | `no_submission` | `ERR_NO_SUBMISSION` | — | `0.0` | `0` | `0` | no | 0.32 s |

* For both zips the grader ran and returned `{"status": "ok", "parse_ok": false,
  "combined_score": 0.0, "parse_errors": ["missing lateral_schedule.xlsx", … five names]}`;
  the adapter turned that into `exec_status: ok, valid: 0.0`, `harbor_reward: 0.0`;
  `paper_score.py` reported `nothing gradable (exec_status=ok, valid=0.0, parse_ok=False)`
  and wrote `0.0`; `apply-native` wrote `paper_score.json` and `reward.delivered.txt=0`,
  `reward.txt=0`. Exit code `0` from both the tool and `test.sh`.
* For the absent artifact the adapter short-circuited with `ERR_NO_SUBMISSION`; `paper_score`
  again reported `nothing gradable` and wrote `0.0`. No `GRADER_FAILED.txt` in any of the
  three runs. Confirms the task's documented contract: an unparseable package is a clean 0,
  not a harness failure.
* Confounds: none relevant; `test.sh` and the grader both exited 0, and the canary branch was
  never entered (no `canary_*` files in the verifier dirs).
* Not measured: a candidate that makes the *grader process* crash or time out (the
  `CANDIDATE_BROKE_GRADER` / canary branch) — not triggered by these fixtures.

### 2. Synthetic partial submission → positive, differentiable partial credit

Fixture: `evidence/host-grade/fixtures/synthetic_partial.zip` (31,116 B, 5 members), generated
by [`evidence/host-grade/synthetic/make_synthetic.py`](../evidence/host-grade/synthetic/make_synthetic.py).
It is a **pipeline-validation fixture, not a solution**: it is assembled from the task's own
frozen truth data (`grading/data/truth.json`: zones, panels, catalogue, mesh levels) plus a valid
4-page letter PDF (reportlab), a valid DXF (ezdxf, all 7 layers, entities on the three content
layers, `TRANSVERSE`/`LONGITUDINAL`/`ASD`), a design-basis markdown table carrying the D2–D8
values, and a 35-row `constraint_register.xlsx` generated from
`grading/data/register_map.json` for 22 model-scope families. Its scenario demand tables
(wall loads, unit shears, chord forces, drift) are **all zeros**, so every agreement check and
the hard scenario families fail and `objective_paid = 0`; the model families it does satisfy
are registered so `p > 0`.

```bash
.venvs/ple-task/bin/python -B evidence/host-grade/synthetic/make_synthetic.py
tools/host_grade.py --submission evidence/host-grade/fixtures/synthetic_partial.zip \
  --out evidence/host-grade/synthetic-run-bwrap
```

Result [MEASURED; `evidence/host-grade/synthetic-run-bwrap/summary.json` and `verifier/`]:

* `reward.txt` (official, paper score) = **`0.24444444444444446`**
* `reward.delivered.txt` (adapter / grader `combined_score`) = **`0.14938271604938277`**
* `exec_status = ok`, `parse_ok = true`, `valid = 1.0`, classification `graded`, exit 0
* `mean_p = 0.611111` (22/36), `hard_rate = 0.0`, `full_compliance_rate = 0.0`,
  `objective_raw = 1.0`, `objective_paid = 0.0`, `feasible_all_scenarios = false`,
  `installed_cost = 171415.15`, `bound = 171415.15`
* register: 35 rows filed, 0 wrong, precision `1.0`, 22 registered families (all 15
  model-scope `G1`–`G15` families + `D2`–`D8`), 0 voided
* heldout scenarios graded: 7 (`W02, W03, W05, W06, W08, W10, W11`), all with `p = 0.611111`
* `paper_score.json`: `reward=0.24444444444444446`, `grader_reward=0.14938271604938277`,
  `grader_rule_rebuilt=0.14938271604938277`, `items=7`,
  `note="O_raw=1.0000 paid=0.0000 feasible_all=False mean_h=0.5000 min_h=0.5000"` — the
  re-score's rebuild matches the adapter's stored reward, which is exactly the consistency
  check `paper_score.py` enforces before `apply-native` overwrites `reward.txt`.
* Per-scenario failure detail (e.g. W02): `p=0.611111`,
  `failed(11)=[F1_DECK_CAPACITY, F4_PIER_BASE, F5_EMBED_CAPACITY, F6_OVERTURNING,
  F7_DIAPH_DRIFT, F9_SHEAR_AGREE, F10_REACT_AGREE, F11_LINELOAD_AGREE, F12_CHORD_AGREE,
  F13_DRIFT_AGREE, D1_GOVERNING]`,
  `unregistered(3)=[F2_CHORD_CAPACITY, F3_COLLECTOR_CAPACITY, F8_PIER_DRIFT]`; the lists
  vary by scenario (e.g. W03 failed 7, unregistered 7).
* wall `6.07 s`, peak RSS `160.9 MB`, `MemAvailable` 1152 MB → 2988 MB during the run.

**Reward mapping check (arithmetic on the measured fields above):**

* Grader's own rule per scenario: `0.40 p² + 0.40 G·O_paid + 0.20 A·O_paid`; here `G = 0`
  (not all HARD families engineered) and `A = 0` (not all 36 engineered). Each of the 7
  heldout scenarios has `p = 22/36 = 0.6111111111111112`, so each contributes
  `0.40 × p² = 0.14938271604938275` [DERIVED]. The grader's loop accumulates those seven
  terms and divides by 7, giving `0.14938271604938277` [MEASURED: an in-process re-run of
  `grading.grade.grade()` printed `combined_score = 0.14938271604938277`], which is exactly
  `metrics.json.combined_score` and `reward.delivered.txt`; the 2-ulp gap from the naive
  `0.40 × 0.611111²` is float summation order, not a score difference.
* Paper's final rule per scenario: `0.4 p + 0.6 [h=1] O'`; `h = (22 − missed_hard)/22 = 11/22`
  = 0.5 (11 model hard families engineered: `G1`–`G11`), so `[h=1] = 0` and
  `0.4 × 22/36 = 0.24444444444444446` [DERIVED; equals `reward.txt` and
  `paper_score.json.reward`]. Note `O' = O_raw = 1.0` here (cost equals the certified bound)
  is **not** paid because the hard gate is closed; `paper_score.json.note` records
  `O_raw=1.0000 paid=0.0000`.
* So the two numbers are expected to differ whenever `h < 1` or `p < 1`: `reward.txt` is the
  official paper score (`0.4 p + 0.6 gate·O'`), `reward.delivered.txt` is the grader's
  `combined_score` (`0.4 p² + 0.4 G O + 0.2 A O`). **Use `reward.txt` as the task reward**;
  `reward.delivered.txt` is kept for comparison with the grader's own score.
* The synthetic's `p = 22/36` is not a realistic candidate score: its register and schedule
  are built from frozen truth data to exercise the positive path. Confound: none for the
  pipeline claim; it does not demonstrate a solver can reach this reward.

### 3. `bwrap` vs `rewrite` cross-check

Same fixtures in both modes [MEASURED: `diff -q`]:

* empty zip: `reward.txt`, `reward.delivered.txt`, `metrics.json`, `client_metrics.json`,
  `paper_score.json` all byte-identical between `fixtures-run-empty` (bwrap) and
  `fixtures-run-empty-rewrite` (rewrite).
* synthetic zip: `reward.txt`, `reward.delivered.txt`, `metrics.json`, `client_metrics.json`,
  `paper_score.json`, `artifacts.json`, `verifier.log` all byte-identical between
  `synthetic-run-bwrap` and `synthetic-run-rewrite`.
* Wall times: synthetic 6.07 s (bwrap) vs 4.58 s (rewrite) [MEASURED; first rewrite run];
  empty 0.77 s vs 0.62 s. No correctness difference.

### 4. Real host-run submission

**Both host-run attempts produced no artifact; grading was not applicable.**

Two host-runner attempts were made on this task [MEASURED from the run dirs]:

| run | out dir | budget | elapsed | runner result | submission.zip |
|---|---|---|---|---|---|
| short | `evidence/host-runs/wind-diaphragm-shear-iceman-budget240-20261215-2001` | 240 s | `task_sec=210.14` | `RUNNER_EXIT=3`, `deliverable_complete=false` | none |
| long | `evidence/host-runs/wind-diaphragm-shear-iceman-budget1500-20261215-200452` | 1500 s | `task_sec=1463.01`, `total_sec=1464.34` | `RUNNER_EXIT=3`, `deliverable_complete=false` | none |

* Short run: `submission-listing.txt` = `(no submission.zip produced)`; `frames.jsonl`
  has 23 `exec` calls (all document reads) and two harness-internal `write_file` calls
  (`/tmp/ple_preflight.py`, `/tmp/ple_manifest.json`); the model never wrote an archive
  even though its final message claimed it had.
* Long run: `submission-listing.txt` = `(no submission.zip produced)`;
  `result.json.submission_zip.exists=false`, `files.filesystem.count=37` (the unchanged
  pre-existing world files), `deliverable_complete=false`. The kept temp root
  `/tmp/pele-real/wind-diaphragm-shear-20261215-200452-a4e1` contains the worker's solver
  scripts under its `tmp/` (`solve.py`, `full_run.py`, `build_a2.py`, `diaph_mt2.py`,
  `state.json`, …) but **zero** files under `filesystem/` newer than the run start; the
  task's `output/` directory still holds only the pre-existing `.keep` (dir mtime 03:15).
  A `find` over the out dir, the temp root and `/tmp` finds no `submission.zip` anywhere.
  `frames.jsonl` has 4 `write_file` frames, all harness-internal (`/tmp/ple_preflight.py`
  ×2, `/tmp/ple_manifest.json` ×2); `summary.md` records `preflight: 0 pass, 4 fail` and the
  repair only ran `mkdir -p output`; the final message again claims the package was
  assembled at the required path.
* Consequence: there is no zip whose dev score could be measured. `host_grade.py` was not
  run against a fabricated artifact; its behaviour on an absent path is the
  `no_submission` case validated in §1 (exit 0, `exec_status=ERR_NO_SUBMISSION`, official
  reward `0.0`).
* Command to grade a real zip later (auto-picks the newest
  `evidence/host-runs/**/submission.zip`):

  ```bash
  cd /home/parshu/projects/kaggle
  tools/grade_host_task.sh
  # or: tools/grade_host_task.sh --submission evidence/host-runs/<run>/submission.zip
  ```
* Cross-check with host-runner's post-mortem (`notes/host-runs.md` §3.3, §4.2, §5.1–5.2,
  message 20:45 IST): worker writes = 0, files under `/filesystem` = 0; the worker spent
  0–937 s reading docs and building a DIAPH-MT solver in `/tmp` (`full_run.py` computes 12
  scenarios and saves `/tmp/state.json`; it has no xlsx/dxf/pdf/md/zip writer); the wrap-up
  call and the repair call were cut at the wrap boundary and both claimed delivery; both
  runs have 0 bytes to grade.
* Not measured: the real dev score for `wind-diaphragm-shear`. A follow-up run with the
  fixed harness is planned by the lead; grade its zip with `tools/grade_host_task.sh`
  (auto-picks the newest `evidence/host-runs/**/submission.zip`) or pass `--submission`.
**First real deliverable (different task, 21:20 IST):** the lead's fixed-harness
`roof-deck-design` run (`evidence/host-runs/roof-deck-design-iceman-budget1800-fixed/`,
25,938 B zip, 4 members, sha256 `68f039c8…`) graded to official **0.192857** / grader
**0.093112** (`mean_p=0.482143`, 6 items, `parse_ok=true`, `valid=1`) and was independently
re-graded by me into
`evidence/host-grade/roof-deck-design-iceman-budget1800-fixed-verify/` with all 8 verifier
files byte-identical and the same artifact sha256. C-07 verified; see
[`notes/c07-verify.md`](c07-verify.md) and the `VERIFICATION.md`/`verification.json` in that
verify dir. This is the first measured real dev reward from host grading.

**Later verification (22:14–22:35 IST):** C-09 verified — the first official Docker dev-run
artifact (`seismic-diaphragm-shear`, 37,565 B, sha `e06470e0…`) re-graded host-side
byte-identically to the Docker verifier on all 8 shared verifier files: `reward.txt`
`0.22857142857142859`, delivered `0.13069698467622343`, paper_score reward
`0.2285714285714286`, 7 items; `results.json` 0.228571 is the 6-dp rounding. Host-vs-Docker
equality for that task is exact. wind/roof-deck are 0.000 with `ERR_NO_SUBMISSION`; mep-routing
0.000 with a 33,021 B `solution.py` rejected by the grader (`ERR_CLASH`, 89 clashes) — the
request's 31,813 B is not reproduced. C-08 (roof-deck ablation ladder) was **not** verified:
A1 0.178571 / A0,A2,A3 no-zip are confirmed, but `result.json` shows A1/A2 ran v2 harness
1809728 while A0/A3 started on 15d7b3d with a mid-run change and A4 ran 29323a5 — the
"all v1 15d7b3d" premise is refuted. See [`notes/c08-verify.md`](c08-verify.md),
[`notes/c09-verify.md`](c09-verify.md).

**C-10 / C-11 (23:23–23:40 IST):** C-10 **verified** — clean 2,400 s ladder on 914d870
(A0–A3 no zip, all five runs started 22:19:50 with serve.py a6e79db6 before=after,
changed=false; A4 re-grade official 0.195238 / delivered 0.095408 / mean_p 0.488095, 6 items,
prec 0.833, all 8 verifier files byte-identical to the lead's A4 run; artifact sha 35470d8c…).
C-11 **verified with corrections** — roof 0.17381, cooling 0.163889, seismic 0.164706,
mep-routing 0.000 all confirmed; roof and cooling host re-grades byte-identical to the Docker
verifier, seismic reward identical with only diagnostic why-list nondeterminism; 4-task
artifact export confirmed. Corrections: mep `solution.py` is **50,383 B** (not 48,820 B);
roof-v2 precision **0.907** (not 0.83); "13/21 hard families failed" = 13/21 not engineered
(1–2 actually unsatisfied). See [`notes/c10-verify.md`](c10-verify.md),
[`notes/c11-verify.md`](c11-verify.md).

### 5. Cross-task smoke tests (same adapter family)

Two other tasks were run through `--task` with the empty zip to check the tool is not
wind-specific [MEASURED; `evidence/host-grade/compat-roof-deck-design-empty/`,
`evidence/host-grade/compat-division-26-empty/`]:

| task | tests layout difference | result |
|---|---|---|
| `roof-deck-design` | same adapter chain; `valid_optional: false`; `NEEDS_SUBMISSION=False` | `graded_unparseable`, exec `ok`, parse_ok false, official `0`, grader `0`, `items=6`, exit 0, 0.62 s |
| `division-26-specifications` | same adapter chain; `NEEDS_SUBMISSION=True` (paper_score's `extract` path runs) | `graded_unparseable`, exec `ok`, parse_ok false, official `0`, grader `0`, `items=4`, exit 0, 0.47 s |

Both runs took the same bwrap path with their own candidate path/grader read from their
`adapter_config.json`; no wind path appears in either run. Details in "Genericity" below.

## Reward / metrics mapping (what to read)

| file in `verifier/` | meaning |
|---|---|
| `reward.txt` | **official task reward (0–1)**: written by `paper_score.py apply-native`; the paper score `0.4 p + 0.6 [h=1] O'`, mean over the 7 heldout scenarios. For a non-gradable/empty package or candidate-broke-grader it is `0.0`; absent means the pipeline failed (`GRADER_FAILED.txt`). |
| `reward.delivered.txt` | the adapter's `harbor_reward` before re-scoring: equals `combined_score` when `exec_status == ok` and `valid > 0`, else `0.0`. The grader's own rule: mean over heldout of `0.40 p² + 0.40 G O_paid + 0.20 A O_paid`. |
| `paper_score.json` | `{scoring, reward, grader_reward, grader_rule_rebuilt, items, note}` from `paper_score.py score`; `reward` equals `reward.txt`; `grader_rule_rebuilt` must match `grader_reward` within `1e-5` or `test.sh` writes `GRADER_FAILED.txt`. |
| `metrics.json` | adapter-normalised grader metrics: `exec_status` (`ok`/`ERR_NO_SUBMISSION`/`ERR_*`), `valid` (1.0 only when `ok` and `parse_ok`), `parse_ok`, `combined_score`, `harbor_reward`, plus the grader's fields (`status`, `scenarios`, `register`, `installed_cost`, …). |
| `client_metrics.json` | raw grader output (before adapter normalization): `status`, `combined_score`, `parse_ok`, `mean_p`, `hard_rate`, `full_compliance_rate`, `objective_raw`, `objective_paid`, `installed_cost`, `bound`, `scenarios` (heldout), `register`, `parse_errors`, and `_detail` only with `--full`. |
| `verifier.log` | grader stdout/stderr (`run_grade.py` writes its short JSON summary there). |
| `paper_score.log` | stderr of `paper_score.py score` / `apply-native`. |
| `GRADER_FAILED.txt` | verifier pipeline failure (grader died/timed out, or paper re-score failed); **no reward** — not the candidate's score. |
| `CANDIDATE_BROKE_GRADER.txt` | grader failed on the candidate, but the canary empty zip graded cleanly: the failure is the candidate's, reward is `0.0` (`reward.txt=0`, no `paper_score.json`). |
| `artifact_refused.txt` | candidate path was a symlink/directory and removed: no submission, `0.0`. |

Key metric fields for this task: `mean_p` (engineered families / 36, mean over heldout),
`hard_rate` (fraction of heldout scenarios with every HARD family engineered — the `G` flag),
`full_compliance_rate` (`A` flag), `objective_raw = bound / installed_cost` (bound
`171415.15`), `objective_paid` (raw objective only when all HARD families are satisfied in
*all* scenarios), `installed_cost`, `feasible_all_scenarios`, `register.precision`
(< 0.6 voids the register → no family registered), and per scenario `p`, `failed`,
`unregistered`. `p` counts a family as engineered only if it is **satisfied and registered**.

## Genericity: can `--task <id>` grade other dev tasks?

`host_grade.py` has no wind-specific logic: task folder, candidate artifact path, grader
path and timeout come from the task's `tests/adapter_config.json`; the bind target is
`dirname(candidate_paths[0])`; the venv is a parameter. The cache holds 29 tasks in four
verifier families [MEASURED: survey of `tests/` + `adapter_config.json` + `test.sh`]:

| family | count | tasks | host_grade by `--task`? |
|---|---|---|---|
| adapter `checks` (`delivered_test.sh` -> `harbor_adapter.py` -> `corrino/.../run_grade.py` -> `paper_score.py` `apply-native`) | 8 | `wind-diaphragm-shear`, `roof-deck-design`, `seismic-diaphragm-shear`, `cooling-water-flush-plan`, `data-hall-device-takeoff`, `division-26-specifications`, `heat-rejection-life-cycle-cost`, `mv-conveyance-study` | **Yes** — same tests layout; `tests/requirements.txt` is byte-identical (same 42 pinned packages, sha256 prefix `00d85d2f8c29`, so `.venvs/ple-task` serves all 8); candidate paths are `/filesystem/<batch>__<task>__blind/output/submission.zip` (+ `/filesystem/filesystem/...` fallback), read from config; `roof-deck-design` and `division-26-specifications` smoke-tested in §5. |
| `checks-judge` (`verify.py` + `grading/` + `paper_score.py` `apply`/`grade.json`, judge relay) | 4 | `eor-review-corrections`, `foundation-strategy`, `frame-extension-method`, `lv-cable-sizing` | **No** — no `adapter_config.json`/`harbor_adapter.py`/`delivered_test.sh`; `test.sh` runs `python3 /tests/verify.py`, then `runuser -u grader -- ... paper_score.py score --grader-dir /grader`, then `apply` on `grade.json`; needs a `grader` user, `/grader`, `/logs/agent` and judge credentials/network. `host_grade.py` exits 2 (`no candidate_paths`); the collector also does not read `grade.json`. |
| evaluator + wheels `checks` (`verifier_image="task"`, `tests/evaluator`, `tests/canary`, `tests/grader_wheels`) | 3 | `data-center-site-model`, `data-hall-mep-routing`, `data-hall-mep-routing-offset` | **No** — no adapter/paper_score; artifacts live under `/app/files/...` (e.g. `.../submission/model.ifc`, not a `submission.zip` under `/filesystem`); `test.sh` runs a bundled evaluator against the `/app/files` world and ships cp311 `grader_wheels` (host venv is CPython 3.12). Fails fast: exit 2 `tests/adapter_config.json has no candidate_paths` [MEASURED for `data-center-site-model`]. |
| `rubric` / world / LLM-judge (`verify.py` + `grader/` + `world.md5`/`task.json`/`verifier_config.json`) | 14 | `fire-test-validation-memo`, `backfeed-energization-reply`, `emergency-spillway-check`, `engineers-estimate-check`, `fill-compaction-acceptance`, `fire-solve-convergence`, `footing-settlement-verification`, `landscape-sheet-revision`, `les-mesh-resolution`, `permission-to-operate-memo`, `pre-application-capacity-response`, `shoring-design-verification`, `solar-supplemental-review`, `solar-witness-test-package` | **No** — no adapter/paper_score; artifacts are `/app/files` (+ `/logs/agent`); `test.sh` copies `output/`, diffs the world against `world.md5`, extracts the agent's final message, then `grader/grade.py` calls an LLM judge via `JUDGE_BASE_URL`/`JUDGE_API_KEY`/`JUDGE_MODEL`. No `/app/files`/`/logs/agent` bind, network is unshared in `bwrap`, no judge credentials. Fails fast: exit 2 `no candidate_paths` [MEASURED for `fire-test-validation-memo`]. |

Direct answers to the three examples:

* `roof-deck-design`: **yes** — `host_grade.py --task roof-deck-design --submission <zip>`
  (smoke-tested with an empty zip; same chain, same 42 packages).
* `data-center-site-model`: **no** — different verifier generation (bundled evaluator +
  cp311 wheels + `/app/files` artifact, no adapter/paper_score); needs a separate runner
  path, not a `--task` change.
* `fire-test-validation-memo`: **no** — rubric/world task whose grader is an LLM judge over
  `/app/files` + `/logs/agent`; it is not a code-grader chain at all.

Per-task assumptions baked into `host_grade.py`:

1. **Discovery:** `~/.cache/plebench/tasks/*/tasks/<task>/tests/` with `test.sh`,
   `adapter_config.json`, `paper_score.py`, `delivered_test.sh`, `harbor_adapter.py`.
   `--task-dir` overrides the lookup. A name not present as a cache task directory exits
   with "task not found".
2. **Candidate path:** `adapter_config.json.candidate_paths[0]`; its parent is bind-mounted
   at the same container path and the input is staged there as `submission.zip`. A task
   whose `test.sh` checks a different literal than `candidate_paths[0]` would not find the
   artifact in `bwrap` mode; `rewrite` mode replaces every candidate literal instead.
3. **Verifier filesystem/network:** only `/tests`, the artifact parent, `/logs/verifier`,
   `/usr`, `/etc`, `/opt`, `/usr/local`, the venv, `/proc`, `/dev`, `/tmp` exist. `/app`,
   `/grader`, `/logs/agent`, other `/filesystem` world paths and network services are
   absent (`--unshare-net`). Verifiers that read other reference/world files or call a
   judge/LLM over HTTP cannot run. `rewrite` mode has host network but patches only the
   four adapter-family files, so it is valid only for the adapter family.
4. **Venv:** default `.venvs/ple-task`; pass `--venv` with another task's requirements if
   its `tests/requirements.txt` differs. All 8 adapter tasks share the same 42 packages;
   other families bring their own runtime (`grader_wheels`, `runuser`, judge).
5. **Reward extraction:** expects `reward.txt` and/or `reward.delivered.txt` /
   `paper_score.json` / `metrics.json` from the adapter `apply-native` chain. `apply`/
   `grade.json`-style tasks and rubric `reward.json` tasks would need a collector extension
   (and they fail earlier on layout/credentials).
6. **World/MCP:** unsupported — no world snapshot mount, no MCP connection, network
   unshared.

## Limitations vs the Docker verifier

* **Python environment.** Docker: `python:3.12-slim` + `pip install --only-binary=:all:` of
  the 42 pinned requirements, `pip check`. Host: CPython 3.12.3 venv on Ubuntu 24.04 with the
  same pinned requirements via `uv` (`uv pip check` clean). Same package versions; different
  base image (Debian slim vs Ubuntu 24.04), glibc 2.39, CPU and kernel. The grading path
  imports only the pinned pure/wheel libraries; no network and no CLI tools. Expected equal
  scores; **not measured against an actual Docker run** (Docker verifier containers cannot
  run on the laptop now) — this is `[NOT MEASURED]`, the equivalence argument is `[DERIVED]`
  from identical code + identical package versions + byte-identical dual-mode outputs.
* **Resource limits.** Docker (`task.toml`): `cpus=4`, `memory_mb=8192`, verifier
  `timeout_sec=4800`. Host `bwrap`: no cgroup CPU/memory cap; only the grader's own
  `RLIMIT_CPU` (`DCWIND_GRADER_CPU_S=1500`, default) and `SIGALRM` wall backstop
  (`DCWIND_GRADER_WALL_S=2700`), plus `host_grade.py --timeout` (default 2400 s) which kills
  the whole process group. A pathological candidate that runs near those limits could be cut
  earlier than the Docker 4800 s verifier timeout; normal runs are seconds (synthetic 6 s,
  real run below). Peak RSS measured 161 MB for the synthetic run; the real run below.
  `MemAvailable` on the host was 0.9–3.1 GB during validation, so hosts runs should stay
  sequential.
* **Sandbox root.** `bwrap` builds an empty root with only `/usr`, `/etc`, `/opt`,
  `/usr/local`, the venv, `/tests`, `/filesystem/<artifact dir>`, `/logs/verifier`, `/proc`,
  `/dev`, `/tmp`. Anything the image has outside those (e.g. `/var`, `/root`, other apt
  files) is absent. This verifier chain needs none of them; proven by the clean runs. `jq`,
  poppler, `zip`, `unzip`, `file` happen to exist on the host but are not bound into the
  sandbox and are not needed.
* **Timeout / canary path.** The `GRADER_FAILED` canary branch (adapter fails → re-run the
  adapter on an empty zip to distinguish a harness failure from a candidate failure) was not
  exercised. In `bwrap` mode it uses `/tmp` (tmpfs) and the same writable `/logs/verifier`;
  in `rewrite` mode the canary path was rewritten with the rest of `test.sh`. Untested —
  `[NOT MEASURED]`.
* **`rewrite` mode caveats.** Copies of scripts with path substitutions, not byte-identical
  originals; whitespace-free `--out` required (the unquoted `ART=` assignment in `test.sh`);
  host network not unshared; one `/tmp/paper_score.XXXXXX` temp file remains per run.
  `bwrap` is preferred and is what `auto` selects here.
* **Host-runner is a different pipeline.** `evidence/host-runs/` is the host-run model
  attempt; grading it here grades the `submission.zip` it produced with the real grader, but
  that zip is not a Docker-run agent artifact. The agent-side `mock_evaluator.py` /
  `real_task_runner.py` scores are not the verifier's score.
* **Not measured:** Docker-vs-host reward on the same zip; canary/`CANDIDATE_BROKE_GRADER`;
  grading a symlink/directory artifact (`artifact_refused`).

## Files / ownership

Created by this task (all uncommitted):

* `tools/host_grade.py`, `tools/grade_host_task.sh`
* `evidence/host-grade/` (fixtures, synthetic generator, per-run evidence dirs:
  `fixtures-run-*`, `synthetic-run-*`, `compat-*`; **no** real-run evidence dir because
  neither host-run produced a `submission.zip`)
* `notes/host-grade.md` (this file)

Not modified: `pele-harness/`, `tools/mock_evaluator.py`, `tools/real_task_runner.py`,
`tools/opencode_proxy.py`, `ple/`, `local.env`, the profile, and every file under the task
folder `/home/parshu/.cache/plebench/tasks/.../wind-diaphragm-shear/` (no `__pycache__` or
`.pyc` written there; all runs use `-B`/`PYTHONDONTWRITEBYTECODE=1`).
