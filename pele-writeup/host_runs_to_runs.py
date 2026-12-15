#!/usr/bin/env python3
"""Wrap single-task host runs (evidence/host-runs/*) as PLE-style evidence/runs for figures/CSVs.

Reads each host run's result.json, joins host-grade summary.json when present, and writes
evidence/runs/<run-id>/{results.json,run_meta.json} plus runs_index.json entries.
Host runs without a submission have score 0.0 (no-submission path validated as 0.0).
"""
from __future__ import annotations
import json, os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WS = ROOT.parent
HOST = WS / "evidence" / "host-runs"
GRADE = WS / "evidence" / "host-grade"
RUNS = ROOT / "evidence" / "runs"
INDEX = ROOT / "evidence" / "runs_index.json"

# run-dir-name: (run_id, config, label, family, ablation preset, grade-dir-name or None)
SPEC = {
    "roof-deck-design-iceman-budget1800-A0": ("host-roof-v1-A0", "A0_baseline_v1", "v1 A0 1800s", "baseline", "A0", None),
    "roof-deck-design-iceman-budget1800-A1": ("host-roof-v1-A1", "A1_ablation_v1", "v1 A1 1800s", "ablation", "A1", "roof-deck-design-iceman-budget1800-A1"),
    "roof-deck-design-iceman-budget1800-A2": ("host-roof-v1-A2", "A2_ablation_v1", "v1 A2 1800s", "ablation", "A2", None),
    "roof-deck-design-iceman-budget1800-A3": ("host-roof-v1-A3", "A3_ablation_v1", "v1 A3 1800s", "ablation", "A3", None),
    "roof-deck-design-iceman-budget1800-fixed": ("host-roof-v1-A4", "A4_full_v1", "v1 A4 1800s", "full", "A4", "roof-deck-design-iceman-budget1800-fixed"),
    "roof-deck-design-iceman-budget1800-v2": ("host-roof-v2-1800", "A4_full_v2_b1800", "roof v2 1800s", "budget", "A4", "roof-deck-design-iceman-budget1800-v2"),
    "roof-deck-design-iceman-budget2400-v2-A0": ("host-roof-A0", "A0_baseline", "A0 2400s", "baseline", "A0", None),
    "roof-deck-design-iceman-budget2400-v2-A1": ("host-roof-A1", "A1_ablation", "A1 2400s", "ablation", "A1", None),
    "roof-deck-design-iceman-budget2400-v2-A2": ("host-roof-A2", "A2_ablation", "A2 2400s", "ablation", "A2", None),
    "roof-deck-design-iceman-budget2400-v2-A3": ("host-roof-A3", "A3_ablation", "A3 2400s", "ablation", "A3", None),
    "roof-deck-design-iceman-budget2400-v2-A4": ("host-roof-A4", "A4_full", "A4 2400s", "full", "A4", "roof-deck-design-iceman-budget2400-v2-A4"),
    "wind-diaphragm-shear-iceman-budget240-20261215-2001": ("host-wind-240", "B1_budget240", "wind 240s", "budget", "A4", None),
    "wind-diaphragm-shear-iceman-budget1500-20261215-200452": ("host-wind-1500", "B2_budget1500", "wind 1500s", "budget", "A4", None),
    "wind-diaphragm-shear-iceman-budget1800-v2": ("host-wind-v2-1800", "A4_full_v2_b1800", "wind v2 1800s", "budget", "A4", None),
    "wind-diaphragm-shear-subq-budget900": ("host-wind-subq-900", "X_subq_900", "subq 900s", "cross", "A4", None),
    "roof-deck-design-subq-budget2400-A4": ("host-roof-subq-2400", "X_subq_2400", "subq roof 2400s", "cross", "A4", "roof-deck-design-subq-budget2400-A4"),
    "wind-diaphragm-shear-subq-budget2400": ("host-wind-subq-2400", "X_subq_2400", "subq wind 2400s", "cross", "A4", None),
}
ABL = {
    "A0": {"plan": False, "preflight": False, "verify": False, "repair": False},
    "A1": {"plan": True, "preflight": False, "verify": False, "repair": False},
    "A2": {"plan": True, "preflight": True, "verify": False, "repair": False},
    "A3": {"plan": True, "preflight": True, "verify": True, "repair": False},
    "A4": {"plan": True, "preflight": True, "verify": True, "repair": True},
}

