#!/usr/bin/env python3
"""make_figures.py — PELE Stage-1 writeup figures from real run evidence.

Produces (into --out-dir, default ./figures/):
  figure1_architecture.png / .svg  — harness architecture diagram (from a small spec)
  figure2_score_vs_cost.png / .svg — dev mean score vs compute cost (tokens + wall time)
  figure3_failure_breakdown.png / .svg — failure taxonomy per task x model
  cover.png                        — only with --cover (1200x630 Kaggle cover image)
  runs_summary.csv                 — one row per discovered results.json run
  failures_summary.csv             — category x model totals (from failures.csv)
  figure3_counts.csv               — full model x task x category count matrix

Inputs (all optional; missing data yields clearly-labelled placeholder figures, never a crash):
  --runs-dir DIR_OR_FILE   PLE run directories, each containing results.json.
                           Default: /home/parshu/projects/kaggle/ple/runs plus
                           <script_dir>/evidence/runs (evidence copies win on duplicate run id).
  --evidence-dir DIR       Extra run root (e.g. pele-writeup/evidence/runs).
  --failures FILE          Failure labels CSV (or JSON). Default search order:
                           <script_dir>/evidence/failures.csv, <script_dir>/failures.csv,
                           <script_dir>/evidence/failures.json, <script_dir>/failures.template.csv.
                           Schema: see evidence-schema.md; template: failures.template.csv.
  --runs-index FILE        Optional runs_index.json (model alias map, per-run labels/configs,
                           pricing). Default: auto-detected next to the run roots.
  --arch-spec FILE         Optional JSON architecture spec (default: built-in ARCH_SPEC).
  --target-model STR       Target model label drawn in Figure 1 (default: google-cloud/<id>).
  --x-axis {both,tokens,wall,cost}
  --config STR             Only use failures rows whose config is blank or equals STR.
  --out-dir DIR            Output directory (default: <script_dir>/figures).
  --dpi INT                PNG dots per inch (default 200).
  --no-svg                 Skip SVG output.
  --write-template         Write failures.template.csv (to --template-path) and exit.
  --cover                  Also render cover.png (1200x630). Use --headline and --repo-sha to
                           put the final headline / 40-char SHA on it; never invented numbers.
  --quiet                  Less stdout.

Run:
  python3 make_figures.py --runs-dir /home/parshu/projects/kaggle/ple/runs --out-dir figures

NOTE on the interpreter: this machine's default `python3` (Homebrew 3.14) has no matplotlib;
`/usr/bin/python3` (3.12, mpl 3.10.9) and `/home/parshu/miniconda3/bin/python3` (3.13,
mpl 3.11.0) do. If matplotlib is missing the script prints install instructions, runs the
pure-stdlib evidence self-checks, and exits with code 2 instead of crashing.

All numbers in the figures are read from results.json / failures.csv / run_meta.json; the
script never invents values. Missing data is shown as "no data yet" / "no runs yet".
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
import textwrap
from pathlib import Path
from typing import Any, Iterable

# --------------------------------------------------------------------------------------
# Paths & constants
# --------------------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_RUNS_DIR = Path("/home/parshu/projects/kaggle/ple/runs")
DEFAULT_EVIDENCE_DIR = SCRIPT_DIR / "evidence" / "runs"
DEFAULT_OUT_DIR = SCRIPT_DIR / "figures"
DEFAULT_TEMPLATE = SCRIPT_DIR / "failures.template.csv"
DEFAULT_FAILURES_CANDIDATES = [
    SCRIPT_DIR / "evidence" / "failures.csv",
    SCRIPT_DIR / "failures.csv",
    SCRIPT_DIR / "evidence" / "failures.json",
    SCRIPT_DIR / "failures.template.csv",
]

# The 29 public dev tasks, in the order of ple/eval/dev_set.yaml (via notes/tasks.md §1.2).
# (task_id, discipline, grading)
DEV_TASKS_29: list[tuple[str, str, str]] = [
    ("data-hall-mep-routing", "Mechanical", "checks"),
    ("fire-test-validation-memo", "Mechanical", "rubric"),
    ("data-hall-mep-routing-offset", "Mechanical", "checks"),
    ("eor-review-corrections", "Structural", "checks-judge"),
    ("foundation-strategy", "Civil", "checks-judge"),
    ("landscape-sheet-revision", "Civil", "rubric"),
    ("data-center-site-model", "Civil", "checks"),
    ("engineers-estimate-check", "Civil", "rubric"),
    ("footing-settlement-verification", "Civil", "rubric"),
    ("solar-supplemental-review", "Electrical", "rubric"),
    ("solar-witness-test-package", "Electrical", "rubric"),
    ("frame-extension-method", "Civil", "checks"),
    ("fire-solve-convergence", "Mechanical", "rubric"),
    ("les-mesh-resolution", "Mechanical", "rubric"),
    ("mv-conveyance-study", "Electrical", "checks"),
    ("data-hall-device-takeoff", "Electrical", "checks"),
    ("division-26-specifications", "Electrical", "checks"),
    ("heat-rejection-life-cycle-cost", "Mechanical", "checks"),
    ("cooling-water-flush-plan", "Mechanical", "checks"),
    ("wind-diaphragm-shear", "Structural", "checks"),
    ("seismic-diaphragm-shear", "Structural", "checks"),
    ("roof-deck-design", "Structural", "checks"),
    ("fill-compaction-acceptance", "Civil", "rubric"),
    ("shoring-design-verification", "Civil", "rubric"),
    ("emergency-spillway-check", "Civil", "rubric"),
    ("pre-application-capacity-response", "Electrical", "rubric"),
    ("permission-to-operate-memo", "Electrical", "rubric"),
    ("backfeed-energization-reply", "Electrical", "rubric"),
    ("lv-cable-sizing", "Electrical", "checks-judge"),
]
DEV_TASK_IDS = [t[0] for t in DEV_TASKS_29]
N_DEV = len(DEV_TASKS_29)  # 29

# Failure taxonomy, in the order of the rubric / Figure 3. Keys are canonical CSV values.
FAILURE_CATEGORIES: list[dict[str, str]] = [
    {
        "key": "misread_drawing_callout",
        "short": "Misread drawing / callout",
        "figure": "Misread\ndrawing / callout",
        "definition": "Wrong dimension, tag, note or scope taken from a drawing, model, schedule or callout.",
    },
    {
        "key": "wrong_code_clause",
        "short": "Wrong code clause",
        "figure": "Wrong\ncode clause",
        "definition": "Applied the wrong code/standard, wrong edition, wrong clause or a superseded document.",
    },
    {
        "key": "calculation_error",
        "short": "Calculation / method error",
        "figure": "Calculation\n/ method",
        "definition": "Wrong derived number, wrong load case or governing scenario, wrong capacity check or calculation method.",
    },
    {
        "key": "unit_error",
        "short": "Unit error",
        "figure": "Unit\nerror",
        "definition": "Unit conversion, per-length vs per-area, kip vs kN, psf vs kPa, or sign/scale mistake.",
    },
    {
        "key": "stopped_early",
        "short": "Stopped early",
        "figure": "Stopped\nearly",
        "definition": "Run ended before the job was finished: truncated answer, hit budget, gave up.",
    },
    {
        "key": "missing_deliverable",
        "short": "Missing deliverable",
        "figure": "Missing\ndeliverable",
        "definition": "A required file, worksheet, zip member or output path was never created.",
    },
    {
        "key": "format_error",
        "short": "Format error",
        "figure": "Format\nerror",
        "definition": "Unreadable/corrupt file, wrong schema or column names, missing required section/field.",
    },
    {
        "key": "app_state_action_missing",
        "short": "App-state action missing",
        "figure": "App-state\naction missing",
        "definition": "Required MCP app action (email, tracking case, work package, ...) not done or not visible in app state.",
    },
    {
        "key": "crash_timeout",
        "short": "Crash / timeout",
        "figure": "Crash /\ntimeout",
        "definition": "Harness crash, container OOM, evaluator timeout, 429 retry exhaustion, or a task that never started.",
    },
    {
        "key": "unmeasured",
        "short": "Not run (unmeasured)",
        "figure": "Not run\n(unmeasured)",
        "definition": "Coverage marker, not a failure: task not executed in the reported runs (12 world/MCP tasks need multi-GB images).",
    },
]
FAILURE_KEYS = [c["key"] for c in FAILURE_CATEGORIES]
FAILURE_SHORT = {c["key"]: c["short"] for c in FAILURE_CATEGORIES}
FAILURE_FIGURE = {c["key"]: c["figure"] for c in FAILURE_CATEGORIES}

# Colour-blind-friendly categorical palette (8 classes, order matches FAILURE_CATEGORIES).
FAILURE_COLORS = [
    "#3b6fb6",  # misread drawing
    "#d97706",  # wrong code clause
    "#0e7490",  # calculation / method
    "#2f9e6b",  # unit error
    "#c2413b",  # stopped early
    "#7c5cbf",  # missing deliverable
    "#8a6d4b",  # format error
    "#d264a8",  # app-state action missing
    "#8b8f98",  # crash / timeout
    "#cbd5e1",  # unmeasured (coverage marker)
]

# Models named in the Stage-1 rubric / cross-model comparison table.
CANONICAL_MODELS = [
    "subq-savant-1.4-free",
    "iceman-contributor-free",
    "muse-ember-1.1-free",
]
MODEL_SHORT = {
    "subq-savant-1.4-free": "subq-savant-1.4",
    "iceman-contributor-free": "iceman-contributor",
    "muse-ember-1.1-free": "muse-ember-1.1",
}
MODEL_COLOR = {
    "subq-savant-1.4-free": "#2563eb",
    "iceman-contributor-free": "#d97706",
    "muse-ember-1.1-free": "#059669",
}
MODEL_COLOR_DARK = {
    "subq-savant-1.4-free": "#1e40af",
    "iceman-contributor-free": "#b45309",
    "muse-ember-1.1-free": "#047857",
}
_EXTRA_COLORS = ["#7c3aed", "#be123c", "#0891b2", "#4d7c0f", "#a16207", "#475569"]

# OpenCode Go proxy aliases -> upstream free model (notes/model-access.md §submission.yaml).
DEFAULT_MODEL_ALIASES = {
    "openai-compatible/ple-worker": "subq-savant-1.4-free",
    "openai-compatible/ple-long": "subq-savant-1.4-free",
    "openai-compatible/ple-judge": "subq-savant-1.4-free",
    "openai-compatible/subq-savant-1.4-free": "subq-savant-1.4-free",
    "openai-compatible/iceman-contributor-free": "iceman-contributor-free",
    "openai-compatible/muse-ember-1.1-free": "muse-ember-1.1-free",
    "subq-savant-1.4-free": "subq-savant-1.4-free",
    "iceman-contributor-free": "iceman-contributor-free",
    "muse-ember-1.1-free": "muse-ember-1.1-free",
}
FREE_MODEL_IDS = set(CANONICAL_MODELS)

# Config prefix -> marker family (A0 baseline, A1–A3 ablation, A4 full, B* budget, X* cross-model).
FAMILY_STYLE = {
    "baseline": {"marker": "o", "label": "baseline (A0: custom-openai loop)", "size": 95},
    "ablation": {"marker": "s", "label": "ablation step (A1–A3)", "size": 60},
    "full": {"marker": "*", "label": "full harness (A4)", "size": 190},
    "budget": {"marker": "^", "label": "budget ladder (B1–B4)", "size": 78},
    "cross": {"marker": "D", "label": "cross-model (X*)", "size": 62},
    "other": {"marker": "o", "label": "other run", "size": 62},
}

# --------------------------------------------------------------------------------------
# Optional matplotlib import (script must not crash when it is missing)
# --------------------------------------------------------------------------------------

try:  # pragma: no cover - environment dependent
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    from matplotlib.lines import Line2D
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
    import numpy as np

    HAVE_MPL = True
    MPL_IMPORT_ERROR = ""
except Exception as _exc:  # pragma: no cover - environment dependent
    HAVE_MPL = False
    MPL_IMPORT_ERROR = f"{type(_exc).__name__}: {_exc}"
    plt = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]


# --------------------------------------------------------------------------------------
# Small generic helpers
# --------------------------------------------------------------------------------------


def _log(msg: str, quiet: bool = False) -> None:
    if not quiet:
        print(msg)


def _warn(msg: str) -> None:
    print(f"warning: {msg}", file=sys.stderr)


def _read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(out) or math.isinf(out):
        return None
    return out


def _as_int(value: Any) -> int | None:
    f = _as_float(value)
    if f is None:
        return None
    return int(round(f))


def _clean_model_name(raw: str) -> str:
    raw = (raw or "").strip()
    if raw.startswith("openai-compatible/"):
        return raw.split("/", 1)[1]
    return raw


def _normalise_header(name: str) -> str:
    return (name or "").strip().lower().replace(" ", "_").replace("-", "_")


def _normalise_category(raw: str) -> str | None:
    """Map a CSV/JSON category label or key to a canonical failure key."""
    if not raw:
        return None
    k = raw.strip().lower()
    k = k.replace("&", "and").replace("/", "_").replace("-", "_").replace(" ", "_")
    while "__" in k:
        k = k.replace("__", "_")
    k = k.strip("_")
    if k in FAILURE_KEYS:
        return k
    aliases = {
        "misread_drawing": "misread_drawing_callout",
        "misread_callout": "misread_drawing_callout",
        "misread_drawing_or_callout": "misread_drawing_callout",
        "wrong_clause": "wrong_code_clause",
        "wrong_code": "wrong_code_clause",
        "wrong_code_edition": "wrong_code_clause",
        "wrong_edition": "wrong_code_clause",
        "units": "unit_error",
        "unit": "unit_error",
        "stopped": "stopped_early",
        "incomplete": "stopped_early",
        "early_stop": "stopped_early",
        "missing_file": "missing_deliverable",
        "missing_deliverables": "missing_deliverable",
        "missing_output": "missing_deliverable",
        "format": "format_error",
        "schema_error": "format_error",
        "corrupt_file": "format_error",
        "app_state": "app_state_action_missing",
        "missing_app_action": "app_state_action_missing",
        "app_state_missing": "app_state_action_missing",
        "app_action_missing": "app_state_action_missing",
        "crash": "crash_timeout",
        "timeout": "crash_timeout",
        "crash_or_timeout": "crash_timeout",
        "not_started": "crash_timeout",
    }
    return aliases.get(k)


# --------------------------------------------------------------------------------------
# Run discovery & parsing (results.json + run_meta.json + runs_index.json)
# --------------------------------------------------------------------------------------


def _discover_run_dirs(roots: Iterable[Path]) -> dict[str, Path]:
    """Map run-id -> run directory for every */results.json under the given roots.

    If a root is itself a results.json file, its parent directory is the run dir.
    Later roots override earlier ones on the same run id (evidence copies win).
    """
    found: dict[str, Path] = {}
    for root in roots:
        root = Path(root)
        if root.is_file() and root.name == "results.json":
            found[root.parent.name] = root.parent
            continue
        if root.is_file() and root.suffix == ".json":
            # A bare results-like JSON: treat as a single run named after the file stem.
            found[root.stem] = root.parent
            continue
        if not root.is_dir():
            continue
        candidates = sorted(root.glob("*/results.json"))
        for res in candidates:
            found[res.parent.name] = res.parent
    return found


def _load_runs_index(paths: Iterable[Path]) -> dict[str, Any]:
    """Merge runs_index.json files (later files override earlier keys)."""
    index: dict[str, Any] = {"models": {}, "runs": {}, "pricing": {}}
    for p in paths:
        p = Path(p)
        if not p.is_file():
            continue
        try:
            data = _read_json(p)
        except Exception as exc:  # noqa: BLE001 - defensive parser
            _warn(f"could not read runs index {p}: {exc}")
            continue
        if not isinstance(data, dict):
            continue
        for key in ("models", "runs", "pricing"):
            if isinstance(data.get(key), dict):
                index[key].update(data[key])
        for key in ("notes", "generated_by", "updated_at"):
            if key in data:
                index[key] = data[key]
    return index


def resolve_model(raw: str | None, meta: dict[str, Any], index: dict[str, Any]) -> str:
    """Resolve the canonical model label from results.json 'model' + metadata + index."""
    alias_map = {**DEFAULT_MODEL_ALIASES}
    if isinstance(index.get("models"), dict):
        alias_map.update({str(k): str(v) for k, v in index["models"].items()})
    for candidate in (meta.get("model"), meta.get("model_label"), meta.get("model_raw")):
        if candidate and str(candidate).strip():
            cand = str(candidate).strip()
            if cand in alias_map:
                return alias_map[cand]
            if cand in CANONICAL_MODELS or cand.startswith("google-cloud/"):
                return cand
            return _clean_model_name(cand)
    raw = (raw or "").strip()
    if not raw:
        return "unknown-model"
    if raw in alias_map:
        return alias_map[raw]
    cleaned = _clean_model_name(raw)
    if cleaned in alias_map:
        return alias_map[cleaned]
    return cleaned


def infer_family(config: str, explicit: str | None = None) -> str:
    """Infer plot family from run_meta.family or the config prefix."""
    if explicit:
        e = str(explicit).strip().lower()
        if e in FAMILY_STYLE:
            return e
    c = (config or "").strip().lower()
    if not c:
        return "other"
    if c.startswith("a0") or "baseline" in c:
        return "baseline"
    if c.startswith("a4") or c.startswith("full"):
        return "full"
    if c.startswith("b") or "budget" in c:
        return "budget"
    if c.startswith("x") or "cross" in c:
        return "cross"
    if c.startswith("a"):
        return "ablation"
    return "other"


def _tokens_of(task: dict[str, Any]) -> tuple[float, float, float] | None:
    """Return (prompt, completion, cache) for one task row, or None if not reported."""
    tok = task.get("tokens")
    if not isinstance(tok, dict) or not tok:
        return None
    prompt = _as_float(tok.get("input")) or 0.0
    completion = _as_float(tok.get("output")) or 0.0
    cache = _as_float(tok.get("cache")) or 0.0
    if prompt == 0.0 and completion == 0.0 and cache == 0.0:
        # An all-zero usage dict is treated as "not reported" (cf. kit's "not started" rule).
        return None
    return prompt, completion, cache


def load_runs(
    roots: Iterable[Path],
    index: dict[str, Any],
    quiet: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Load every discovered results.json into a normalised run record.

    Returns (runs, errors). Never raises on a malformed run: the run is skipped and the
    error is reported. See evidence-schema.md for the source fields.
    """
    run_dirs = _discover_run_dirs(roots)
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    index_runs = index.get("runs") if isinstance(index.get("runs"), dict) else {}
    pricing = index.get("pricing") if isinstance(index.get("pricing"), dict) else {}

    for run_id in sorted(run_dirs):
        run_dir = run_dirs[run_id]
        res_path = run_dir / "results.json"
        try:
            if res_path.name == "results.json" and res_path.is_file():
                results = _read_json(res_path)
            else:  # bare json passed via --runs-dir
                results = _read_json(run_dir / f"{run_id}.json")
        except Exception as exc:  # noqa: BLE001 - defensive parser
            errors.append(f"{run_id}: unreadable results.json ({type(exc).__name__}: {exc})")
            continue
        if not isinstance(results, dict):
            errors.append(f"{run_id}: results.json is not a JSON object")
            continue

        # Metadata precedence: run_meta.json in the run dir, then runs_index.runs[run_id].
        meta: dict[str, Any] = {}
        meta_path = run_dir / "run_meta.json"
        if meta_path.is_file():
            try:
                m = _read_json(meta_path)
                if isinstance(m, dict):
                    meta.update(m)
            except Exception as exc:  # noqa: BLE001
                _warn(f"{run_id}: unreadable run_meta.json ({exc}); ignoring it")
        idx_entry = index_runs.get(run_id)
        if isinstance(idx_entry, dict):
            meta.update(idx_entry)

        raw_tasks = results.get("tasks") if isinstance(results.get("tasks"), list) else []
        tasks: list[dict[str, Any]] = []
        prompt_tok = completion_tok = cache_tok = 0.0
        token_tasks = 0
        agent_seconds = 0.0
        seconds_tasks = 0
        n_measured = n_ok = 0
        seen_ids: set[str] = set()
        score_by_id: dict[str, float] = {}

        for row in raw_tasks:
            if not isinstance(row, dict):
                continue
            tid = str(row.get("id") or "").strip()
            if not tid:
                continue
            score = _as_float(row.get("score"))
            score = 0.0 if score is None else score
            measured = bool(row.get("measured"))
            kind = str(row.get("kind") or "")
            status = str(row.get("status") or "")
            secs = _as_float(row.get("seconds"))
            if secs is not None:
                agent_seconds += secs
                seconds_tasks += 1
            toks = _tokens_of(row)
            if toks is not None:
                p, c, ca = toks
                prompt_tok += p
                completion_tok += c
                cache_tok += ca
                token_tasks += 1
            if measured:
                n_measured += 1
            if kind == "ok":
                n_ok += 1
            seen_ids.add(tid)
            score_by_id[tid] = score
            tasks.append(
                {
                    "id": tid,
                    "score": score,
                    "measured": measured,
                    "kind": kind,
                    "status": status,
                    "seconds": secs,
                    "tokens": toks,
                }
            )

        selected = len(tasks)
        known = set(DEV_TASK_IDS)
        in_dev = [t for t in tasks if t["id"] in known]
        sum_dev = sum(t["score"] for t in in_dev)
        dev_mean_29 = sum_dev / N_DEV
        reported = _as_float(results.get("score"))
        if reported is None:
            reported = (sum(t["score"] for t in tasks) / selected) if selected else 0.0
        partial = set(seen_ids) != known
        missing_from_run = [tid for tid in DEV_TASK_IDS if tid not in seen_ids]
        tokens_ok = token_tasks > 0
        seconds_ok = seconds_tasks > 0

        model_raw = str(results.get("model") or "")
        model = resolve_model(model_raw, meta, index)

        # Cost: explicit meta -> priced tokens -> free-tier heuristic -> unknown (None).
        cost_usd = _as_float(meta.get("cost_usd"))
        cost_basis = "run_meta"
        if cost_usd is None and model and isinstance(pricing.get(model), dict):
            pr = pricing[model]
            pin = _as_float(pr.get("usd_per_1m_input"))
            pout = _as_float(pr.get("usd_per_1m_output"))
            if pin is not None and pout is not None and tokens_ok:
                cost_usd = (prompt_tok / 1e6) * pin + (completion_tok / 1e6) * pout
                cost_basis = "tokens x configured price"
        if cost_usd is None and (model in FREE_MODEL_IDS or "free" in model.lower()):
            cost_usd = 0.0
            cost_basis = "free-tier (model id ends in -free; usage cost 0 in probes)"
        if cost_usd is None:
            cost_basis = "unknown (add cost_usd to run_meta.json / runs_index.json)"

        config = str(meta.get("config") or "")
        family = infer_family(config, meta.get("family"))
        label = str(meta.get("label") or "").strip()
        if not label:
            label = config or run_id
        budget = meta.get("budget") if isinstance(meta.get("budget"), dict) else {}
        budget_sec = _as_int(meta.get("budget_sec"))
        if budget_sec is None:
            budget_sec = _as_int(budget.get("task_budget_sec"))

        run = {
            "run_id": run_id,
            "run_dir": str(run_dir),
            "results_path": str(res_path),
            "label": label,
            "config": config,
            "family": family,
            "model": model,
            "model_raw": model_raw,
            "date": str(results.get("date") or meta.get("finished_at") or ""),
            "submission": str(results.get("submission") or ""),
            "judge_model": str(results.get("judge_model") or ""),
            "n_selected": selected,
            "n_measured": n_measured,
            "n_ok": n_ok,
            "partial": partial,
            "missing_from_run": missing_from_run,
            "score_reported": round(reported, 6),
            "dev_mean_29": round(dev_mean_29, 6),
            "prompt_tokens": int(prompt_tok) if tokens_ok else None,
            "completion_tokens": int(completion_tok) if tokens_ok else None,
            "cache_tokens": int(cache_tok) if tokens_ok else None,
            "total_tokens": int(prompt_tok + completion_tok) if tokens_ok else None,
            "tokens_tasks": token_tasks,
            "agent_seconds": round(agent_seconds, 2) if seconds_ok else None,
            "wall_hours": round(agent_seconds / 3600.0, 4) if seconds_ok else None,
            "seconds_tasks": seconds_tasks,
            "wall_clock_sec": _as_float(meta.get("wall_clock_sec")),
            "model_calls": _as_int(meta.get("model_calls")),
            "tool_calls": _as_int(meta.get("tool_calls")),
            "cost_usd": None if cost_usd is None else round(cost_usd, 4),
            "cost_basis": cost_basis,
            "budget_sec": budget_sec,
            "max_turns": _as_int(meta.get("max_turns") or budget.get("max_turns")),
            "verify": meta.get("verify"),
            "max_fix_rounds": _as_int(meta.get("max_fix_rounds") or budget.get("max_fix_rounds")),
            "commit": str(meta.get("commit") or ""),
            "notes": str(meta.get("notes") or ""),
            "status": "ok",
        }
        runs.append(run)

    if not quiet:
        for err in errors:
            _warn(err)
    return runs, errors


