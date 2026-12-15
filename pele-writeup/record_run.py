#!/usr/bin/env python3
"""record_run.py — copy a PLE run into the writeup evidence folder, fill run metadata,
count model calls from the proxy log, and diff two runs for the ablation table.

Stdlib only (works with the default `python3`). See evidence-schema.md §2/§7.

Examples (from /home/parshu/projects/kaggle/pele-writeup):

  # record one run after it finishes
  python3 record_run.py record \\
      --run-dir /home/parshu/projects/kaggle/ple/runs/1217-A4-subq \\
      --config A4_full --model subq-savant-1.4-free --label A4 \\
      --budget-sec 3600 --verify on --max-fix-rounds 2 \\
      --commit <40-char-harness-sha> \\
      --proxy-log /tmp/opencode_proxy.log --proxy-start-line 101 --proxy-end-line 390 \\
      --wall-clock-sec 48900

  # compare baseline and full runs (prints delta + improved/regressed tasks)
  python3 record_run.py diff --a evidence/runs/1217-A0-subq --b evidence/runs/1217-A4-subq

  # index single-task host runs (workspace evidence/host-runs + evidence/host-grade)
  python3 record_run.py host-index

Notes:
- `record` copies ONLY results.json (and any existing run_meta.json) into
  evidence/runs/<run-id>/; raw runs (artifacts, trajectories, logs) stay in ple/runs/.
- `model_calls` from `--proxy-log`: counts proxy completion log lines between
  --proxy-start-line (exclusive) and --proxy-end-line (inclusive; default EOF):
      POST /v1/chat/completions -> ... upstream_model=<model>
  one line per non-stream or stream completion request, including non-200 passthroughs;
  retries are separate calls. If --model is omitted, all completion lines in the window are
  counted. Run one task/run at a time for exact attribution.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_EVIDENCE_RUNS = SCRIPT_DIR / "evidence" / "runs"
DEFAULT_INDEX = SCRIPT_DIR / "evidence" / "runs_index.json"
DEFAULT_PROXY_LOG = Path("/tmp/opencode_proxy.log")

ALIASES = {
    "openai-compatible/ple-worker": "subq-savant-1.4-free",
    "openai-compatible/ple-long": "subq-savant-1.4-free",
    "openai-compatible/ple-judge": "subq-savant-1.4-free",
    "openai-compatible/subq-savant-1.4-free": "subq-savant-1.4-free",
    "openai-compatible/iceman-contributor-free": "iceman-contributor-free",
    "openai-compatible/muse-ember-1.1-free": "muse-ember-1.1-free",
}
# Ablation mapping implemented in pele-harness/serve.py (DISABLE_* env switches).
ABLATION_PRESETS = {
    "A0": {"plan": False, "preflight": False, "verify": False, "repair": False},
    "A1": {"plan": True, "preflight": False, "verify": False, "repair": False},
    "A2": {"plan": True, "preflight": True, "verify": False, "repair": False},
    "A3": {"plan": True, "preflight": True, "verify": True, "repair": False},
    "A4": {"plan": True, "preflight": True, "verify": True, "repair": True},
}
ABLATION_CONFIG = {
    "A0": "A0_baseline",
    "A1": "A1_plan",
    "A2": "A2_preflight",
    "A3": "A3_verifier",
    "A4": "A4_full",
}
COMPLETION_RE = re.compile(
    r"POST /v1/chat/completions -> .*?upstream_model=([^\s]+)"
)
COMPLETION_ANY_RE = re.compile(r"POST /v1/chat/completions -> ")


def _read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    tmp.replace(path)


def canonical_model(name: str) -> str:
    name = (name or "").strip()
    if name in ALIASES:
        return ALIASES[name]
    if name.startswith("openai-compatible/"):
        tail = name.split("/", 1)[1]
        return ALIASES.get(tail, tail)
    return name


def count_model_calls(
    log_path: Path,
    start_line: int | None,
    end_line: int | None,
    model: str | None,
) -> tuple[int, int, int, int]:
    """Return (calls, lines_start, lines_end, total_completion_lines_in_window)."""
    if not log_path.is_file():
        raise FileNotFoundError(str(log_path))
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    lo = max(0, (start_line or 0))  # lines before this index are excluded (1-based start line)
    hi = len(lines) if end_line is None else min(len(lines), end_line)
    wanted = canonical_model(model) if model else None
    calls = 0
    any_calls = 0
    for line in lines[lo:hi]:
        if not COMPLETION_ANY_RE.search(line):
            continue
        any_calls += 1
        m = COMPLETION_RE.search(line)
        if m is None:
            continue
        if wanted is None or m.group(1) == wanted:
            calls += 1
    return calls, lo + 1, hi, any_calls


def load_results(run_dir: Path) -> dict[str, Any]:
    """Load results.json from a run dir or an evidence copy (or a results.json path)."""
    run_dir = Path(run_dir)
    if run_dir.is_file():
        return _read_json(run_dir)
    path = run_dir / "results.json"
    if not path.is_file():
        raise FileNotFoundError(f"no results.json in {run_dir}")
    return _read_json(path)


def _task_scores(results: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in results.get("tasks") or []:
        if isinstance(row, dict) and row.get("id"):
            try:
                out[str(row["id"])] = float(row.get("score") or 0.0)
            except (TypeError, ValueError):
                out[str(row["id"])] = 0.0
    return out


def cmd_record(args: argparse.Namespace) -> int:
    raw = Path(args.run_dir).expanduser().resolve()
    results = load_results(raw)
    if raw.is_file():
        src_results = raw if raw.name == "results.json" else raw.parent / "results.json"
        run_dir = raw.parent
    else:
        src_results = raw / "results.json"
        run_dir = raw
    if not src_results.is_file():
        raise SystemExit(f"not a run dir with results.json: {raw}")
    run_id = args.run_id or run_dir.name
    evidence_dir = Path(args.evidence_dir).expanduser().resolve()
    dest = evidence_dir / run_id
    dest.mkdir(parents=True, exist_ok=True)

    shutil.copy2(src_results, dest / "results.json")

    meta: dict[str, Any] = {}
    for candidate in (dest / "run_meta.json", run_dir / "run_meta.json"):
        if candidate.is_file():
            try:
                loaded = _read_json(candidate)
                if isinstance(loaded, dict):
                    meta.update(loaded)
            except Exception as exc:  # noqa: BLE001
                print(f"warning: could not read {candidate}: {exc}", file=sys.stderr)

    tasks = results.get("tasks") or []
    n_selected = len(tasks)
    n_measured = sum(1 for t in tasks if isinstance(t, dict) and t.get("measured"))
    try:
        score = float(results.get("score") or 0.0)
    except (TypeError, ValueError):
        score = 0.0
    meta.update(
        {
            "run_id": run_id,
            "label": args.label or meta.get("label") or "",
            "config": args.config or meta.get("config") or "",
            "model": canonical_model(args.model) if args.model else meta.get("model") or canonical_model(str(results.get("model") or "")),
            "model_raw": str(results.get("model") or ""),
            "commit": args.commit or meta.get("commit") or "",
            "date": str(results.get("date") or meta.get("date") or ""),
            "judge_model": str(results.get("judge_model") or meta.get("judge_model") or ""),
            "results_path": str(dest / "results.json"),
            "n_selected": n_selected,
            "n_measured": n_measured,
            "score_reported": round(score, 6),
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
    )
    if args.budget_sec is not None or args.max_turns is not None or args.verify is not None or args.max_fix_rounds is not None or args.verify_fanout is not None:
        budget = dict(meta.get("budget") or {})
        if args.budget_sec is not None:
            budget["task_budget_sec"] = args.budget_sec
        if args.max_turns is not None:
            budget["max_turns"] = args.max_turns
        if args.verify is not None:
            budget["verify"] = args.verify
        if args.verify_fanout is not None:
            budget["verify_fanout"] = args.verify_fanout
        if args.max_fix_rounds is not None:
            budget["max_fix_rounds"] = args.max_fix_rounds
        meta["budget"] = budget
    if args.cost_usd is not None:
        meta["cost_usd"] = args.cost_usd
        meta["cost_basis"] = args.cost_basis or "manual (--cost-usd)"
    if args.wall_clock_sec is not None:
        meta["wall_clock_sec"] = args.wall_clock_sec
    if args.tool_calls is not None:
        meta["tool_calls"] = args.tool_calls
    if args.family:
        meta["family"] = args.family
    if args.ablation:
        preset = args.ablation.upper()
        if preset not in ABLATION_PRESETS:
            raise SystemExit(f"unknown --ablation {args.ablation!r}; use A0..A4")
        flags = ABLATION_PRESETS[preset]
        meta["ablation"] = {"preset": preset, **flags}
        meta["disabled"] = [name for name in ("plan", "preflight", "verify", "repair") if not flags[name]]
        if not meta.get("config"):
            meta["config"] = ABLATION_CONFIG[preset]
            if args.family is None and not meta.get("family"):
                meta["family"] = "baseline" if preset == "A0" else ("full" if preset == "A4" else "ablation")
        if not meta.get("label"):
            meta["label"] = preset
    if args.notes:
        meta["notes"] = args.notes
    if args.trials is not None:
        meta["trials"] = args.trials

    model_calls = args.model_calls
    model = meta.get("model") or ""
    proxy_slice = None
    if args.proxy_log:
        log_path = Path(args.proxy_log).expanduser()
        calls, lo, hi, any_calls = count_model_calls(
            log_path, args.proxy_start_line, args.proxy_end_line, model or None
        )
        model_calls = calls
        proxy_slice = {
            "log": str(log_path),
            "lines": f"{lo}-{hi}",
            "completion_lines_in_window": any_calls,
            "matched_model": canonical_model(model) if model else "",
            "definition": "POST /v1/chat/completions -> lines in window (incl. retries / non-200)",
        }
    if model_calls is not None:
        meta["model_calls"] = model_calls
    if proxy_slice is not None:
        paths = dict(meta.get("evidence_paths") or {})
        paths["raw_run_dir"] = str(run_dir)
        paths["proxy_log_slice"] = proxy_slice
        meta["evidence_paths"] = paths
    elif "evidence_paths" not in meta:
        meta["evidence_paths"] = {"raw_run_dir": str(run_dir)}

    _write_json(dest / "run_meta.json", meta)

    # Merge into the central index.
    index_path = Path(args.index).expanduser() if args.index else DEFAULT_INDEX
    index: dict[str, Any] = {"models": dict(ALIASES), "pricing": {}, "runs": {}}
    if index_path.is_file():
        try:
            loaded = _read_json(index_path)
            if isinstance(loaded, dict):
                index.update({k: v for k, v in loaded.items() if k != "runs"})
                if isinstance(loaded.get("runs"), dict):
                    index["runs"] = dict(loaded["runs"])
        except Exception as exc:  # noqa: BLE001
            print(f"warning: could not read {index_path}: {exc}", file=sys.stderr)
    slim = {
        "label": meta.get("label", ""),
        "config": meta.get("config", ""),
        "model": meta.get("model", ""),
        "model_calls": meta.get("model_calls"),
        "tool_calls": meta.get("tool_calls"),
        "budget": meta.get("budget", {}),
        "cost_usd": meta.get("cost_usd"),
        "commit": meta.get("commit", ""),
        "notes": meta.get("notes", ""),
    }
    if "family" in meta:
        slim["family"] = meta["family"]
    index["runs"][run_id] = slim
    index["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _write_json(index_path, index)

    print(f"recorded {run_id}")
    print(f"  evidence: {dest}")
    print(f"  config:   {meta.get('config') or '(unset)'}   model: {meta.get('model') or '(unset)'}")
    print(f"  score:    {score:.4f} over {n_selected} tasks ({n_measured} measured)")
    if meta.get("model_calls") is not None:
        print(f"  calls:    {meta['model_calls']} model completion calls")
    print(f"  index:    {index_path}")
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    a, b = Path(args.a).expanduser(), Path(args.b).expanduser()
    ra, rb = load_results(a), load_results(b)
    sa, sb = _task_scores(ra), _task_scores(rb)
    common = sorted(set(sa) & set(sb))
    if not common:
        raise SystemExit("the two runs share no task ids")
    mean_a = sum(sa[t] for t in common) / len(common)
    mean_b = sum(sb[t] for t in common) / len(common)
    delta = mean_b - mean_a
    improved = [t for t in common if sb[t] > sa[t] + 1e-9]
    regressed = [t for t in common if sb[t] < sa[t] - 1e-9]
    unchanged = [t for t in common if abs(sb[t] - sa[t]) <= 1e-9]
    # For full-29 runs also report the official dev mean (sum/29).
    dev_a = sum(sa[t] for t in sa) / 29.0
    dev_b = sum(sb[t] for t in sb) / 29.0
    full = len(sa) == 29 and len(sb) == 29

    def label(results: dict[str, Any], path: Path) -> str:
        d = path if path.is_dir() else path.parent
        meta_path = d / "run_meta.json"
        if meta_path.is_file():
            try:
                m = _read_json(meta_path)
                if isinstance(m, dict):
                    return str(m.get("label") or m.get("config") or d.name)
            except Exception:  # noqa: BLE001
                pass
        return d.name

    la, lb = label(ra, a), label(rb, b)
    print(f"A = {la}   B = {lb}")
    print(f"common tasks: {len(common)}" + ("  (full 29-task set)" if full else "  (subset — NOT a 29-task dev mean)"))
    print(f"mean over common tasks: {mean_a:.4f} -> {mean_b:.4f}   delta {delta:+.4f}")
    print(f"dev mean (sum/29):      {dev_a:.4f} -> {dev_b:.4f}   delta {dev_b - dev_a:+.4f}")
    print(f"tasks: improved {len(improved)} / unchanged {len(unchanged)} / regressed {len(regressed)}")
    if improved:
        print("  improved: " + ", ".join(f"{t} ({sa[t]:.2f}->{sb[t]:.2f})" for t in improved))
    if regressed:
        print("  regressed: " + ", ".join(f"{t} ({sa[t]:.2f}->{sb[t]:.2f})" for t in regressed))
    if args.json:
        print(json.dumps({"a": la, "b": lb, "common": len(common), "mean_a": mean_a, "mean_b": mean_b,
                          "delta": delta, "dev_mean_a": dev_a, "dev_mean_b": dev_b,
                          "improved": improved, "unchanged": unchanged, "regressed": regressed}, indent=2))
    print("\nmarkdown (fill tokens/wall/cost from runs_summary.csv):")
    print(f"| {lb} | {mean_b:.3f} | {delta:+.3f} | {len(improved)}/{len(unchanged)}/{len(regressed)} | [TODO] | [TODO] | [TODO] |")
    return 0


GRADE_CANDIDATES = ("summary.json", "grade.json", "result.json")


def _first_number(d: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for k in keys:
        v = d.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


def _extract_grade(path: Path) -> dict[str, Any] | None:
    """Flexible grade reader: accepts host_grade summary.json or a simple grade JSON."""
    if not path.is_file():
        return None
    try:
        g = _read_json(path)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(g, dict):
        return None
    rewards = g.get("rewards") if isinstance(g.get("rewards"), dict) else {}
    score = _first_number(rewards, ("official_reward_txt", "combined_score", "grader_reward_delivered"))
    if score is None:
        score = _first_number(g, ("score", "reward", "official_reward"))
    out: dict[str, Any] = {
        "grade_file": str(path),
        "score": score,
        "classification": g.get("classification") or g.get("verdict"),
        "clean_pipeline": g.get("clean_pipeline"),
        "flags": g.get("flags"),
        "rewards": rewards or None,
    }
    return out


def cmd_host_index(args: argparse.Namespace) -> int:
    """Scan host-run result.json files (+ optional host_grade summaries) into one index."""
    runs_dir = Path(args.host_runs_dir).expanduser().resolve()
    grade_dir = Path(args.host_grade_dir).expanduser().resolve() if args.host_grade_dir else None
    out_path = Path(args.out).expanduser().resolve()
    entries: list[dict[str, Any]] = []
    for res_path in sorted(runs_dir.glob("*/result.json")):
        try:
            d = _read_json(res_path)
        except Exception as exc:  # noqa: BLE001
            print(f"warning: unreadable {res_path}: {exc}", file=sys.stderr)
            continue
        if not isinstance(d, dict):
            continue
        run_id = res_path.parent.name
        usage = d.get("usage") if isinstance(d.get("usage"), dict) else {}
        elapsed = d.get("elapsed") if isinstance(d.get("elapsed"), dict) else {}
        outcome = d.get("outcome") if isinstance(d.get("outcome"), dict) else {}
        harness = d.get("harness") if isinstance(d.get("harness"), dict) else {}
        events = d.get("harness_events") if isinstance(d.get("harness_events"), list) else []
        ablation = None
        verifier_rounds: list[str] = []
        preflight_lines: list[str] = []
        for ev in events:
            txt = str(ev)
            if isinstance(ev, dict):
                txt = str(ev.get("text") or ev.get("message") or ev)
            m = re.search(r"ablation:\s*(plan=\w+\s+preflight=\w+\s+verify=\w+\s+repair=\w+)", txt)
            if m:
                ablation = m.group(1)
            for m in re.finditer(r"round\s+(\d+):\s*verifier\s+([^;\n]+)", txt):
                verifier_rounds.append(f"round {m.group(1)}: {m.group(2).strip()}")
            if txt.startswith("preflight:"):
                preflight_lines.append(txt)
        final_msg = str(d.get("final_message") or "")
        if not verifier_rounds:
            for m in re.finditer(r"round\s+(\d+):\s*verifier\s+([^;\n]+)", final_msg):
                verifier_rounds.append(f"round {m.group(1)}: {m.group(2).strip()}")
        entries.append(
            {
                "run_id": run_id,
                "task_id": d.get("task"),
                "model": d.get("model"),
                "verifier_model": d.get("verifier_model"),
                "budget_sec": d.get("budget_sec"),
                "started_at": d.get("started_at"),
                "outcome": outcome.get("frame"),
                "finished_before_deadline": outcome.get("finished_before_deadline"),
                "task_sec": elapsed.get("task_sec"),
                "total_sec": elapsed.get("total_sec"),
                "prompt_tokens": usage.get("input_tokens"),
                "completion_tokens": usage.get("output_tokens"),
                "total_tokens": usage.get("total_tokens"),
                "model_calls": usage.get("calls"),
                "requests_total": (d.get("requests") or {}).get("total") if isinstance(d.get("requests"), dict) else None,
                "tool_calls": (d.get("tool_calls") or {}).get("total") if isinstance(d.get("tool_calls"), dict) else None,
                "deliverable_complete": d.get("deliverable_complete"),
                "missing_members": (d.get("submission_zip") or {}).get("missing") if isinstance(d.get("submission_zip"), dict) else None,
                "ablation": ablation,
                "verifier_rounds": verifier_rounds,
                "preflight": preflight_lines,
                "serve_py_sha256": harness.get("sha_before"),
                "harness_git_head": (harness.get("git") or {}).get("head") if isinstance(harness.get("git"), dict) else None,
                "final_message": final_msg,
                "raw_result": str(res_path),
                "grade": None,
                "notes": "",
            }
        )
        if grade_dir is not None:
            for name in GRADE_CANDIDATES:
                g = _extract_grade(grade_dir / run_id / name)
                if g is None:
                    g = _extract_grade(grade_dir / f"{run_id}.json")
                if g is not None:
                    entries[-1]["grade"] = g
                    break
    # Orphan grade dirs (graded submission without a host-run result): only when explicitly asked.
    if grade_dir is not None and args.include_graded_only:
        known = {e["run_id"] for e in entries}
        for sub in sorted(grade_dir.glob("*/summary.json")):
            if sub.parent.name in known:
                continue
            if sub.parent.name.startswith(("fixtures", "synthetic")):
                continue  # host_grade self-test fixtures, not task evidence
            g = _extract_grade(sub)
            if g is None:
                continue
            try:
                raw = _read_json(sub)
            except Exception:  # noqa: BLE001
                continue
            entries.append(
                {
                    "run_id": sub.parent.name,
                    "task_id": raw.get("task") if isinstance(raw, dict) else None,
                    "model": args.model or "",
                    "budget_sec": None,
                    "outcome": "graded-only",
                    "grade": g,
                    "raw_result": None,
                    "notes": "no host-run result.json found; graded via host_grade",
                }
            )
    index = {
        "schema": "pele-writeup/host_runs_index/v1",
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host_runs_dir": str(runs_dir),
        "host_grade_dir": str(grade_dir) if grade_dir else "",
        "runs": entries,
        "notes": (
            "Single-task host runs (tools/real_task_runner.py, no Docker); these are NOT 29-task dev "
            "means and are not plotted in Figure 2. They feed failure triage, Table 3 examples, and the "
            "§6 walkthrough. Full eval/run.py runs go through record_run.py record -> evidence/runs/."
        ),
    }
    _write_json(out_path, index)
    print(f"host runs indexed: {len(entries)} -> {out_path}")
    for e in entries:
        g = e.get("grade") or {}
        print(
            f"  {e['run_id']:52s} task={str(e.get('task_id')):24s} model={str(e.get('model')):26s} "
            f"budget={e.get('budget_sec')} outcome={e.get('outcome')} "
            f"tok={e.get('prompt_tokens')}/{e.get('completion_tokens')} calls={e.get('model_calls')} "
            f"score={g.get('score')} deliverable={e.get('deliverable_complete')}"
        )
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    evidence_dir = Path(args.evidence_dir).expanduser()
    for d in sorted(evidence_dir.glob("*/run_meta.json")):
        try:
            m = _read_json(d)
        except Exception:  # noqa: BLE001
            continue
        print(
            f"{d.parent.name:32s} config={m.get('config') or '-':18s} model={m.get('model') or '-':26s} "
            f"calls={m.get('model_calls')} score={m.get('score_reported')}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Record PLE runs into writeup evidence and diff two runs.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("record", help="copy results.json + write run_meta.json + update runs_index.json")
    r.add_argument("--run-dir", required=True, help="PLE run dir (or results.json) under ple/runs/ or elsewhere")
    r.add_argument("--run-id", help="run id (default: run dir name)")
    r.add_argument("--evidence-dir", default=str(DEFAULT_EVIDENCE_RUNS), metavar="RUNS_DIR", help="directory that holds <run-id>/ folders (default: %(default)s, i.e. evidence/runs)")
    r.add_argument("--index", help="runs_index.json path (default: evidence/runs_index.json)")
    r.add_argument("--config", help="canonical config key, e.g. A4_full (see evidence-schema.md §4)")
    r.add_argument("--label", help="short Figure-2 label, e.g. A4 or 'iceman A4'")
    r.add_argument("--model", help="canonical model, e.g. subq-savant-1.4-free")
    r.add_argument("--family", help="baseline|ablation|full|budget|cross|other (optional; inferred from config)")
    r.add_argument("--ablation", choices=["A0", "A1", "A2", "A3", "A4"], help="DISABLE_* preset used: A0 none of plan/preflight/verify/repair; A1 plan; A2 +preflight; A3 +verify; A4 full")
    r.add_argument("--commit", help="40-char harness git SHA")
    r.add_argument("--budget-sec", type=float, help="TASK_BUDGET_SEC used for this run")
    r.add_argument("--max-turns", type=int, help="max turns / step cap, if the harness has one")
    r.add_argument("--verify", choices=["on", "off"], help="verify on/off")
    r.add_argument("--verify-fanout", type=int, help="number of parallel verifiers")
    r.add_argument("--max-fix-rounds", type=int, help="MAX_FIX_ROUNDS used")
    r.add_argument("--trials", type=int, help="eval trials value (1 locally)")
    r.add_argument("--model-calls", type=int, help="manual model completion call count (overrides proxy count)")
    r.add_argument("--tool-calls", type=int, help="optional trajectory tool-step count")
    r.add_argument("--cost-usd", type=float, help="cost in USD (0 for free-tier runs)")
    r.add_argument("--cost-basis", help="how cost was obtained")
    r.add_argument("--wall-clock-sec", type=float, help="actual elapsed run wall time")
    r.add_argument("--notes", help="free-text note")
    r.add_argument("--proxy-log", help="proxy log to count model calls from (default: none)")
    r.add_argument("--proxy-start-line", type=int, help="1-based line count before the run (wc -l before launch)")
    r.add_argument("--proxy-end-line", type=int, help="1-based line count after the run (default: EOF)")
    r.set_defaults(func=cmd_record)

    d = sub.add_parser("diff", help="per-task score diff between two runs (Table 2)")
    d.add_argument("--a", required=True, help="baseline run dir or evidence copy")
    d.add_argument("--b", required=True, help="candidate run dir or evidence copy")
    d.add_argument("--json", action="store_true", help="also print a JSON summary")
    d.set_defaults(func=cmd_diff)

    ls = sub.add_parser("list", help="list recorded evidence runs")
    ls.add_argument("--evidence-dir", default=str(DEFAULT_EVIDENCE_RUNS))
    ls.set_defaults(func=cmd_list)

    hi = sub.add_parser("host-index", help="index single-task host runs (+ host_grade outputs) into evidence/host_runs_index.json")
    hi.add_argument("--host-runs-dir", default=str(SCRIPT_DIR.parent / "evidence" / "host-runs"), metavar="DIR",
                    help="workspace evidence/host-runs (default: %(default)s)")
    hi.add_argument("--host-grade-dir", default=str(SCRIPT_DIR.parent / "evidence" / "host-grade"), metavar="DIR",
                    help="workspace evidence/host-grade (default: %(default)s)")
    hi.add_argument("--out", default=str(SCRIPT_DIR / "evidence" / "host_runs_index.json"), metavar="FILE",
                    help="output index (default: %(default)s)")
    hi.add_argument("--model", default="", help="model label for graded-only entries without a host-run result")
    hi.add_argument("--include-graded-only", action="store_true", help="also index grade summaries that have no host-run result (skips fixtures/synthetic)")
    hi.set_defaults(func=cmd_host_index)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