def main() -> None:
    RUNS.mkdir(parents=True, exist_ok=True)
    idx = {"models": {}, "runs": {}, "pricing": {}, "updated_at": ""}
    if INDEX.is_file():
        try:
            idx.update(json.loads(INDEX.read_text()))
        except Exception:
            pass
    for d in sorted(HOST.iterdir()):
        if not d.is_dir() or d.name not in SPEC:
            continue
        spec = SPEC[d.name]
        run_id, config, label, family, preset, grade_name = spec
        res_p = d / "result.json"
        if not res_p.is_file():
            continue
        res = json.loads(res_p.read_text())
        u = res.get("usage") or {}
        el = res.get("elapsed") or {}
        score = 0.0
        gpath = None
        if grade_name and (GRADE / grade_name / "summary.json").is_file():
            g = json.loads((GRADE / grade_name / "summary.json").read_text())
            score = float(g["rewards"]["official_reward_txt"])
            gpath = str(GRADE / grade_name / "summary.json")
        raw_model = "openai-compatible/" + str(res.get("model") or "")
        tasks = [{
            "id": res.get("task"),
            "score": score,
            "reward": score,
            "measured": True,
            "status": "ok",
            "kind": "ok",
            "seconds": el.get("task_sec"),
            "tokens": {"input": u.get("input_tokens"), "output": u.get("output_tokens"), "cache": u.get("cache_read_tokens")},
        }]
        out = RUNS / run_id
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(json.dumps({
            "submission": "pele-harness", "model": raw_model, "score": score, "complete": True,
            "unmeasured": [], "judge_model": "ple-judge", "date": res.get("started_at"),
            "submission_dir": str(WS / "pele-harness"), "model_base_url": "http://localhost:4010/v1",
            "source": "host-run (bwrap); see evidence/host-runs/" + d.name, "tasks": tasks,
        }, indent=1))
        (out / "run_meta.json").write_text(json.dumps({
            "run_id": run_id, "label": label, "config": config, "family": family,
            "model": res.get("model"), "model_raw": raw_model,
            "date": res.get("started_at"), "judge_model": "ple-judge",
            "results_path": str(out / "results.json"), "n_selected": 1, "n_measured": 1,
            "score_reported": score, "recorded_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "budget": {"task_budget_sec": res.get("budget_sec")},
            "ablation": {"preset": preset, **ABL[preset]},
            "disabled": [k for k, v in ABL[preset].items() if not v],
            "evidence_paths": {"raw_host_run_dir": str(d), "host_grade_summary": gpath},
            "notes_end": "host-run (bwrap) wrapped as PLE-style results for figures",
        }, indent=1))
        idx.setdefault("runs", {})[run_id] = {
            "label": label, "config": config, "family": family, "model": res.get("model"),
            "model_calls": u.get("calls"), "tool_calls": (res.get("requests") or {}).get("total"),
            "budget": {"task_budget_sec": res.get("budget_sec")},
            "notes": "host run (bwrap); score from host-grade or 0.0 (no submission)",
        }
        print(f"{run_id}: {res.get('task')} score={score} task_sec={el.get('task_sec'):.0f} calls={u.get('calls')} tokens={u.get('total_tokens')}")
    # keep runs from record_run (PLE runs): merge existing entries
    old = {}
    if INDEX.is_file():
        try:
            old = json.loads(INDEX.read_text()).get("runs", {})
        except Exception:
            old = {}
    merged = dict(old)
    merged.update(idx.get("runs", {}))
    idx["runs"] = merged
    idx["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    INDEX.write_text(json.dumps(idx, indent=1) + "\n")
    print("index:", INDEX)

if __name__ == "__main__":
    main()