# --------------------------------------------------------------------------------------
# Failure-label parsing (failures.csv / failures.json)
# --------------------------------------------------------------------------------------


def build_failure_template_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for tid, _disc, _grading in DEV_TASKS_29:
        for cat in FAILURE_CATEGORIES:
            rows.append(
                {
                    "task_id": tid,
                    "model": "",
                    "config": "",
                    "category": cat["key"],
                    "count": "",
                    "severity": "",
                    "evidence": "",
                    "notes": "",
                }
            )
    return rows


def write_failure_template(path: Path) -> int:
    rows = build_failure_template_rows()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["task_id", "model", "config", "category", "count", "severity", "evidence", "notes"],
        )
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def _failure_rows_from_json(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("rows", "failures", "labels", "data"):
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
    return []


def load_failures(
    path: Path,
    config_filter: str | None = None,
    quiet: bool = False,
) -> dict[str, Any]:
    """Parse failure labels. Never raises; returns a record with rows / data / notes.

    A model has "data" iff at least one row names that model with a numeric count
    (including an explicit 0). The empty template (blank model + blank count) therefore
    reads as "no data yet" rather than "zero failures".
    """
    out: dict[str, Any] = {
        "path": str(path),
        "exists": False,
        "rows": [],            # normalised rows {task_id, model, config, category, count, ...}
        "counts": {},          # model -> {task_id -> {category -> count}}
        "models": [],          # ordered canonical models + extras that appear
        "models_with_data": [],
        "total": 0,
        "configs_seen": [],
        "warnings": [],
        "no_data_reason": "",
    }
    if not path.is_file():
        out["no_data_reason"] = f"failure label file not found: {path}"
        return out
    out["exists"] = True

    raw_rows: list[dict[str, Any]] = []
    try:
        if path.suffix.lower() == ".json":
            raw_rows = _failure_rows_from_json(_read_json(path))
        else:
            with open(path, "r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    raw_rows.append({_normalise_header(k): v for k, v in row.items() if k is not None})
    except Exception as exc:  # noqa: BLE001 - defensive parser
        out["no_data_reason"] = f"could not parse {path}: {type(exc).__name__}: {exc}"
        return out

    counts: dict[str, dict[str, dict[str, int]]] = {}
    models_seen: set[str] = set()
    models_with_data: set[str] = set()
    configs_seen: set[str] = set()
    normalised: list[dict[str, Any]] = []
    for row in raw_rows:
        # accept both normalised headers and raw CSV headers
        def pick(*names: str) -> str:
            for n in names:
                v = row.get(n)
                if v is None:
                    v = row.get(_normalise_header(n))
                if v is not None:
                    return str(v).strip()
            return ""

        tid = pick("task_id", "task", "id")
        model_raw = pick("model", "model_label")
        config = pick("config", "config_id", "run")
        cat_raw = pick("category", "failure_category", "taxonomy")
        cnt_raw = pick("count", "n", "occurrences")
        severity = pick("severity", "sev")
        evidence = pick("evidence", "evidence_path", "source")
        notes = pick("notes", "note", "comment")

        if not tid and not model_raw and not cnt_raw:
            continue
        if not tid:
            out["warnings"].append(f"row without task_id skipped: {row}")
            continue
        if not model_raw:
            # Template rows: blank model -> unfilled, ignored (no data yet).
            continue
        cat = _normalise_category(cat_raw)
        if cat is None:
            out["warnings"].append(f"unknown failure category {cat_raw!r} for {tid}/{model_raw}; row skipped")
            continue
        if config_filter and config and config != config_filter:
            continue
        if cnt_raw == "":
            # Model + task named but count not filled in: still unfilled.
            continue
        cnt = _as_int(cnt_raw)
        if cnt is None or cnt < 0:
            out["warnings"].append(f"bad count {cnt_raw!r} for {tid}/{model_raw}/{cat}; row skipped")
            continue
        model = resolve_model(model_raw, {}, {"models": {}})
        models_seen.add(model)
        models_with_data.add(model)
        if config:
            configs_seen.add(config)
        counts.setdefault(model, {}).setdefault(tid, {})
        counts[model][tid][cat] = counts[model][tid].get(cat, 0) + cnt
        normalised.append(
            {
                "task_id": tid,
                "model": model,
                "config": config,
                "category": cat,
                "count": cnt,
                "severity": severity,
                "evidence": evidence,
                "notes": notes,
            }
        )

    out["rows"] = normalised
    out["counts"] = counts
    out["configs_seen"] = sorted(configs_seen)
    # Display order: the three rubric models first (even with no data), then extras.
    models = list(CANONICAL_MODELS)
    for m in sorted(models_seen):
        if m not in models:
            models.append(m)
    out["models"] = models
    out["models_with_data"] = [m for m in models if m in models_with_data]
    out["total"] = sum(
        sum(cat.values()) for m in counts for cat in counts[m].values()
    )
    if not normalised:
        if out["warnings"]:
            out["no_data_reason"] = "failure label file has no usable rows (see warnings)"
        else:
            out["no_data_reason"] = (
                "failure label file has no filled rows (template rows have blank model/count)"
            )
    if config_filter and len(models_with_data) == 0:
        out["no_data_reason"] = f"no failure rows for --config {config_filter!r}"
    if not quiet:
        for w in out["warnings"]:
            _warn(w)
    return out


def failure_matrix(
    data: dict[str, Any],
    models: Iterable[str] | None = None,
) -> tuple[list[str], list[str], dict[str, dict[str, dict[str, int]]], list[str]]:
    """Return (task_ids, models, counts[model][task][cat], extra_task_ids)."""
    models = list(models) if models is not None else list(data["models"])
    counts = data["counts"]
    extra: list[str] = []
    for m in models:
        for tid in counts.get(m, {}):
            if tid not in DEV_TASK_IDS and tid not in extra:
                extra.append(tid)
    task_ids = list(DEV_TASK_IDS) + sorted(extra)
    matrix: dict[str, dict[str, dict[str, int]]] = {}
    for m in models:
        matrix[m] = {}
        for tid in task_ids:
            matrix[m][tid] = {c["key"]: 0 for c in FAILURE_CATEGORIES}
        for tid, cats in counts.get(m, {}).items():
            for cat, n in cats.items():
                matrix[m].setdefault(tid, {c["key"]: 0 for c in FAILURE_CATEGORIES})
                matrix[m][tid][cat] = matrix[m].get(tid, {}).get(cat, 0) + n
    return task_ids, models, matrix, extra


# --------------------------------------------------------------------------------------
# CSV exports for the writeup tables
# --------------------------------------------------------------------------------------

RUN_SUMMARY_FIELDS = [
    "run_id",
    "label",
    "config",
    "family",
    "model",
    "model_raw",
    "date",
    "n_selected",
    "n_measured",
    "n_ok",
    "partial",
    "score_reported",
    "dev_mean_29",
    "unmeasured",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "cache_tokens",
    "tokens_tasks",
    "agent_seconds",
    "wall_hours",
    "wall_clock_sec",
    "model_calls",
    "tool_calls",
    "cost_usd",
    "cost_basis",
    "budget_sec",
    "max_turns",
    "verify",
    "max_fix_rounds",
    "commit",
    "judge_model",
    "notes",
    "run_dir",
]


def write_runs_summary(runs: list[dict[str, Any]], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "runs_summary.csv"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=RUN_SUMMARY_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for run in runs:
            row = dict(run)
            row["unmeasured"] = len(run.get("missing_from_run", []))
            if row.get("verify") is None:
                row["verify"] = ""
            writer.writerow(row)
    return path


def write_failures_outputs(
    data: dict[str, Any],
    task_ids: list[str],
    models: list[str],
    matrix: dict[str, dict[str, dict[str, int]]],
    out_dir: Path,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    # failures_summary.csv
    summary = out_dir / "failures_summary.csv"
    with open(summary, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["model", "category", "category_label", "count", "tasks_with_failure", "task_ids"]
        )
        for m in models:
            for c in FAILURE_CATEGORIES:
                cat = c["key"]
                tasks_hit = [tid for tid in task_ids if matrix[m].get(tid, {}).get(cat, 0) > 0]
                total = sum(matrix[m].get(tid, {}).get(cat, 0) for tid in task_ids)
                writer.writerow(
                    [m, cat, c["short"], total, len(tasks_hit), ";".join(tasks_hit)]
                )
    # figure3_counts.csv
    counts_csv = out_dir / "figure3_counts.csv"
    with open(counts_csv, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["model", "task_id", "category", "count"])
        for m in models:
            for tid in task_ids:
                for cat in FAILURE_KEYS:
                    writer.writerow([m, tid, cat, matrix[m].get(tid, {}).get(cat, 0)])
    return summary, counts_csv


# --------------------------------------------------------------------------------------
# Figure 1 — architecture diagram (drawn from a small spec)
# --------------------------------------------------------------------------------------

ARCH_SPEC: dict[str, Any] = {
    "title": "PELE harness architecture: plan & execute \u2192 preflight \u2192 verify \u2192 repair",
    "subtitle": (
        "One worker thread plans (record_plan) and executes; deterministic preflight runs before any "
        "verifier call; each verifier is a fresh, read-only context; gaps are repaired in the worker thread."
    ),
    "footer": (
        "Ablation env: DISABLE_PLAN / DISABLE_PREFLIGHT / DISABLE_VERIFY / DISABLE_REPAIR \u2014 "
        "A0 all off; A1 plan; A2 +preflight; A3 +verify; A4 full.  Local dev only: "
        "MIRROR_TOOL_RESULTS=auto (on for openai-compatible, off for google-cloud), VERIFIER_MODEL "
        "(ignored for google-cloud).  Budget: TASK_BUDGET_SEC (default 3600 s) capped by evaluator "
        "time_left; hard stop 30 s before B; worker wraps at 0.28\u00b7B, verifier round 1 at 0.15\u00b7B, "
        "repair 1 at 0.06\u00b7B.  Fair play: generic manifest/checks from the instruction/plan only; "
        "no task-ID branching; never reads graders or artifacts/."
    ),
    "containers": [
        {
            "id": "evaluator",
            "x": 1.0,
            "y": 15.0,
            "w": 17.5,
            "h": 46.0,
            "title": "EVALUATOR / TASK CONTAINER",
            "fill": "#f8fafc",
            "edge": "#94a3b8",
        },
        {
            "id": "harness",
            "x": 24.0,
            "y": 15.0,
            "w": 72.0,
            "h": 46.0,
            "title": "serve.py HARNESS  (orchestration in serve.py; harness.py re-exports; 2 CPU \u00b7 4 GB)",
            "fill": "#eff6ff",
            "edge": "#3b82f6",
        },
    ],
    "nodes": [
        # --- evaluator / task container -------------------------------------------------
        {
            "id": "task",
            "x": 2.3,
            "y": 45.0,
            "w": 14.9,
            "h": 11.5,
            "title": "Task container",
            "lines": ["instruction + project files", "2\u20134 CPU \u00b7 4\u201312 GB", "no internet"],
            "fill": "#ffffff",
            "edge": "#64748b",
            "kind": "external",
        },
        {
            "id": "mcp",
            "x": 2.3,
            "y": 30.5,
            "w": 14.9,
            "h": 11.5,
            "title": "Task MCP servers",
            "lines": ["email \u00b7 docs \u00b7 CAD \u00b7 tracking", "12/29 dev tasks", "8\u201316 app groups"],
            "fill": "#ffffff",
            "edge": "#64748b",
            "kind": "external",
        },
        {
            "id": "grader",
            "x": 2.3,
            "y": 16.8,
            "w": 14.9,
            "h": 11.0,
            "title": "Grader",
            "lines": ["12 checks \u00b7 14 rubric", "3 checks-judge", "reads files + final_message"],
            "fill": "#ffffff",
            "edge": "#64748b",
            "kind": "external",
        },
        # --- harness stages -------------------------------------------------------------
        {
            "id": "worker",
            "x": 25.4,
            "y": 40.0,
            "w": 13.6,
            "h": 15.0,
            "title": "1 \u00b7 WORKER",
            "lines": ["plan + execute, one thread", "record_plan \u2192 manifest", "full tools + MCP \u00b7 0.28\u00b7B"],
            "fill": "#ffffff",
            "edge": "#1d4ed8",
            "kind": "stage",
            "accent": "#2563eb",
        },
        {
            "id": "preflight",
            "x": 40.2,
            "y": 40.0,
            "w": 11.4,
            "h": 15.0,
            "title": "2 \u00b7 PREFLIGHT",
            "lines": ["deterministic, stdlib", "exists \u00b7 format \u00b7 zip/IFC", "\u226490 s \u00b7 fail \u2192 gap"],
            "fill": "#ffffff",
            "edge": "#b45309",
            "kind": "stage",
            "accent": "#d97706",
        },
        {
            "id": "verify",
            "x": 52.8,
            "y": 40.0,
            "w": 11.4,
            "h": 15.0,
            "title": "3 \u00b7 VERIFIER",
            "lines": ["fresh, read-only", "1 per round (\u22643 convs)", "skipped if <75 s left"],
            "fill": "#ffffff",
            "edge": "#b45309",
            "kind": "stage",
            "accent": "#d97706",
        },
        {
            "id": "repair",
            "x": 66.0,
            "y": 22.2,
            "w": 13.6,
            "h": 13.0,
            "title": "4 \u00b7 REPAIR",
            "lines": ["gaps \u2192 worker thread", "fresh preflight + verifier", "\u22642 rounds"],
            "fill": "#ffffff",
            "edge": "#b45309",
            "kind": "stage",
            "accent": "#d97706",
        },
        {
            "id": "final",
            "x": 84.4,
            "y": 40.0,
            "w": 10.8,
            "h": 15.0,
            "title": "5 \u00b7 FINAL GATE",
            "lines": ["worker summary +", "[verification] note", "\u2192 final_message"],
            "fill": "#ffffff",
            "edge": "#047857",
            "kind": "stage",
            "accent": "#059669",
        },
        # --- model endpoint -------------------------------------------------------------
        {
            "id": "model",
            "x": 101.0,
            "y": 41.0,
            "w": 18.0,
            "h": 18.5,
            "title": "MODEL ENDPOINT",
            "lines": [
                "OpenAI-compatible API",
                "Stage 2: google-cloud/<id>",
                "sponsored \u00b7 3 runs/task",
                "Local dev: iceman via proxy",
                "MIRROR_TOOL_RESULTS=auto*",
            ],
            "fill": "#f5f3ff",
            "edge": "#7c3aed",
            "kind": "model",
            "accent": "#7c3aed",
        },
        # --- evidence band --------------------------------------------------------------
        {
            "id": "evidence",
            "x": 24.0,
            "y": 4.6,
            "w": 72.0,
            "h": 9.2,
            "title": "EVIDENCE & ARTEFACTS  (per run)",
            "lines": [
                "Host runs (no Docker): evidence/host-runs/ + host_grade \u2192 host_runs_index.json \u00b7 failures.csv",
                "eval/run.py: results.json (scores \u00b7 tokens \u00b7 seconds) \u00b7 trajectory.json \u00b7 serve.log \u2192 Figures 2\u20133, Tables 1\u20134",
                "artifacts/: deliverables + final_message \u2192 grader   \u00b7   * local mirror: tool outputs also sent as a user message (off for google-cloud)",
            ],
            "fill": "#f8fafc",
            "edge": "#94a3b8",
            "kind": "evidence",
            "title_color": "#334155",
        },
    ],
    "edges": [
        # protocol & MCP links
        {
            "from": "task",
            "to": "harness",
            "from_xy": (17.2, 51.0),
            "to_xy": (24.0, 51.0),
            "arrow": "<|-|>",
            "color": "#334155",
            "label": "serve protocol\n(WebSocket)",
            "label_xy": (20.5, 54.6),
            "fontsize": 7.4,
        },
        {
            "from": "mcp",
            "to": "harness",
            "from_xy": (17.2, 36.2),
            "to_xy": (24.0, 36.2),
            "arrow": "<|-|>",
            "color": "#334155",
            "label": "MCP tools\nover task http",
            "label_xy": (20.5, 32.4),
            "fontsize": 7.4,
        },
        # main chain
        {
            "from": "worker",
            "to": "preflight",
            "from_xy": (39.0, 47.5),
            "to_xy": (40.2, 47.5),
            "arrow": "-|>",
            "color": "#1d4ed8",
            "label": "",
        },
        {
            "from": "preflight",
            "to": "verify",
            "from_xy": (51.6, 47.5),
            "to_xy": (52.8, 47.5),
            "arrow": "-|>",
            "color": "#d97706",
            "label": "",
        },
        {
            "from": "verify",
            "to": "final",
            "from_xy": (64.2, 47.5),
            "to_xy": (84.4, 47.5),
            "arrow": "-|>",
            "color": "#059669",
            "label": "PASS (no gaps)",
            "label_xy": (74.6, 49.0),
            "fontsize": 8.0,
        },
        {
            "from": "preflight",
            "to": "repair",
            "from_xy": (49.0, 40.0),
            "to_xy": (66.6, 35.2),
            "arrow": "-|>",
            "color": "#d97706",
            "style": "dashed",
            "label": "hard fail",
            "label_xy": (55.6, 35.6),
            "fontsize": 7.8,
        },
        {
            "from": "verify",
            "to": "repair",
            "from_xy": (59.6, 40.0),
            "to_xy": (70.0, 35.2),
            "arrow": "-|>",
            "color": "#d97706",
            "label": "gaps",
            "label_xy": (68.6, 38.4),
            "fontsize": 7.8,
        },
        {
            "from": "repair",
            "to": "preflight",
            "from_xy": (66.0, 27.5),
            "to_xy": (46.4, 40.0),
            "arrow": "-|>",
            "color": "#b45309",
            "style": "dashed",
            "rad": -0.20,
            "label": "re-check after repair\n(fresh context, \u22642 rounds)",
            "label_xy": (42.4, 30.8),
            "fontsize": 7.4,
        },
        {
            "from": "repair",
            "to": "final",
            "from_xy": (79.6, 27.5),
            "to_xy": (89.8, 40.0),
            "arrow": "-|>",
            "color": "#047857",
            "style": "dashed",
            "rad": -0.18,
            "label": "gaps closed /\nrounds exhausted",
            "label_xy": (86.8, 30.2),
            "fontsize": 7.4,
        },
        # model endpoint
        {
            "from": "harness",
            "to": "model",
            "from_xy": (96.0, 49.5),
            "to_xy": (101.0, 49.5),
            "arrow": "<|-|>",
            "color": "#7c3aed",
            "label": "LLM calls\n(streamed)",
            "label_xy": (98.5, 53.0),
            "fontsize": 7.3,
        },
        # evidence
        {
            "from": "harness",
            "to": "evidence",
            "from_xy": (60.0, 15.0),
            "to_xy": (60.0, 13.8),
            "arrow": "-|>",
            "color": "#64748b",
            "style": "dashed",
            "label": "",
        },
    ],
}


def _load_arch_spec(path: Path | None, target_model: str) -> dict[str, Any]:
    spec: dict[str, Any]
    if path is not None:
        try:
            loaded = _read_json(path)
            if not isinstance(loaded, dict) or "nodes" not in loaded or "edges" not in loaded:
                raise ValueError("architecture spec JSON must contain 'nodes' and 'edges'")
            spec = loaded
        except Exception as exc:  # noqa: BLE001
            _warn(f"could not use --arch-spec {path} ({exc}); using built-in spec")
            spec = json.loads(json.dumps(ARCH_SPEC))
    else:
        spec = json.loads(json.dumps(ARCH_SPEC))
    # Substitute the target model placeholder in the model node's lines.
    for node in spec.get("nodes", []):
        if node.get("id") == "model":
            node["lines"] = [
                line.replace("google-cloud/<id>", target_model) for line in node.get("lines", [])
            ]
    return spec


def _node_map(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {n["id"]: n for n in spec["nodes"]}


def _anchor(node: dict[str, Any], side: str) -> tuple[float, float]:
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]
    if side == "left":
        return x, y + h / 2
    if side == "right":
        return x + w, y + h / 2
    if side == "top":
        return x + w / 2, y + h
    return x + w / 2, y  # bottom


def _edge_points(edge: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> tuple[tuple[float, float], tuple[float, float]]:
    def point(which: str, side_key: str) -> tuple[float, float]:
        if f"{which}_xy" in edge and edge[f"{which}_xy"] is not None:
            xy = edge[f"{which}_xy"]
            return float(xy[0]), float(xy[1])
        nid = edge.get(which)
        node = nodes[nid]
        side = edge.get(side_key)
        if side:
            return _anchor(node, side)
        return node["x"] + node["w"] / 2, node["y"] + node["h"] / 2

    return point("from", "from_side"), point("to", "to_side")


def _draw_edge(ax: Any, edge: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> None:
    p1, p2 = _edge_points(edge, nodes)
    style = edge.get("style", "solid")
    color = edge.get("color", "#334155")
    arrowstyle = edge.get("arrow", "-|>")
    rad = float(edge.get("rad", 0.0))
    lw = float(edge.get("lw", 1.6 if style == "solid" else 1.25))
    patch = FancyArrowPatch(
        p1,
        p2,
        arrowstyle=arrowstyle,
        connectionstyle=f"arc3,rad={rad}",
        color=color,
        linewidth=lw,
        linestyle="-" if style == "solid" else (0, (4.2, 2.6)),
        shrinkA=1.5,
        shrinkB=1.5,
        mutation_scale=11.0,
        zorder=4,
        capstyle="round",
        joinstyle="round",
    )
    ax.add_patch(patch)
    label = edge.get("label", "")
    if label:
        xy = edge.get("label_xy")
        if xy is None:
            mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0
            dy = 2.2 * (1.0 if rad >= 0 else -1.0) if rad else 1.8
            xy = (mx, my + dy)
        ax.text(
            float(xy[0]),
            float(xy[1]),
            label,
            ha="center",
            va="center",
            fontsize=float(edge.get("fontsize", 7.8)),
            color=edge.get("label_color", "#334155"),
            zorder=7,
            linespacing=1.15,
            bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="none", alpha=0.86),
        )


def _draw_node(ax: Any, node: dict[str, Any]) -> None:
    x, y, w, h = float(node["x"]), float(node["y"]), float(node["w"]), float(node["h"])
    kind = node.get("kind", "external")
    fill = node.get("fill", "#ffffff")
    edge = node.get("edge", "#64748b")
    lw = 1.35 if kind in ("stage", "model") else 1.1
    radius = 0.9 if kind in ("stage", "model") else 0.7
    box = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle=f"round,pad=0,rounding_size={radius}",
        linewidth=lw,
        edgecolor=edge,
        facecolor=fill,
        zorder=3,
    )
    ax.add_patch(box)
    accent = node.get("accent")
    if accent:
        # thin accent bar on the left edge
        bar = FancyBboxPatch(
            (x, y + 0.9),
            0.42,
            h - 1.8,
            boxstyle="round,pad=0,rounding_size=0.2",
            linewidth=0,
            facecolor=accent,
            zorder=4,
        )
        ax.add_patch(bar)

    title = node.get("title", "")
    title_size = float(node.get("title_size", 9.6 if kind in ("stage", "model") else 9.2))
    title_color = node.get("title_color", "#0f172a")
    lines: list[str] = list(node.get("lines", []))
    if kind == "evidence":
        ty = y + h - 1.9
        ax.text(x + 1.5, ty, title, ha="left", va="center", fontsize=8.6, fontweight="bold", color=title_color, zorder=6)
        for i, ln in enumerate(lines):
            ax.text(x + 1.5, ty - 2.1 - i * 2.05, ln, ha="left", va="center", fontsize=7.5, color="#475569", zorder=6)
        return

    cx = x + w / 2.0
    if accent:
        cx = x + w / 2.0 + 0.2
    if kind in ("stage", "model"):
        ty = y + h - 3.0
        ax.text(cx, ty, title, ha="center", va="center", fontsize=title_size, fontweight="bold", color=title_color, zorder=6)
        first = ty - 3.4
        step = 2.55
        for i, ln in enumerate(lines):
            ax.text(cx, first - i * step, ln, ha="center", va="center", fontsize=7.5, color="#334155", zorder=6)
    else:
        ty = y + h - 2.4
        ax.text(cx, ty, title, ha="center", va="center", fontsize=title_size, fontweight="bold", color=title_color, zorder=6)
        first = ty - 3.1
        for i, ln in enumerate(lines):
            ax.text(cx, first - i * 2.35, ln, ha="center", va="center", fontsize=7.7, color="#475569", zorder=6)


def draw_architecture(
    spec: dict[str, Any],
    out_dir: Path,
    dpi: int = 200,
    svg: bool = True,
) -> Path:
    fig = plt.figure(figsize=(16.0, 9.25), facecolor="white")
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0, 120)
    ax.set_ylim(0, 69.4)
    ax.set_aspect("equal")
    ax.axis("off")

    node_map = _node_map(spec)
    # containers first
    for c in spec.get("containers", []):
        box = FancyBboxPatch(
            (c["x"], c["y"]),
            c["w"],
            c["h"],
            boxstyle="round,pad=0,rounding_size=1.5",
            linewidth=1.35,
            edgecolor=c.get("edge", "#94a3b8"),
            facecolor=c.get("fill", "#f8fafc"),
            zorder=1,
        )
        ax.add_patch(box)
        ax.text(
            c["x"] + 1.6,
            c["y"] + c["h"] - 2.2,
            c["title"],
            ha="left",
            va="center",
            fontsize=7.9 if c["id"] == "evaluator" else 9.8,
            fontweight="bold",
            color="#1e293b",
            zorder=5,
        )

    edges = spec.get("edges", [])
    for e in edges:
        _draw_edge(ax, e, node_map)
    for node in spec.get("nodes", []):
        _draw_node(ax, node)

    ax.text(60.0, 66.4, spec.get("title", ""), ha="center", va="center", fontsize=16.5, fontweight="bold", color="#0f172a")
    ax.text(60.0, 63.3, spec.get("subtitle", ""), ha="center", va="center", fontsize=9.1, color="#475569")
    footer = spec.get("footer", "")
    if footer:
        wrapped = textwrap.fill(footer, width=182)
        ax.text(60.0, 3.45, wrapped, ha="center", va="top", fontsize=6.65, color="#64748b", linespacing=1.28)

    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / "figure1_architecture.png"
    fig.savefig(png, dpi=dpi, facecolor="white")
    if svg:
        fig.savefig(out_dir / "figure1_architecture.svg", facecolor="white")
    plt.close(fig)
    return png


# --------------------------------------------------------------------------------------
# Figure 2 — dev mean score vs compute cost
# --------------------------------------------------------------------------------------


def _model_color(model: str, extras: dict[str, str]) -> str:
    if model in MODEL_COLOR:
        return MODEL_COLOR[model]
    if model not in extras:
        extras[model] = _EXTRA_COLORS[len(extras) % len(_EXTRA_COLORS)]
    return extras[model]


def _short_model(model: str) -> str:
    return MODEL_SHORT.get(model, model.replace("google-cloud/", "gc/"))


def _short_config(config: str, run: dict[str, Any]) -> str:
    """Compact point label from a config key: A0..A4 -> A0..; B1_budget1200 -> B1 (1200s); X_iceman_A4 -> iceman A4."""
    c = (config or "").strip()
    parts = [p for p in re.split(r"[_\- ]+", c) if p]
    if not parts:
        return c
    head = parts[0].upper()
    if head in ("A0", "A1", "A2", "A3", "A4"):
        return head
    if head in ("B1", "B2", "B3", "B4", "B5"):
        b = run.get("budget_sec")
        return f"{head} ({b}s)" if b else head
    if head == "X" and len(parts) >= 2:
        m = parts[1].lower()
        tag = parts[2].upper() if len(parts) > 2 else ""
        if m in ("subq", "iceman", "muse"):
            return f"{m} {tag}".strip()
        return c
    return c


def _point_label(run: dict[str, Any]) -> str:
    label = run.get("label", "")
    config = run.get("config", "")
    rid = run.get("run_id", "")
    if label and label != rid and label != config:
        base = label  # explicit run_meta.label wins
    elif config:
        base = _short_config(config, run)
    else:
        base = rid
    if run["partial"] and f"/{N_DEV}" not in base:
        base += f" [{run['n_selected']}/{N_DEV}]"
    return base


def _draw_no_runs(ax: Any, panel_title: str, message: str, detail: str = "") -> None:
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_color("#cbd5e1")
    ax.set_facecolor("#fbfdff")
    ax.set_title(panel_title, fontsize=11.5, color="#334155", pad=8)
    ax.text(0.5, 0.56, message, ha="center", va="center", fontsize=15, fontweight="bold", color="#64748b", transform=ax.transAxes)
    if detail:
        ax.text(0.5, 0.41, detail, ha="center", va="center", fontsize=8.8, color="#64748b", transform=ax.transAxes, linespacing=1.5)


def _setup_axes(ax: Any) -> None:
    ax.set_facecolor("white")
    ax.grid(True, color="#e2e8f0", linewidth=0.8, zorder=0)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#94a3b8")
    ax.tick_params(colors="#334155", labelsize=8.8)


def _place_labels(ax: Any, fig: Any, items: list[tuple[float, float, str, str]], fontsize: float = 7.1) -> None:
    """Greedy collision-avoiding point labels (items: (x, y, text, color)).

    Tries a ring of offsets around each point in data/axes-fraction space and keeps the
    first box that overlaps neither another label nor another point. This keeps the
    ablation cluster readable without a third-party label-placement dependency.
    """
    if not items:
        return
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    pos = ax.get_position()
    ax_w_in = max(0.5, pos.width * fig.get_size_inches()[0])
    ax_h_in = max(0.5, pos.height * fig.get_size_inches()[1])

    def frac(x: float, y: float) -> tuple[float, float]:
        fx = (x - x0) / (x1 - x0) if x1 != x0 else 0.5
        fy = (y - y0) / (y1 - y0) if y1 != y0 else 0.5
        return fx, fy

    occupied: list[tuple[float, float, float, float]] = []
    for (x, y, _t, _c) in items:
        fx, fy = frac(x, y)
        w_pt, h_pt = 10.0 / 72.0 / ax_w_in, 10.0 / 72.0 / ax_h_in
        occupied.append((fx - w_pt, fx + w_pt, fy - h_pt, fy + h_pt))

    candidates = [
        (6, 7), (6, -11), (-6, 7), (-6, -11), (9, 0), (-9, 0), (0, 12), (0, -14),
        (11, 14), (-11, 14), (11, -17), (-11, -17), (17, 0), (-17, 0),
        (15, 10), (-15, 10), (15, -13), (-15, -13), (22, 4), (-22, 4),
    ]
    for (x, y, text, color) in sorted(items, key=lambda t: -t[1]):
        fx, fy = frac(x, y)
        w = (fontsize * 0.53 * len(text) + 4.0) / 72.0 / ax_w_in
        h = (fontsize * 1.45 + 2.0) / 72.0 / ax_h_in
        chosen: tuple[tuple[float, float, float, float], str] | None = None
        for dx, dy in candidates:
            ha = "left" if dx > 0 else ("right" if dx < 0 else "center")
            if ha == "left":
                lx0 = fx + dx / 72.0 / ax_w_in
            elif ha == "right":
                lx0 = fx + dx / 72.0 / ax_w_in - w
            else:
                lx0 = fx - w / 2.0
            ly0 = fy + dy / 72.0 / ax_h_in - h / 2.0
            rect = (lx0, lx0 + w, ly0, ly0 + h)
            if rect[0] < 0.008 or rect[1] > 0.992 or rect[2] < 0.012 or rect[3] > 0.988:
                continue
            if any(not (rect[1] <= o[0] or rect[0] >= o[1] or rect[3] <= o[2] or rect[2] >= o[3]) for o in occupied):
                continue
            chosen = (rect, ha)
            break
        if chosen is None:
            lx0 = fx + 6 / 72.0 / ax_w_in
            ly0 = fy + 7 / 72.0 / ax_h_in
            chosen = ((lx0, lx0 + w, ly0, ly0 + h), "left")
        rect, ha = chosen
        occupied.append(rect)
        tx_frac = rect[0] if ha == "left" else (rect[1] if ha == "right" else (rect[0] + rect[1]) / 2.0)
        ty_frac = (rect[2] + rect[3]) / 2.0
        # rect is in axes fraction; ax.text wants data coordinates.
        tx = x0 + tx_frac * (x1 - x0)
        ty = y0 + ty_frac * (y1 - y0)
        ax.text(
            tx,
            ty,
            text,
            ha=ha,
            va="center",
            fontsize=fontsize,
            color=color,
            zorder=7,
            bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.72),
        )


def draw_score_vs_cost(
    runs: list[dict[str, Any]],
    out_dir: Path,
    x_axis: str = "both",
    runs_roots: Iterable[Path] = (),
    dpi: int = 200,
    svg: bool = True,
) -> Path:
    panels: list[tuple[str, str]] = []
    if x_axis == "both":
        panels = [("tokens", "Cost: total tokens (prompt + completion, millions)"), ("wall", "Cost: agent wall time (sum of per-task seconds, hours)")]
    elif x_axis == "tokens":
        panels = [("tokens", "Cost: total tokens (prompt + completion, millions)")]
    elif x_axis == "wall":
        panels = [("wall", "Cost: agent wall time (sum of per-task seconds, hours)")]
    elif x_axis == "cost":
        panels = [("cost", "Cost: USD (from run_meta / configured pricing)")]
    else:
        raise ValueError(f"unknown x_axis {x_axis!r}")

    n = len(panels)
    fig_w = 7.1 * n + 0.6
    fig, axes = plt.subplots(1, n, figsize=(fig_w, 5.9), sharey=True)
    if n == 1:
        axes = [axes]
    fig.subplots_adjust(left=0.075, right=0.985, top=0.855, bottom=0.175, wspace=0.08)
    extras: dict[str, str] = {}

    def x_value(run: dict[str, Any], key: str) -> float | None:
        if key == "tokens":
            return None if run["total_tokens"] is None else run["total_tokens"] / 1e6
        if key == "wall":
            return None if run["wall_hours"] is None else run["wall_hours"]
        if key == "cost":
            return run["cost_usd"]
        return None

    if not runs:
        for ax, (key, title) in zip(axes, panels):
            _draw_no_runs(
                ax,
                title,
                "No runs yet",
                "Expected: <runs-dir>/*/results.json from eval/run.py\n"
                "then re-run: make_figures.py --runs-dir ... --out-dir figures",
            )
        fig.suptitle("Dev mean score vs compute cost \u2014 no runs yet", fontsize=14.5, fontweight="bold", color="#0f172a", y=0.975)
        fig.text(
            0.5,
            0.025,
            "Default runs dir: /home/parshu/projects/kaggle/ple/runs  (+ pele-writeup/evidence/runs).  Nothing is fabricated: the figure stays empty until real results.json files exist.",
            ha="center",
            va="center",
            fontsize=8.2,
            color="#64748b",
        )
    else:
        # determine y range
        ys = [max(0.0, min(1.0, float(r["score_reported"]))) for r in runs]
        ymax = max(ys) if ys else 0.0
        y_top = min(1.0, max(0.15, math.ceil((ymax + 0.06) * 20) / 20.0))
        if ymax > 0.86:
            y_top = 1.0
        no_token = [r for r in runs if x_value(r, "tokens") is None]
        no_wall = [r for r in runs if x_value(r, "wall") is None]
        no_cost = [r for r in runs if x_value(r, "cost") is None]
        any_full = any(not r["partial"] for r in runs)

        for ax, (key, title) in zip(axes, panels):
            _setup_axes(ax)
            ax.set_title(title, fontsize=10.8, color="#1e293b", pad=9)
            ax.set_ylim(0.0, y_top)
            ax.set_ylabel("results.json score (mean over tasks run)", fontsize=9.8, color="#1e293b")
            ax.set_xlabel({"tokens": "total tokens (millions)", "wall": "agent wall time (hours)", "cost": "cost (USD)"}[key], fontsize=9.8, color="#1e293b")
            pts: list[tuple[float, float]] = []
            label_items: list[tuple[float, float, str, str]] = []
            for r in runs:
                xv = x_value(r, key)
                if xv is None:
                    continue
                yv = max(0.0, min(1.0, float(r["score_reported"])))
                color = _model_color(r["model"], extras)
                fam = FAMILY_STYLE.get(r["family"], FAMILY_STYLE["other"])
                marker = fam["marker"]
                if r["partial"]:
                    ax.scatter([xv], [yv], s=fam["size"] + 12, marker=marker, facecolors="white", edgecolors=color, linewidths=1.9, zorder=6)
                else:
                    ax.scatter([xv], [yv], s=fam["size"] + 12, marker=marker, facecolors=color, edgecolors="white", linewidths=0.9, zorder=6)
                pts.append((xv, yv))
                if yv > 0.0:
                    label_items.append((xv, yv, _point_label(r), color))
            # Budget-ladder lines: connect full + budget points per model, ordered by x.
            for model in sorted({r["model"] for r in runs}):
                ladder = [
                    (x_value(r, key), max(0.0, min(1.0, float(r["score_reported"]))))
                    for r in runs
                    if r["model"] == model and r["family"] in ("budget", "full") and x_value(r, key) is not None
                ]
                if len(ladder) >= 2:
                    ladder.sort(key=lambda t: t[0])
                    ax.plot(
                        [p[0] for p in ladder],
                        [p[1] for p in ladder],
                        color=_model_color(model, extras),
                        linewidth=1.3,
                        alpha=0.5,
                        linestyle=(0, (3.5, 2.5)),
                        zorder=3,
                    )
            if pts:
                xs = [p[0] for p in pts]
                xmax = max(xs)
                if xmax <= 0:
                    ax.set_xlim(0, 1)
                else:
                    ax.set_xlim(0, xmax * 1.22)
                ax.set_xticks(_nice_ticks(0, xmax * 1.22))
                _place_labels(ax, fig, label_items, fontsize=7.1)
            else:
                _draw_no_runs(ax, title, "No data for this axis", "Harness may not have reported usage; see evidence-schema.md")
            missing = {"tokens": no_token, "wall": no_wall, "cost": no_cost}[key]
            if missing and pts:
                names = ", ".join(r["run_id"] for r in missing[:4]) + (" ..." if len(missing) > 4 else "")
                ax.text(0.99, 0.015, f"omitted (no data): {names}", transform=ax.transAxes, ha="right", va="bottom", fontsize=6.9, color="#64748b")

        # legends
        used_models = []
        for r in runs:
            if r["model"] not in used_models:
                used_models.append(r["model"])
        used_families = []
        for r in runs:
            if r["family"] not in used_families:
                used_families.append(r["family"])
        model_handles = [
            Line2D([0], [0], marker="o", color="none", markerfacecolor=_model_color(m, extras), markeredgecolor="white", markersize=8.5, label=_short_model(m))
            for m in used_models
        ]
        fam_handles = []
        for f in used_families:
            st = FAMILY_STYLE.get(f, FAMILY_STYLE["other"])
            fam_handles.append(
                Line2D([0], [0], marker=st["marker"], color="none", markerfacecolor="#475569", markeredgecolor="white", markersize=8.5 if f != "full" else 11, label=st["label"])
            )
        fam_handles.append(
            Line2D([0], [0], marker="o", color="none", markerfacecolor="white", markeredgecolor="#64748b", markeredgewidth=1.6, markersize=8, label="hollow = partial dev set ([k/29])")
        )
        leg1 = fig.legend(handles=model_handles, loc="lower left", bbox_to_anchor=(0.075, 0.012), ncol=min(len(model_handles), 4), frameon=False, fontsize=8.2, title="model", title_fontsize=8.2, handletextpad=0.4, columnspacing=1.1)
        leg1._legend_box.align = "left"
        fig.add_artist(leg1)
        leg2 = fig.legend(handles=fam_handles, loc="lower left", bbox_to_anchor=(0.49, 0.012), ncol=2, frameon=False, fontsize=7.9, title="config / marker", title_fontsize=8.2, handletextpad=0.45, columnspacing=0.9)
        leg2._legend_box.align = "left"
        fig.add_artist(leg2)

        fig.suptitle("Score vs compute cost (per-run mean; partial dev sets)", fontsize=14.8, fontweight="bold", color="#0f172a", y=0.975)
        sub = "y = mean score over tasks run; [k/29] + hollow = partial dev set; labels for score > 0 (zero-score runs in figures/runs_summary.csv)."
        if not any_full:
            sub = "WARNING: no full 29-task run yet \u2014 all points are partial dev sets; do not report these as the 29-task mean.  " + sub
        fig.text(0.5, 0.935, sub, ha="center", va="center", fontsize=7.6, color="#b45309" if not any_full else "#475569")

    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / "figure2_score_vs_cost.png"
    fig.savefig(png, dpi=dpi, facecolor="white")
    if svg:
        fig.savefig(out_dir / "figure2_score_vs_cost.svg", facecolor="white")
    plt.close(fig)
    return png


def _nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        return [lo, hi]
    span = hi - lo
    raw = span / max(1, n - 1)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1.0
    for mult in (1, 2, 2.5, 5, 10):
        step = mult * mag
        if span / step <= 7:
            break
    first = math.ceil(lo / step) * step
    ticks = []
    v = first
    while v <= hi + step * 0.001:
        ticks.append(round(v, 6))
        v += step
    return ticks


# --------------------------------------------------------------------------------------
# Figure 3 — failure breakdown per task x model
# --------------------------------------------------------------------------------------


def draw_failure_breakdown(
    data: dict[str, Any],
    out_dir: Path,
    config_filter: str | None = None,
    dpi: int = 200,
    svg: bool = True,
) -> Path:
    task_ids, models, matrix, _extra = failure_matrix(data)
    n_models = len(models)
    n_tasks = len(task_ids)
    any_data = bool(data["models_with_data"])
    fig_w = max(12.8, 4.35 * n_models + 3.2)
    fig_h = 11.6 if n_tasks >= 29 else 8.8
    fig = plt.figure(figsize=(fig_w, fig_h), facecolor="white")
    gs = fig.add_gridspec(
        2,
        n_models,
        height_ratios=[8.5, 1.0],
        hspace=0.32,
        wspace=0.085,
        left=0.132,
        right=0.975,
        top=0.852,
        bottom=0.17,
    )

    row_totals = {
        (m, tid): sum(matrix[m].get(tid, {}).values()) for m in models for tid in task_ids
    }
    data_max = max([1] + [v for m in data["models_with_data"] for v in row_totals.values()]) if any_data else 1
    # Integer-friendly shared x scale with headroom for end labels.
    nice = [2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 25, 30, 40, 50, 60, 80, 100, 150, 200]
    xlim = next((c for c in nice if c >= data_max * 1.12), float(math.ceil(data_max * 1.12 / 10) * 10))
    xlim = float(xlim)
    if xlim <= 6:
        ticks = list(range(0, int(xlim) + 1, 1))
    elif xlim <= 12:
        ticks = list(range(0, int(xlim) + 1, 2))
    elif xlim <= 30:
        ticks = list(range(0, int(xlim) + 1, 5))
    else:
        ticks = list(range(0, int(xlim) + 1, max(1, int(xlim) // 5)))

    axes_top = []
    for j, model in enumerate(models):
        ax = fig.add_subplot(gs[0, j], sharey=axes_top[0] if axes_top else None)
        axes_top.append(ax)
        model_has_data = model in data["models_with_data"]
        total_m = sum(row_totals[(model, tid)] for tid in task_ids)
        affected = sum(1 for tid in task_ids if row_totals[(model, tid)] > 0)
        color = MODEL_COLOR_DARK.get(model, "#334155")
        header = _short_model(model) if model in MODEL_SHORT else model

        if model_has_data:
            for i, tid in enumerate(task_ids):
                left = 0.0
                segments = [(k, int(matrix[model].get(tid, {}).get(cat, 0))) for k, cat in enumerate(FAILURE_KEYS)]
                nonzero = [(k, n) for k, n in segments if n > 0]
                labelled_inside = 0
                for k, n in nonzero:
                    ax.barh(i, n, left=left, height=0.64, color=FAILURE_COLORS[k], edgecolor="white", linewidth=0.55, zorder=3)
                    if (n / xlim) >= 0.15 and n >= 1:
                        ax.text(left + n / 2.0, i, str(n), ha="center", va="center", fontsize=6.3, color="white", fontweight="bold", zorder=5)
                        labelled_inside += 1
                    left += n
                if left > 0:
                    # Total at the bar end: for a single segment whose count already sits inside the
                    # bar, the inside number is enough; otherwise label the total.
                    if len(nonzero) >= 2 or labelled_inside == 0:
                        ax.text(left + 0.045 * xlim, i, f"{int(left)}", ha="left", va="center", fontsize=6.8, color="#334155", zorder=5)

        ax.set_xlim(0, xlim)
        ax.set_ylim(n_tasks - 0.5, -0.5)
        ax.set_xticks(ticks)
        ax.set_xticklabels([str(t) for t in ticks], fontsize=7.4, color="#334155")
        ax.set_yticks(range(n_tasks))
        if j == 0:
            ax.set_yticklabels(task_ids, fontsize=7.4, color="#1e293b")
            ax.tick_params(axis="y", length=0, pad=4, labelleft=True)
        else:
            # Shared y-axis: do NOT call set_yticklabels([]) here (the formatter is shared and
            # would blank the first panel's labels); hide the tick labels with tick_params.
            ax.tick_params(axis="y", length=0, labelleft=False)
        ax.tick_params(axis="x", length=0, pad=2)
        ax.set_xlabel("failures on task (count)", fontsize=8.1, color="#334155", labelpad=4)
        ax.grid(True, axis="x", color="#e2e8f0", linewidth=0.8, zorder=0)
        for spine in ("top", "right", "left"):
            ax.spines[spine].set_visible(False)
        ax.spines["bottom"].set_color("#94a3b8")
        ax.spines["bottom"].set_linewidth(0.8)

        if model_has_data:
            unm = sum(int(matrix[model].get(tid, {}).get("unmeasured", 0)) for tid in task_ids)
            labelled = sum(
                1
                for tid in task_ids
                if any(int(matrix[model].get(tid, {}).get(cat, 0)) > 0 for cat in FAILURE_KEYS if cat != "unmeasured")
            )
            sub = f"{total_m} incidents" + (f" ({unm} not run)" if unm else "") + f" \u00b7 {labelled}/{n_tasks} tasks with failure labels"
        else:
            sub = "no data yet"
            ax.text(
                0.5,
                0.5,
                "no data yet",
                transform=ax.transAxes,
                ha="center",
                va="center",
                fontsize=12.5,
                color="#64748b",
                zorder=10,
                bbox=dict(boxstyle="round,pad=0.45", facecolor="white", edgecolor="#cbd5e1", alpha=0.95),
            )
        ax.set_title(
            f"{header}\n{sub}",
            fontsize=9.9 if model_has_data else 9.6,
            color=color if model_has_data else "#64748b",
            pad=7,
            linespacing=1.35,
            fontweight="bold",
        )

    # Bottom: category totals per model (stacked horizontal bars) + legend.
    axb = fig.add_subplot(gs[1, :])
    totals = {m: sum(row_totals[(m, tid)] for tid in task_ids) for m in models}
    xmax_total = max(1, max(totals.values()))
    ypos = list(range(len(models)))[::-1]
    for yi, model in zip(ypos, models):
        left = 0.0
        if model not in data["models_with_data"]:
            axb.text(0.012 * xmax_total, yi, "no data yet", ha="left", va="center", fontsize=8.2, color="#64748b", style="italic")
            continue
        for k, cat in enumerate(FAILURE_KEYS):
            n = sum(matrix[model].get(tid, {}).get(cat, 0) for tid in task_ids)
            if n <= 0:
                continue
            axb.barh(yi, n, left=left, height=0.56, color=FAILURE_COLORS[k], edgecolor="white", linewidth=0.7, zorder=3)
            if n >= max(1, 0.055 * xmax_total):
                axb.text(left + n / 2.0, yi, str(n), ha="center", va="center", fontsize=7.2, color="white", fontweight="bold", zorder=5)
            left += n
        axb.text(left + 0.012 * xmax_total, yi, f"total {int(left)}", ha="left", va="center", fontsize=7.8, color="#334155", zorder=5)
    axb.set_yticks(ypos)
    axb.set_yticklabels([_short_model(m) if m in MODEL_SHORT else m for m in models], fontsize=8.6, color="#1e293b")
    axb.set_xlim(0, xmax_total * 1.17)
    axb.set_ylim(-0.65, len(models) - 0.35)
    axb.set_xlabel("labelled failure incidents (sum over 29 dev tasks)", fontsize=8.6, color="#334155", labelpad=4)
    axb.tick_params(axis="x", labelsize=7.6, colors="#334155")
    axb.tick_params(axis="y", length=0)
    for spine in ("top", "right", "left"):
        axb.spines[spine].set_visible(False)
    axb.spines["bottom"].set_color("#94a3b8")
    axb.grid(True, axis="x", color="#e2e8f0", linewidth=0.8, zorder=0)
    axb.set_title("Failures by category (grey = not run)", fontsize=9.2, color="#1e293b", loc="left", pad=4)

    handles = [
        Line2D([0], [0], marker="s", color="none", markerfacecolor=FAILURE_COLORS[k], markersize=8.5, label=c["short"])
        for k, c in enumerate(FAILURE_CATEGORIES)
    ]
    axb.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.46, -0.46),
        ncol=4,
        frameon=False,
        fontsize=8.2,
        handletextpad=0.45,
        columnspacing=1.7,
    )

    fig.suptitle(f"Dev-set failure breakdown: {n_tasks} tasks \u00d7 {len(FAILURE_CATEGORIES)-1} failure categories (+ not run) \u00d7 {n_models} models", fontsize=14.0, fontweight="bold", color="#0f172a", y=0.974)
    if any_data:
        cfg = ", ".join(data["configs_seen"][:5]) + (" \u2026" if len(data["configs_seen"]) > 5 else "") if data["configs_seen"] else "all configs (unlabelled)"
        if config_filter:
            cfg = config_filter
        src_path = Path(data["path"])
        try:
            src_disp = str(src_path.resolve().relative_to(SCRIPT_DIR))
        except Exception:  # noqa: BLE001
            src_disp = str(src_path)
        sub = (
            f"Counts from {src_disp} [configs: {cfg}]; each bar = one task's labelled failure incidents stacked by category; "
            "absence = 0; only triaged rows count; a task can carry several labels; grey = not run."
        )
        fig.text(0.5, 0.935, sub, ha="center", va="center", fontsize=7.7, color="#475569")
    else:
        reason = data.get("no_data_reason") or "no filled failure rows"
        banner = (
            "NO DATA YET \u2014 fill pele-writeup/evidence/failures.csv (template: failures.template.csv) "
            f"and re-run make_figures.py.  ({reason})"
        )
        fig.text(0.5, 0.935, banner, ha="center", va="center", fontsize=8.6, color="#b45309", fontweight="bold")

    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / "figure3_failure_breakdown.png"
    fig.savefig(png, dpi=dpi, facecolor="white")
    if svg:
        fig.savefig(out_dir / "figure3_failure_breakdown.svg", facecolor="white")
    plt.close(fig)
    return png


# --------------------------------------------------------------------------------------
# Cover image (optional; never fabricates numbers)
# --------------------------------------------------------------------------------------


def draw_cover(out_dir: Path, headline: str = "", repo_sha: str = "", target_model: str = "") -> Path:
    fig = plt.figure(figsize=(12.0, 6.3), dpi=100, facecolor="#0b1220")
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0, 120)
    ax.set_ylim(0, 63)
    ax.axis("off")
    # subtle gradient-ish bands
    ax.add_patch(FancyBboxPatch((0, 0), 120, 63, boxstyle="round,pad=0,rounding_size=0", linewidth=0, facecolor="#0b1220", zorder=0))
    ax.add_patch(FancyBboxPatch((0, 0), 120, 14, boxstyle="round,pad=0,rounding_size=0", linewidth=0, facecolor="#111c33", zorder=1))
    # accent line
    ax.plot([8, 112], [46.2, 46.2], color="#3b82f6", linewidth=1.1, alpha=0.65, zorder=2)

    ax.text(8, 53.2, "Plan. Check. Verify. Repair.", fontsize=33, fontweight="bold", color="#f8fafc", ha="left", va="center", zorder=5)
    ax.text(8, 48.4, "A plan \u2192 preflight \u2192 verify \u2192 repair harness for physical-engineering tasks (PELE)", fontsize=14.5, color="#93c5fd", ha="left", va="center", zorder=5)

    # flow chips
    chips = [
        ("1  Worker", "plan + execute, one thread", "#1d4ed8"),
        ("2  Preflight", "deterministic checks, <=90 s", "#d97706"),
        ("3  Verify", "fresh, read-only, 1 per round", "#d97706"),
        ("4  Repair", "gaps -> worker -> re-check", "#059669"),
        ("5  Final gate", "summary + [verification] note", "#059669"),
    ]
    x0, w, gap = 8.0, 18.6, 2.2
    y = 28.5
    for i, (title, sub, col) in enumerate(chips):
        x = x0 + i * (w + gap)
        ax.add_patch(FancyBboxPatch((x, y), w, 10.5, boxstyle="round,pad=0,rounding_size=1.0", linewidth=1.3, edgecolor=col, facecolor="#101a2e", zorder=3))
        ax.add_patch(FancyBboxPatch((x, y + 8.6), w, 1.9, boxstyle="round,pad=0,rounding_size=1.0", linewidth=0, facecolor=col, zorder=4))
        ax.text(x + w / 2, y + 9.55, title, ha="center", va="center", fontsize=11.0, fontweight="bold", color="#f8fafc", zorder=6)
        ax.text(x + w / 2, y + 4.4, sub, ha="center", va="center", fontsize=8.1, color="#cbd5e1", zorder=6)
        if i < len(chips) - 1:
            ax.annotate("", xy=(x + w + gap - 0.35, y + 5.25), xytext=(x + w + 0.35, y + 5.25), arrowprops=dict(arrowstyle="-|>", color="#64748b", lw=1.5, mutation_scale=13), zorder=5)

    # headline slot / result teaser
    if headline:
        wrapped = textwrap.fill(headline, width=98)
        ax.text(8, 18.4, wrapped, fontsize=10.4, color="#e2e8f0", ha="left", va="top", zorder=5, linespacing=1.35)
    else:
        ax.text(8, 18.6, "Headline finding: [TODO: fill after the final dev run]", fontsize=11.0, color="#94a3b8", ha="left", va="center", style="italic", zorder=5)
        ax.text(8, 15.2, "Figure 1: architecture  \u00b7  Figure 2: score vs cost  \u00b7  Figure 3: failure breakdown on 29 dev tasks", fontsize=9.2, color="#94a3b8", ha="left", va="center", zorder=5)

    # footer (two lines so a 40-char SHA + model never runs off the 1200x630 canvas)
    ax.text(8, 8.2, "Google \u2014 Agent Harness on Physical-Engineering's Last Exam (PELE)  \u00b7  Stage 1 writeup", fontsize=8.4, color="#cbd5e1", ha="left", va="center", zorder=5)
    ax.text(112, 8.2, "evidence-first", fontsize=8.4, color="#64748b", ha="right", va="center", zorder=5)
    foot2: list[str] = []
    if target_model:
        foot2.append(f"target model: {target_model}")
    if repo_sha:
        foot2.append(f"repo @ {repo_sha}")
    if foot2:
        ax.text(8, 4.6, "  \u00b7  ".join(foot2), fontsize=7.8, color="#94a3b8", ha="left", va="center", zorder=5)

    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / "cover.png"
    fig.savefig(png, dpi=100, facecolor="#0b1220")
    plt.close(fig)
    return png


# --------------------------------------------------------------------------------------
# Self-check when matplotlib is missing
# --------------------------------------------------------------------------------------


def run_stdlib_selfcheck(args: argparse.Namespace) -> int:
    """Validate parsers and inputs without matplotlib; print install instructions."""
    print("")
    print("=" * 78)
    print("matplotlib is NOT available in this interpreter.")
    print(f"  python: {sys.executable} ({sys.version.split()[0]})")
    print(f"  import error: {MPL_IMPORT_ERROR}")
    print("-" * 78)
    print("Install options (pick one; none of these is run automatically):")
    print("  1) Use an interpreter on this machine that already has matplotlib:")
    print("       /usr/bin/python3 make_figures.py --runs-dir ... --out-dir figures")
    print("       /home/parshu/miniconda3/bin/python3 make_figures.py --runs-dir ... --out-dir figures")
    print("  2) Create a local venv inside pele-writeup (does not touch system Python):")
    print("       python3 -m venv .venv && .venv/bin/pip install matplotlib numpy")
    print("       .venv/bin/python make_figures.py --runs-dir ... --out-dir figures")
    print("  3) User-level install (modifies ~/.local; note it if you do it):")
    print("       python3 -m pip install --user matplotlib numpy")
    print("  4) Debian/Ubuntu: sudo apt-get install python3-matplotlib python3-numpy")
    print("=" * 78)
    print("Running pure-stdlib evidence checks (no figures written) ...")
    roots = _resolve_roots(args)
    index = _load_runs_index(_resolve_index_paths(args, roots))
    runs, errors = load_runs(roots, index, quiet=True)
    print(f"  runs found: {len(runs)} (errors: {len(errors)})")
    for r in runs:
        print(
            f"    - {r['run_id']}: model={r['model']} score={r['score_reported']:.3f} "
            f"dev29={r['dev_mean_29']:.3f} n={r['n_selected']}/{r['n_measured']} "
            f"tokens={r['total_tokens']} secs={r['agent_seconds']} partial={r['partial']}"
        )
    for e in errors:
        print(f"    ! {e}")
    fpath = _resolve_failures_path(args)
    data = load_failures(fpath, config_filter=args.config, quiet=True)
    print(f"  failures file: {fpath} (exists={data['exists']}, rows={len(data['rows'])}, models_with_data={data['models_with_data']}, total={data['total']})")
    if data["no_data_reason"]:
        print(f"    note: {data['no_data_reason']}")
    print("Evidence parsing OK. Re-run with a matplotlib-capable interpreter to write figures.")
    return 2


# --------------------------------------------------------------------------------------
# CLI & main
# --------------------------------------------------------------------------------------


def _resolve_roots(args: argparse.Namespace) -> list[Path]:
    roots: list[Path] = []
    if args.runs_dir:
        for p in args.runs_dir:
            roots.append(Path(p).expanduser())
    else:
        roots.append(DEFAULT_RUNS_DIR)
        roots.append(DEFAULT_EVIDENCE_DIR)
    if args.evidence_dir:
        for p in args.evidence_dir:
            roots.append(Path(p).expanduser())
    return roots


def _resolve_index_paths(args: argparse.Namespace, roots: Iterable[Path]) -> list[Path]:
    paths: list[Path] = []
    if args.runs_index:
        paths.append(Path(args.runs_index).expanduser())
    else:
        candidates = [
            SCRIPT_DIR / "evidence" / "runs_index.json",
            DEFAULT_EVIDENCE_DIR.parent / "runs_index.json",
            DEFAULT_RUNS_DIR / "runs_index.json",
        ]
        for root in roots:
            if root.is_dir():
                candidates.append(root / "runs_index.json")
                candidates.append(root.parent / "runs_index.json")
        seen: set[str] = set()
        for c in candidates:
            key = str(c.resolve()) if c.exists() else str(c)
            if key not in seen and c.is_file():
                seen.add(key)
                paths.append(c)
            elif key not in seen:
                seen.add(key)
                paths.append(c)  # keep missing paths out via is_file() in loader
    return paths


def _resolve_failures_path(args: argparse.Namespace) -> Path:
    if args.failures:
        return Path(args.failures).expanduser()
    for c in DEFAULT_FAILURES_CANDIDATES:
        if c.is_file():
            return c
    return DEFAULT_FAILURES_CANDIDATES[-1]


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Build the three PELE Stage-1 writeup figures (+ summary CSVs) from real run evidence.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Inputs (all optional", 1)[1] if "Inputs (all optional" in __doc__ else "",
    )
    ap.add_argument("--runs-dir", action="append", metavar="DIR_OR_FILE", help="PLE run root containing */results.json (repeatable). Default: %s plus %s" % (DEFAULT_RUNS_DIR, DEFAULT_EVIDENCE_DIR))
    ap.add_argument("--evidence-dir", action="append", metavar="DIR", help="extra run root (repeatable)")
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), metavar="DIR", help="output directory (default: %(default)s)")
    ap.add_argument("--failures", metavar="FILE", help="failure-label CSV/JSON (default search: evidence/failures.csv, failures.csv, evidence/failures.json, failures.template.csv)")
    ap.add_argument("--runs-index", metavar="FILE", help="runs_index.json (model aliases, per-run labels/configs, pricing)")
    ap.add_argument("--config", metavar="STR", help="only use failure rows whose config is blank or equals STR")
    ap.add_argument("--arch-spec", metavar="FILE", help="JSON architecture spec for Figure 1 (default: built-in ARCH_SPEC)")
    ap.add_argument("--target-model", default="google-cloud/<id>", metavar="STR", help="target model label drawn in Figure 1 (default: %(default)s)")
    ap.add_argument("--x-axis", choices=["both", "tokens", "wall", "cost"], default="both", help="Figure 2 x-axis (default: both = tokens + wall time)")
    ap.add_argument("--dpi", type=int, default=200, help="PNG dots per inch (default: %(default)s)")
    ap.add_argument("--no-svg", action="store_true", help="skip SVG output")
    ap.add_argument("--write-template", action="store_true", help="write failures.template.csv to --template-path and exit")
    ap.add_argument("--template-path", default=str(DEFAULT_TEMPLATE), metavar="FILE", help="where --write-template writes (default: %(default)s)")
    ap.add_argument("--cover", action="store_true", help="also render cover.png (1200x630)")
    ap.add_argument("--headline", default="", metavar="TEXT", help="headline text for cover.png (only with --cover; omit to show a [TODO] slot)")
    ap.add_argument("--repo-sha", default="", metavar="SHA", help="40-char repo commit to print on cover.png")
    ap.add_argument("--quiet", action="store_true", help="less stdout")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    if args.write_template:
        path = Path(args.template_path).expanduser()
        n = write_failure_template(path)
        print(f"wrote {path} ({n} rows: {len(DEV_TASKS_29)} tasks x {len(FAILURE_CATEGORIES)} categories)")
        return 0

    if not HAVE_MPL:
        return run_stdlib_selfcheck(args)

    out_dir = Path(args.out_dir).expanduser()
    roots = _resolve_roots(args)
    index = _load_runs_index(_resolve_index_paths(args, roots))
    runs, errors = load_runs(roots, index, quiet=args.quiet)
    failures_path = _resolve_failures_path(args)
    failures = load_failures(failures_path, config_filter=args.config, quiet=args.quiet)

    if not args.quiet:
        print(f"runs roots: {[str(r) for r in roots]}")
        print(f"runs found: {len(runs)}; errors: {len(errors)}")
        for r in runs:
            print(
                f"  - {r['run_id']}: model={r['model']} family={r['family']} "
                f"score={r['score_reported']:.3f} dev29={r['dev_mean_29']:.3f} "
                f"tasks={r['n_selected']} measured={r['n_measured']} partial={r['partial']} "
                f"tokens={r['total_tokens']} hours={r['wall_hours']}"
            )
        print(f"failures: {failures_path} (exists={failures['exists']}, rows={len(failures['rows'])}, total={failures['total']})")
        if failures["no_data_reason"]:
            print(f"  note: {failures['no_data_reason']}")

    # CSV outputs first (useful even if a figure fails)
    summary_csv = write_runs_summary(runs, out_dir)
    task_ids, models, matrix, _extra = failure_matrix(failures)
    fail_summary, fail_counts = write_failures_outputs(failures, task_ids, models, matrix, out_dir)

    spec = _load_arch_spec(Path(args.arch_spec).expanduser() if args.arch_spec else None, args.target_model)
    p1 = draw_architecture(spec, out_dir, dpi=args.dpi, svg=not args.no_svg)
    p2 = draw_score_vs_cost(runs, out_dir, x_axis=args.x_axis, runs_roots=roots, dpi=args.dpi, svg=not args.no_svg)
    p3 = draw_failure_breakdown(failures, out_dir, config_filter=args.config, dpi=args.dpi, svg=not args.no_svg)
    made = [p1, p2, p3]
    if args.cover:
        made.append(draw_cover(out_dir, headline=args.headline, repo_sha=args.repo_sha, target_model=args.target_model))
    if not args.quiet:
        print("wrote:")
        for p in made:
            print(f"  {p}")
        print("  " + str(summary_csv))
        print("  " + str(fail_summary))
        print("  " + str(fail_counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
