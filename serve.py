# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Plan-work-verify harness for any OpenAI-compatible model endpoint.

Each task runs: the worker captures a structured plan via `record_plan` and
executes the task; a deterministic preflight checker validates the deliverables
inside the task container; a fresh, read-only verifier inspects the files (and
app state) and reports PASS or numbered gaps; the worker repairs the gaps; and
at most two repair rounds run, each followed by fresh verification. The final
message is the worker's latest summary plus a short verification note.

The worker gets `bash`, `read_file`, `write_file`, `edit_file`, `record_plan`
and the task's MCP tools. Verifiers get only `bash`, `read_file` and read-only
app tools; they never share the worker's conversation. The model is reached
through `MODEL_BASE_URL`, `MODEL_API_KEY` and `MODEL_NAME` (Chat Completions,
or the Responses API for OpenAI's GPT-6 models).

Optional environment variables: `MAX_OUTPUT_TOKENS` (default `32000`),
`COMPACT_AT_TOKENS` (default `150000`), `CONTEXT_WINDOW` (context window in
tokens, seeded before any context-full 400), `REASONING_EFFORT`,
`TASK_BUDGET_SEC` (default `3600`, capped by the session's own remaining time)
and `VERIFIER_MODEL` (honored only when `MODEL_API` starts with
`openai-compatible/`, for local development).
"""

from __future__ import annotations

import asyncio
import json
import os
import posixpath
import re
import sys
import time
import traceback
import types
from typing import Any, Mapping

import openai
import taskbridge

MODEL = os.environ.get("MODEL_NAME", "")
MODEL_API = os.environ.get("MODEL_API", "")
# The model's highest reasoning level: max for Claude, GLM, GPT-6 and
# DeepSeek-V4, high for the others (Gemini refuses max). REASONING_EFFORT
# overrides it for every role.
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")


def effort_for(model: str) -> str:
  """Returns the reasoning effort to send for `model`."""
  return os.environ.get("REASONING_EFFORT") or (
      "max" if any(m in (model or "").lower() for m in MAX_EFFORT_MODELS)
      else "high"
  )


EFFORT = effort_for(MODEL)
# OpenAI's GPT-6 models only support function tools combined with
# reasoning_effort on the Responses API. Other models also switch to
# /v1/responses if /v1/chat/completions returns a 400 directing them there.
RESPONSES_MODELS = ("gpt-6",)
RESPONSES_ONLY = re.compile(
    r"/v1/responses|not supported.{0,80} in /v1/chat/completions"
)
# Claude reuses a cached prompt prefix only where a request marks one
# (marked()); other models cache on their own.
CACHE_MARK = "claude" in MODEL.lower()
COMPACT_AT_TOKENS = int(os.environ.get("COMPACT_AT_TOKENS", "150000"))
TOOL_RESULT_CHARS = 30_000
# MCP tools are offered as functions up to this many characters of JSON in all
DIRECT_MCP_CHARS = 40_000
# functions one request may offer (OpenAI's limit), the built-in four included
MAX_TOOLS = 128
KEEP_RECENT_RESULTS = 12
FINISH_MARGIN_SEC = 180
RETRY_WAITS = (5, 15, 30, 60, 120)

# --- Effective budget and phase thresholds ---------------------------------
# TASK_BUDGET_SEC is the task's target budget. The effective budget B is
# min(TASK_BUDGET_SEC, max(30, session_left - 30)) when the session is timed,
# so every phase ends before the evaluator's own deadline. Phase thresholds
# below are "seconds remaining" on the effective clock (see Budget).
TASK_BUDGET_SEC = float(os.environ.get("TASK_BUDGET_SEC", "3600") or 3600)

# --- Ablation switches ------------------------------------------------------
# The harness defaults to the full pipeline. For the write-up's ablation table
# each stage can be turned off with an env var (read at import, like
# TASK_BUDGET_SEC): DISABLE_PLAN=1, DISABLE_PREFLIGHT=1, DISABLE_VERIFY=1,
# DISABLE_REPAIR=1. Any truthy-looking value ("1", "true", "yes", "on") turns
# that stage off; unset, "0" or "false" leaves it on. The active switches are
# logged at task start as "ablation: plan=on preflight=on verify=on repair=on"
# so evidence JSON (frames/logs) records the configuration.
#   A0 = all four off (worker loop + budget only)
#   A1 = plan only; A2 = plan+preflight; A3 = plan+preflight+verify;
#   A4 = full pipeline (the default).
ABLATION_SWITCHES = ("plan", "preflight", "verify", "repair")
_ABLATION_TRUTHY = ("1", "true", "yes", "on")


def parse_ablation(env: Mapping[str, str] | None = None) -> dict[str, bool]:
  """Returns the four feature switches parsed from DISABLE_<STAGE> env vars.

  Args:
    env: Environment mapping; defaults to `os.environ`.

  Returns:
    `{"plan": bool, "preflight": bool, "verify": bool, "repair": bool}`; True
    means the stage is enabled. `DISABLE_PLAN=1` (or `true`/`yes`/`on`)
    disables plan, and so on. Any other value (including unset, `0`,
    `false`) leaves the stage enabled.
  """
  source = os.environ if env is None else env
  flags: dict[str, bool] = {}
  for name in ABLATION_SWITCHES:
    raw = str(source.get(f"DISABLE_{name.upper()}", "") or "").strip().lower()
    flags[name] = raw not in _ABLATION_TRUTHY
  return flags


def ablation_summary(flags: Mapping[str, bool] | None = None) -> str:
  """Formats the active switches as `ablation: plan=on preflight=on ...`."""
  active = parse_ablation() if flags is None else flags
  return "ablation: " + " ".join(
      f"{name}={'on' if active.get(name, True) else 'off'}"
      for name in ABLATION_SWITCHES
  )


# Read at import, like TASK_BUDGET_SEC. Set the DISABLE_* variables in the
# harness environment before launch; an ablation run changes nothing else.
ABLATION = parse_ablation()
SESSION_MARGIN_SEC = 30.0  # keep B at least this far inside the session limit
MIN_BUDGET_SEC = 30.0
HARD_STOP_SEC = 30.0  # no model/tool work inside the last 30 s of B
MIN_WRAP_SEC = 30.0  # least time a role's wrap-up call must get when possible
MIN_MODEL_SEC = 8.0  # do not start a model call with less than this left
WORKER_SHARE = 0.40  # worker wraps up when this fraction of B remains
VERIFY_SHARE = 0.30  # first verifier wraps up when this fraction remains
REPAIR_SHARE = 0.12  # first repair wraps up when this fraction remains
REVERIFY_SHARE = 0.05  # second (re-)verifier wraps up at this share of B
MIN_VERIFY_SEC = 75.0  # only start the first verifier with this much room
MIN_REPAIR_WORK_SEC = 90.0  # repair round 1 needs this much work before its deadline
MIN_RECHECK_SEC = 30.0  # re-verify / final re-check needs this much room
MIN_ROUND2_SEC = 90.0  # second repair only if at least this much remains
FINAL_MARGIN_SEC = 15.0  # re-verify / repair-2 floor above HARD_STOP_SEC
WRAP_UP_SEC = 240.0  # cap on any wrap-up (summary/verdict) model call
MAX_FIX_ROUNDS = 2
VERIFIER_MAX_TOOL_ROUNDS = 8
MCP_DISCOVERY_BUDGET_SEC = 45.0
MCP_SERVER_TIMEOUT_SEC = 20.0
MCP_DISCOVERY_CONCURRENCY = 4
PREFLIGHT_TIMEOUT_SEC = 90
PREFLIGHT_SCRIPT_REMOTE = "/tmp/ple_preflight.py"
PREFLIGHT_MANIFEST_REMOTE = "/tmp/ple_manifest.json"
MAX_FINAL_CHARS = 1_000_000
# MCP tool names that look like they change app state are hidden from the
# verifier and refused in mcp_call (name-verb heuristic; read tools are
# get/list/search/read/describe/inspect/show/query/count/find/...).
MUTATING = re.compile(
    r"^(send|create|update|delete|remove|open|close|post|put|write|set|add"
    r"|patch|assign|submit|reply|forward|archive|move|upload|insert|edit"
    r"|modify|approve|reject|resolve|escalate|schedule|book|cancel)",
    re.I,
)

# --- Worker checkpoint nudges -----------------------------------------------
# The worker is reminded to get complete deliverables on disk early: at ~45%
# and ~65% of its work allocation (seconds of work before its wrap deadline),
# or when it reaches 20 / 40 tool rounds, whichever comes first. Only the
# worker gets nudges, at most once per checkpoint, during its initial run
# (repair turns do not repeat them). WORKER_NUDGE=auto (default) or 1 enables
# them for the worker; 0 disables them; the verifier never gets nudges.
NUDGE_FRACTIONS = (0.45, 0.65)
NUDGE_ROUNDS = (20, 40)
# A nudge that would land with less than this much work time before the
# worker's wrap deadline is dropped (very short budgets): the worker could not
# act on it before it must wrap up.
NUDGE_MIN_LEAD_SEC = 20.0
# Checkpoint preflight evidence: when a nudge is due and at least this much
# effective time remains, run the deterministic preflight first and fold its
# counts/failures into the nudge (CHECKPOINT_PREFLIGHT=auto/1, off with 0 or
# WORKER_NUDGE=0; never for the verifier).
CHECKPOINT_PREFLIGHT_MIN_REMAINING_SEC = 45.0
NUDGE_CHECKPOINT_TEMPLATE = (
    "Checkpoint: about {minutes} minutes of your work phase remain. If you have"
    " not yet written a complete valid-format version of every required"
    " deliverable at its exact path, do that now, then improve it. Do not wait"
    " until the end."
)
NUDGE_FINAL_STRETCH_TEMPLATE = (
    "Final stretch: about {minutes} minutes remain for your work. Make sure"
    " every required deliverable exists, opens, and is non-empty; fix the most"
    " important gaps first."
)
# Evidence clauses appended to the plain nudge when the checkpoint preflight
# ran. `<failures>` is the first one or two hard failures as
# "check at /path: detail", joined with "; ".
NUDGE_PREFLIGHT_FAIL_TEXT = (
    " Deterministic preflight at this checkpoint: {pass} pass, {fail} fail,"
    " {warn} warn — {failures}."
)
NUDGE_PREFLIGHT_ALL_PASS_TEXT = (
    " Deterministic preflight at this checkpoint: {passes} pass, 0 fail —"
    " deliverables exist; keep improving content."
)
NUDGE_PREFLIGHT_NO_CHECKS_TEXT = (
    " Deterministic preflight at this checkpoint: 0 pass, 0 fail — no"
    " deliverables checked yet; write every required deliverable at its exact"
    " path if it is missing. Do not wait until the end."
)
NUDGE_PREFLIGHT_WARN_ONLY_TEXT = (
    " Deterministic preflight at this checkpoint: 0 pass, 0 fail, {warns} warn"
    " — no deliverables verified yet; write every required deliverable at its"
    " exact path if it is missing. Do not wait until the end."
)
NUDGE_CHECKPOINT_ACTION = (
    " If any deliverable is missing, stop expanding analysis: write a complete"
    " valid-format version of every required deliverable at its exact path NOW"
    " (copy paths from the task statement), then continue improving. Do not"
    " wait until the end."
)
NUDGE_FINAL_STRETCH_ACTION = (
    " STOP analysis now and, in your next tool call(s), create or repair every"
    " missing deliverable at its exact path (copy the paths from the task"
    " statement) using the calculations you already have; verify the files"
    " exist and open, then improve if time remains."
)


def worker_nudge_enabled(
    role: str, env: Mapping[str, str] | None = None
) -> bool:
  """Returns whether checkpoint nudges apply to `role` under WORKER_NUDGE.

  `WORKER_NUDGE=auto` (default) or `1`/`true`/`yes`/`on` enables them for the
  worker only; `0`/`false`/`no`/`off`/`disabled` disables them. The verifier
  never gets nudges regardless of the setting.

  Args:
    role: Agent role ("worker" or "verifier").
    env: Environment mapping; defaults to `os.environ`.

  Returns:
    True when checkpoint nudges should be scheduled for this agent.
  """
  if role != "worker":
    return False
  source = os.environ if env is None else env
  raw = str(source.get("WORKER_NUDGE", "auto") or "auto").strip().lower()
  return raw not in ("0", "false", "no", "off", "disabled")


def checkpoint_preflight_enabled(
    role: str, env: Mapping[str, str] | None = None
) -> bool:
  """Returns whether checkpoint nudges include deterministic preflight evidence.

  `CHECKPOINT_PREFLIGHT=auto` (default) or `1`/`true`/`yes`/`on` enables it;
  `0`/`false`/`no`/`off`/`disabled` disables it. It is always off when
  `WORKER_NUDGE=0`, and the verifier never gets nudges regardless.

  Args:
    role: Agent role ("worker" or "verifier").
    env: Environment mapping; defaults to `os.environ`.

  Returns:
    True when the worker's checkpoint nudges should run preflight first.
  """
  if role != "worker":
    return False
  source = os.environ if env is None else env
  if not worker_nudge_enabled(role, source):
    return False
  raw = str(
      source.get("CHECKPOINT_PREFLIGHT", "auto") or "auto"
  ).strip().lower()
  return raw not in ("0", "false", "no", "off", "disabled")


def worker_nudge_minutes(seconds: float) -> int:
  """Rounds seconds of remaining work time to whole minutes (at least 1)."""
  return max(1, int(max(0.0, float(seconds)) / 60.0 + 0.5))


def compose_nudge_message(
    kind: str,
    work_left: float,
    preflight_summary: Mapping[str, Any] | None = None,
) -> str:
  """Builds a checkpoint ("checkpoint") or final-stretch nudge message.

  Pure: the caller supplies the seconds of work left and, when the checkpoint
  preflight ran, the summary from `checkpoint_preflight_summary`. Without a
  usable summary (None, or `available: False`) the plain reminder is returned;
  the preflight evidence is folded in only when available. Failures produce
  the counts + first failures + NOW/STOP action; zero failures with at least
  one pass says deliverables exist; zero passes (no checks, or only warning
  rows from missing reference/out-of-workdir instruction paths) says no
  deliverables were checked/verified and asks for the exact paths instead of
  claiming deliverables exist.

  Args:
    kind: "checkpoint" (45%) or "final_stretch" (65%).
    work_left: Seconds of work left before the worker's wrap deadline.
    preflight_summary: Optional summary with `available`, `pass`, `fail`,
      `warn` and `failures` (first hard-failure strings).

  Returns:
    The nudge text with remaining minutes and any preflight evidence.
  """
  minutes = worker_nudge_minutes(work_left)
  if kind == "final_stretch":
    base = f"Final stretch: about {minutes} minutes remain for your work."
    plain = NUDGE_FINAL_STRETCH_TEMPLATE.format(minutes=minutes)
  else:
    base = f"Checkpoint: about {minutes} minutes of your work phase remain."
    plain = NUDGE_CHECKPOINT_TEMPLATE.format(minutes=minutes)
  if (
      not isinstance(preflight_summary, Mapping)
      or preflight_summary.get("available") is False
  ):
    return plain
  passes = int(preflight_summary.get("pass") or 0)
  fails = int(preflight_summary.get("fail") or 0)
  warns = int(preflight_summary.get("warn") or 0)
  if fails == 0:
    # "deliverables exist" is only truthful when something actually passed a
    # deliverable check. With no passes (nothing resolved to check, or only
    # missing reference/out-of-workdir instruction-path warnings) the message
    # says no deliverables were checked/verified and asks for the paths.
    if passes == 0:
      if warns:
        return base + NUDGE_PREFLIGHT_WARN_ONLY_TEXT.format(warns=warns)
      return base + NUDGE_PREFLIGHT_NO_CHECKS_TEXT
    return base + NUDGE_PREFLIGHT_ALL_PASS_TEXT.format(passes=passes)
  failures = [
      str(item)
      for item in (preflight_summary.get("failures") or [])
      if str(item).strip()
  ][:2]
  evidence = NUDGE_PREFLIGHT_FAIL_TEXT.format(
      **{"pass": passes, "fail": fails, "warn": warns},
      failures="; ".join(failures) or "see preflight report",
  )
  action = (
      NUDGE_FINAL_STRETCH_ACTION
      if kind == "final_stretch"
      else NUDGE_CHECKPOINT_ACTION
  )
  return base + evidence + action


def worker_nudge_message(kind: str, work_left: float) -> str:
  """Formats the plain checkpoint or final-stretch message (no preflight).

  Args:
    kind: "checkpoint" (45%) or "final_stretch" (65%).
    work_left: Seconds of work left before the worker's wrap deadline.

  Returns:
    The plain nudge text with the remaining minutes filled in.
  """
  return compose_nudge_message(kind, work_left, None)


def format_checkpoint_failure(row: Mapping[str, Any]) -> str:
  """Formats one preflight failure as `check at /path: clipped detail`."""
  check = str(row.get("check") or "check")
  path = str(row.get("path") or "").strip()
  detail = clip(str(row.get("detail") or ""), 160)
  where = f" at {path}" if path else ""
  return f"{check}{where}: {detail}" if detail else f"{check}{where}"


def checkpoint_preflight_summary(result: Any) -> dict[str, Any] | None:
  """Summarizes a `run_preflight` result for nudge evidence.

  Detects the harness's non-failing checker warning (`preflight_warn` emits a
  single `check: "preflight", status: "warn"` row) and reports it as
  unavailable so the plain nudge is kept. Otherwise returns pass/fail/warn
  counts and at most the first two hard failures (`check at path: detail`).

  Args:
    result: Value returned by `run_preflight` (or anything).

  Returns:
    `{"available": True, "pass", "fail", "warn", "failures"}`,
    `{"available": False, "detail"}` for an unavailable checker, or None when
    `result` is not a preflight result at all.
  """
  if not isinstance(result, dict):
    return None
  checks = result.get("checks")
  if not isinstance(checks, list):
    return None
  counts = {"pass": 0, "fail": 0, "warn": 0}
  failures: list[str] = []
  for row in checks:
    if not isinstance(row, dict):
      continue
    check = str(row.get("check") or "")
    status = str(row.get("status") or "").strip().lower()
    if check == "preflight" and status == "warn":
      return {
          "available": False,
          "detail": str(row.get("detail") or "preflight unavailable"),
      }
    if status in counts:
      counts[status] += 1
    if status == "fail" and len(failures) < 2:
      failures.append(format_checkpoint_failure(row))
  return {
      "available": True,
      "pass": counts["pass"],
      "fail": counts["fail"],
      "warn": counts["warn"],
      "failures": failures,
      "ok": bool(result.get("ok")),
  }


def worker_nudge_plan(
    start_remaining: float, work_floor: float
) -> dict[str, Any]:
  """Builds the nudge schedule for the worker's initial work phase.

  Thresholds are computed in seconds from the worker allocation: the seconds
  of work between the worker's start (`start_remaining` on the effective
  clock) and its work floor (`work_floor`, its wrap threshold, or the hard
  stop on very short budgets). Checkpoints fire at 45% and 65% of that
  allocation, or when the worker reaches 20 / 40 tool rounds, whichever comes
  first. Nothing here uses wall time of the whole task.

  Args:
    start_remaining: Effective seconds remaining when the worker starts.
    work_floor: Effective seconds remaining at which worker work stops.

  Returns:
    Plan dictionary with `allocation`, `checkpoints`, and `fired` flags.
  """
  allocation = max(0.0, float(start_remaining) - float(work_floor))
  checkpoints: list[dict[str, Any]] = []
  for index, (fraction, rounds) in enumerate(
      zip(NUDGE_FRACTIONS, NUDGE_ROUNDS)
  ):
    checkpoints.append({
        "index": index,
        "kind": "checkpoint" if index == 0 else "final_stretch",
        "fraction": fraction,
        "rounds": rounds,
        "elapsed": fraction * allocation,
    })
  return {
      "start_remaining": float(start_remaining),
      "work_floor": float(work_floor),
      "allocation": allocation,
      "checkpoints": checkpoints,
      "fired": [False] * len(checkpoints),
  }


def worker_nudge_due(
    plan: Mapping[str, Any],
    elapsed: float,
    tool_rounds: int,
    current_remaining: float,
) -> list[dict[str, Any]]:
  """Returns the unfired checkpoint nudges whose time or round trigger fired.

  A checkpoint is due when `elapsed >= fraction * allocation` or
  `tool_rounds >= rounds` (whichever first). Pure: does not mutate `plan`.

  Args:
    plan: Plan from `worker_nudge_plan`.
    elapsed: Seconds of work elapsed since the worker started.
    tool_rounds: Tool-call rounds completed so far in this worker run.
    current_remaining: Effective seconds remaining now.

  Returns:
    Due checkpoint dictionaries, each with `work_left` (seconds before the
    worker's work floor) and the formatted plain `message`.
  """
  fired = plan.get("fired") or []
  work_left = max(0.0, float(current_remaining) - float(plan["work_floor"]))
  due: list[dict[str, Any]] = []
  for checkpoint in plan["checkpoints"]:
    index = checkpoint["index"]
    if index < len(fired) and fired[index]:
      continue
    if (
        elapsed >= checkpoint["elapsed"]
        or tool_rounds >= checkpoint["rounds"]
    ):
      due.append({
          **checkpoint,
          "work_left": work_left,
          "message": worker_nudge_message(checkpoint["kind"], work_left),
      })
  return due


def select_worker_nudge(
    due: list[dict[str, Any]], min_lead: float = NUDGE_MIN_LEAD_SEC
) -> dict[str, Any]:
  """Selects which due nudge (if any) to append and which are skipped.

  At most one nudge is appended per check: the latest due checkpoint with at
  least `min_lead` seconds of work left before the worker's wrap deadline.
  Earlier/later due checkpoints in the same check are skipped. If no due
  checkpoint leaves enough time to act, none is appended.

  Args:
    due: Due nudges from `worker_nudge_due`.
    min_lead: Minimum work time left before the wrap deadline to act.

  Returns:
    `{"chosen": dict | None, "skipped": list[dict]}`.
  """
  usable = [item for item in due if item["work_left"] >= min_lead]
  chosen = usable[-1] if usable else None
  skipped = [item for item in due if item is not chosen]
  return {"chosen": chosen, "skipped": skipped}

# How endpoints word an error saying the conversation no longer fits (xAI's:
# "maximum prompt length is N but the request contains M tokens"). OpenAI's
# error for too many tools ("'tools': array too long") does not match.
CONTEXT_FULL = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many"
    r" tokens|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
# The context window and the prompt's share of it, as vLLM, OpenAI, Anthropic,
# Gemini and xAI word them in such an error.
WINDOW_RE = re.compile(
    r"maximum context length (?:is |of )?(\d+)"
    r"|context (?:window|length|size)(?: limit)?(?: is| of)? (\d+)"
    r"|tokens? > (\d+) maximum|maximum number of tokens allowed \((\d+)\)"
    r"|maximum prompt length is (\d+)",
    re.I,
)
PROMPT_RE = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt is too long: (\d+)"
    r"|input token count \((\d+)\)|request contains (\d+) tokens",
    re.I,
)
MIN_OUTPUT = 1024  # the fewest output tokens to ask for
# characters an unread tool result keeps, however full the context
UNREAD_KEEP = 600
# tokens left free in the window, since tokenizers count a little differently
CONTEXT_MARGIN = 1024
# How endpoints word an error refusing a parameter or value outright, unlike one
# that names a smaller maximum.
UNSUPPORTED = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support|not"
    r" (allowed|permitted)"
    r"|extra (inputs|fields)|unexpected",
    re.I,
)
# The standard fields of a streamed tool call, of its function, and of a reply's
# delta. Any other field an endpoint sends goes back with the message: Gemini
# refuses a tool call without its thought signature, which comes in the call's
# extra_content.
CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}

client = openai.AsyncOpenAI(
    base_url=os.environ.get("MODEL_BASE_URL"),
    api_key=os.environ.get("MODEL_API_KEY") or "none",
    max_retries=0,
    timeout=900,
)

# Plan-tool pieces are placeholders in WORKER_SYSTEM so DISABLE_PLAN=1 can drop
# both the tool name from the tool list and the planning instruction.
PLAN_TOOL_NOTE = " and record_plan"
PLAN_NOTE = (
    "- After reading the task and the files it points to, call record_plan with"
    " every deliverable's exact path and format, what it must contain, and how"
    " you will verify it. Copy deliverable paths EXACTLY from the task"
    " statement (including the task folder); a zip's members are not separate"
    " deliverable paths — record the archive path and list members under"
    " zip_members. Then execute; if the files show the plan is wrong, call"
    " record_plan again to correct it.\n"
)

WORKER_SYSTEM = """You are an expert engineer working on a task in a Linux container. Your tools act inside it: \
bash (it starts in {workdir}), read_file, write_file, edit_file{plan_tool}. The container has no internet \
access.{mcp}

How to work:
- Read the whole task, then look at the files you were given before choosing an approach.
{plan_note}- Write a first COMPLETE, valid-format version of EVERY deliverable at its exact path early (within your first \
~20-30 tool calls), even if the numbers are rough; a missing deliverable scores 0 while an imperfect complete submission \
earns partial credit. Then improve it in place.
- Never claim a file was written unless you created it at the exact path; verify with ls/read before finishing.
- Work in small, verified steps. Compute numbers with code rather than by hand, and check units.
- When the task says how the result is checked (a time limit, a format, a test), check it that way yourself.
- Write each deliverable exactly where, under the name and in the format the task asks for. Write it early, then \
improve it.
- Produce office and binary formats (docx, xlsx, pdf, ...) with code, such as python3 and the libraries in the \
container, so they are real files of that format.
- If the task also asks for actions in its apps (send or reply to mail, open or close a case, update a tracker or \
work package), do them with the app tools and confirm them with read tools.
- Before you finish, open every deliverable again and check that it is complete and readable.
- You have about {minutes} minutes in total; the time left is shown after the results of your tools.

When the work is done, answer without calling a tool: a short summary of what you delivered (the path of each file), \
the key results, and any app actions taken. That answer is graded together with your files."""

VERIFIER_SYSTEM = """You are an independent verifier checking an engineer's work on a task in a Linux container \
with no internet access. Your tools act inside it: bash (it starts in {workdir}), read_file and, when the task has \
apps, read-only app tools. The task, the plan, the engineer's summary and the deterministic preflight report are \
given below.{mcp}

Do not trust the summary. Open every deliverable yourself and check it against the task as written:
- Check the path, the format, every part the task asks for, and any stated list, value or count.
- If a plan path and the task statement disagree, treat the task statement's path as authoritative.
- Recompute the key numbers yourself with code (python3 via bash); check units and hard constraints.
- Check every requirement and acceptance check the task states.
- For tasks with apps, inspect the app state the task requires (mailbox, tracker, work package, document, ...) with \
the read-only tools and quote what you find.
- Do not create or modify any file or app state. Do not run commands that write files; use read-only checks.
- If something cannot be verified, say so explicitly and report it as a gap; never pass it silently.
- Review the preflight report: a warn is a hint to inspect; a fail is a gap.
- You have about {minutes} minutes for this check; the time left is shown after the results of your tools.

List only unresolved gaps; never list fixed items as gaps — if everything holds, reply exactly PASS. \
If every requirement holds and every check is verified, reply with PASS (the single word) and nothing else. \
Otherwise reply with a numbered list of gaps; for each gap give the requirement, the evidence (path:line or the \
command and its output), and a concrete fix. Reply PASS only when there are zero gaps and zero unverified items."""

MCP_DIRECT = """

The task also offers its own tools (the functions named <server>__<tool>)."""

MCP_CATALOG = """

The task also offers its own tools, listed below by server. Call mcp_find to see a tool's parameters, then mcp_call \
to run it.
{catalog}"""

MCP_READONLY = """

Only read-only tools from the task's apps are offered here; tools that change app state are withheld."""

SUMMARY_PROMPT = """The conversation is getting long, so the earlier turns will be removed. Write notes that let you \
continue without them: what the task requires, what you found in the files, every file you created or changed (with \
its path and state), the numbers and decisions so far, and what remains to do. Be specific."""


def tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  """Builds an OpenAI function-tool definition dictionary.

  Args:
    name: Tool function name.
    description: Human-readable tool description.
    required: List of required parameter names.
    **properties: Parameter JSON Schema definitions keyed by parameter name.

  Returns:
    An OpenAI function-tool specification dictionary.
  """
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command in the task container and return its exit code and"
        " output. Each call starts a new shell in the working directory: only"
        " files persist between calls.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": (
                "Stop the command after this many seconds (default 120)."
            ),
        },
    ),
    tool(
        "read_file",
        "Read a text file from the task container. Use offset/limit for long"
        " files; for binary files use bash (python3, unzip -l, ...).",
        ["path"],
        path={"type": "string"},
        offset={
            "type": "integer",
            "description": "First line to return (1-based; default 1).",
        },
        limit={
            "type": "integer",
            "description": "Maximum number of lines to return (default all).",
        },
    ),
    tool(
        "write_file",
        "Create or overwrite a file in the task container; parent directories"
        " are created.",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={
            "type": "boolean",
            "description": (
                "Add to the end of the file instead (write a large file in"
                " parts)."
            ),
        },
    ),
    tool(
        "edit_file",
        "Replace exact text in a file. old_text must occur exactly once unless"
        " replace_all is true.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
]
MCP_TOOLS = [
    tool(
        "mcp_find",
        "Show the description and parameters of the task's own tools that match"
        " a query.",
        ["query"],
        query={
            "type": "string",
            "description": "A tool name, or words describing what you need.",
        },
    ),
    tool(
        "mcp_call",
        "Run one of the task's own tools.",
        ["tool", "arguments"],
        tool={"type": "string", "description": "The tool's name as listed."},
        arguments={"type": "object"},
    ),
]


def _string_list(description: str) -> dict[str, Any]:
  """Builds a JSON Schema array-of-strings property."""
  return {
      "type": "array",
      "items": {"type": "string"},
      "description": description,
  }


# Worker-only control tool: records the structured plan without touching the
# task container. The harness uses it to build the preflight manifest and to
# give the verifier the deliverables and checks the worker committed to.
RECORD_PLAN_TOOL = {
    "type": "function",
    "function": {
        "name": "record_plan",
        "description": (
            "Record the structured plan for this task. Call it after reading"
            " the task and its files, before executing: list every deliverable"
            " with its exact path copied from the task statement (including"
            " the task folder), format, required content and how you will"
            " verify it. A zip's members are not separate deliverables: record"
            " the archive path and list members under zip_members. It does not"
            " touch the filesystem."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "deliverables": {
                    "type": "array",
                    "description": (
                        "Every deliverable file or directory the task asks for."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": (
                                    "Absolute path, or a path relative to the"
                                    " working directory."
                                ),
                            },
                            "format": {
                                "type": "string",
                                "description": (
                                    "File format, e.g. zip, docx, xlsx, pdf,"
                                    " ifc, py, json, csv, md, directory."
                                ),
                            },
                            "required_content": _string_list(
                                "What the deliverable must contain."
                            ),
                            "verification": _string_list(
                                "How you will verify it (checks, tests,"
                                " recomputations)."
                            ),
                            "required_terms": _string_list(
                                "Key terms or values that must appear in the"
                                " deliverable."
                            ),
                            "zip_members": _string_list(
                                "For archive deliverables (zip/docx/xlsx/pptx):"
                                " expected member paths inside the archive,"
                                " not separate deliverables."
                            ),
                        },
                        "required": ["path", "format"],
                    },
                },
                "approach": {
                    "type": "string",
                    "description": "How you will produce the deliverables.",
                },
                "constraints": _string_list(
                    "Hard constraints stated by the task."
                ),
                "risks": _string_list("Risks or ambiguities to watch."),
            },
            "required": ["deliverables"],
        },
    },
}

# Verifiers get only read tools; the worker gets everything (or only the core
# four when DISABLE_PLAN=1 removes record_plan).
READ_ONLY_TOOLS = [
    item for item in TOOLS
    if item["function"]["name"] in ("bash", "read_file")
]
PLAIN_WORKER_TOOLS = list(TOOLS)
WORKER_TOOLS = list(TOOLS) + [RECORD_PLAN_TOOL]


def clip(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
  """Truncates `text` in the middle if it exceeds `limit` characters.

  Args:
    text: String to clip.
    limit: Maximum character length before truncation.

  Returns:
    The original string if within `limit`, or a middle-truncated string.
  """
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters cut"
      f" ...]\n{text[-(limit - head):]}"
  )


def parse_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  """Parses a tool call's arguments into a dict or returns an error string.

  Rewrites `call["arguments"]` as canonical JSON (`"{}"` when invalid) because
  endpoints reject conversations containing malformed tool-call arguments.

  Args:
    call: Tool-call dictionary with an `arguments` JSON string field.

  Returns:
    The parsed arguments dictionary, or an error string for the model.
  """

  def reject(constant):
    raise ValueError(f"{constant} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=reject)
    if not isinstance(args, dict):
      raise ValueError("the arguments must be a JSON object")
    call["arguments"] = (
        json.dumps(args, ensure_ascii=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    return args
  except ValueError as exc:
    call["arguments"] = "{}"
    return (
        f"error: the arguments are not a valid JSON object ({exc}); send the"
        " call again"
    )


def unique_name(name: str, taken: Any) -> str:
  """Truncates `name` to 64 chars and appends `_2`, `_3`, ... if in `taken`.

  Args:
    name: Desired function name.
    taken: Collection or mapping of already-used function names.

  Returns:
    A unique function name of at most 64 characters.
  """
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def visible(text: str) -> str:
  """Strips `<think>...</think>` reasoning blocks from `text`.

  Args:
    text: Assistant response content string.

  Returns:
    The trimmed response text with inline `<think>` blocks removed.
  """
  return re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  """Extracts non-null extra fields from a streamed SDK object `part`.

  The OpenAI SDK stores undeclared provider fields in `part.model_extra`.

  Args:
    part: Streamed Pydantic model object (delta, tool call, or function).
    known: Set of standard field names to exclude.

  Returns:
    Dictionary of extra fields not in `known` whose values are not `None`.
  """
  fields = getattr(part, "model_extra", None) or {}
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def merged(old: Any, new: Any, key: str = "") -> Any:
  """Merges a single delta's extra field value `new` into `old`.

  Merges dictionaries key-by-key, concatenates lists, and replaces scalars.
  Delegates `thinking_blocks` lists to `thinking_blocks()`.

  Args:
    old: Accumulated field value so far.
    new: Incoming delta field value.
    key: Field name being merged.

  Returns:
    The merged field value.
  """
  if key == "thinking_blocks" and isinstance(new, list):
    return thinking_blocks(old if isinstance(old, list) else [], new)
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merged(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new


def thinking_blocks(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  """Accumulates streamed Claude `thinking_blocks` deltas.

  Joins consecutive deltas into the current block until a `signature` closes it;
  redacted blocks (containing `data`) arrive whole and are kept separate.

  Args:
    blocks: Existing list of accumulated thinking blocks.
    new: New list of thinking block deltas from the stream chunk.

  Returns:
    Updated list of thinking block dictionaries.
  """
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is None
        or last.get("signature")
        or last.get("data")
        or b.get("data")
        or last.get("type") != b.get("type")
    ):
      out.append(dict(b))
      continue
    last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
    if b.get("signature"):
      last["signature"] = b["signature"]
  return out


def signed(block: Any) -> bool:
  """Returns whether `block` has a `signature` or redacted `data` field.

  Args:
    block: Candidate thinking block dictionary.

  Returns:
    `True` if Claude will accept `block` in a subsequent turn, else `False`.
  """
  return isinstance(block, dict) and bool(
      block.get("signature") or block.get("data")
  )


def drop_thinking(
    message: dict[str, Any], unless: Any = lambda block: False
) -> dict[str, Any]:
  """Filters `thinking_blocks` in `message`, keeping blocks matching `unless`.

  Args:
    message: Assistant message dictionary to modify in place.
    unless: Predicate `unless(block)` returning `True` for blocks to keep.

  Returns:
    The modified `message` dictionary.
  """
  if isinstance(message.get("thinking_blocks"), list):
    message["thinking_blocks"] = [
        b for b in message["thinking_blocks"] if unless(b)
    ]
  fields = message.get("provider_specific_fields")
  if isinstance(fields, dict) and isinstance(
      fields.get("thinking_blocks"), list
  ):
    message["provider_specific_fields"] = {
        **fields,
        "thinking_blocks": [b for b in fields["thinking_blocks"] if unless(b)],
    }
  return message


def marked(
    messages: list[dict[str, Any]], model: str | None = None
) -> list[dict[str, Any]]:
  """Returns the messages a Chat Completions call sends.

  For Claude, this is a copy whose system prompt and newest message carry
  `cache_control` (2 of Claude's 4 cache breakpoints), so every turn reads the
  conversation so far from the cache instead of paying for all of it again.
  The stored conversation stays as it is.

  Args:
    messages: The conversation so far.
    model: The model the call will use (defaults to the module-level model);
      cache marking is per model so a local verifier override works.

  Returns:
    `messages` itself for other models, or the marked copy for Claude.
  """
  cache_mark = CACHE_MARK if model is None else "claude" in model.lower()
  if not cache_mark:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


def response_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Converts Chat Completions messages into Responses API input items.

  Assistant turns produced by the Responses API are replayed using their saved
  output items (including encrypted reasoning). Each function call takes its id
  and name from the turn's stored tool call, and its arguments as
  `parse_arguments` rewrote them.

  Args:
    messages: Conversation messages in Chat Completions format.

  Returns:
    The `input` list for a Responses API call.
  """
  items = []
  for m in messages:
    if m["role"] == "tool":
      items.append({
          "type": "function_call_output",
          "call_id": m["tool_call_id"],
          "output": m["content"],
      })
    elif m["role"] != "assistant":
      items.append({"role": m["role"], "content": m["content"]})
    elif "output_items" in m:
      calls = iter(m.get("tool_calls") or [])
      for item in m["output_items"]:
        call = None
        if item.get("type") == "function_call":
          call = next(calls, None)
        if call:
          item = {
              **item,
              "call_id": call["id"],
              "name": call["function"]["name"],
              "arguments": call["function"]["arguments"],
          }
        items.append(item)
    else:
      if m.get("content"):
        items.append({"role": "assistant", "content": m["content"]})
      items += [
          {
              "type": "function_call",
              "call_id": c["id"],
              "name": c["function"]["name"],
              "arguments": c["function"]["arguments"],
          }
          for c in m.get("tool_calls") or []
      ]
  return items


def chat_usage(usage: Any) -> Any:
  """Returns Responses API `usage` in the shape `record` and `report` read.

  Args:
    usage: A Responses API usage object, or None.

  Returns:
    An object with `prompt_tokens`, `completion_tokens` and
    `prompt_tokens_details.cached_tokens`, as Chat Completions reports them, or
    None.
  """
  if usage is None:
    return None
  details = getattr(usage, "input_tokens_details", None)
  return types.SimpleNamespace(
      prompt_tokens=usage.input_tokens or 0,
      completion_tokens=usage.output_tokens or 0,
      prompt_tokens_details=types.SimpleNamespace(
          cached_tokens=getattr(details, "cached_tokens", 0) or 0
      ),
  )


def role_model(role: str) -> str:
  """Returns the model id a role should call.

  `VERIFIER_MODEL` (and `PLANNER_MODEL`, if ever used) is honored only when the
  entry declares an `openai-compatible/` model, for local development. In the
  final google-cloud submission every role uses `MODEL_NAME`: the sponsor key
  only works for the declared model and `model_api` must match it.

  Args:
    role: Role name, e.g. "worker", "verifier".

  Returns:
    The model id to send on that role's calls.
  """
  if MODEL_API.startswith("openai-compatible/"):
    override = os.environ.get(f"{role.upper()}_MODEL", "").strip()
    if override:
      return override
  return MODEL


MIRROR_RESULT_CHARS = 20_000
MIRROR_HEADER = (
    "Tool results (mirrored as text because this endpoint's tool-message"
    " replay can come back empty; treat these as the outputs of the tools you"
    " just called):"
)


def mirror_tool_results() -> bool:
  """Returns whether to mirror each round's tool results as a text message.

  Local-dev compatibility shim: through the OpenCode Go proxy, subq-savant
  (`ple-worker`) receives `role: "tool"` results as an empty array (`[]`), so
  the worker cannot read command or MCP output; iceman reads them normally.
  Appending the round's outputs as a text user message (in addition to the
  standard tool messages) makes them visible to that endpoint and is harmless
  for models that read tool messages. Default: on only for local
  `openai-compatible/` entries; `MIRROR_TOOL_RESULTS=1`/`0` forces it on/off.
  Stage 2 google-cloud entries leave it off.
  """
  raw = os.environ.get("MIRROR_TOOL_RESULTS", "auto").strip().lower()
  if raw in ("1", "true", "yes", "on"):
    return True
  if raw in ("0", "false", "no", "off"):
    return False
  return MODEL_API.startswith("openai-compatible/")


class Budget:
  """Effective task budget and remaining-time clock shared by every role.

  B = min(TASK_BUDGET_SEC, max(30, left - 30)) when the session is timed, else
  TASK_BUDGET_SEC. `deadline` is monotonic() + B, and `remaining()` returns the
  smaller of the session's `time_left()` and `deadline - now`, so the harness
  never plans work past the evaluator's own deadline. Phase thresholds are
  fractions of B, expressed as "seconds remaining" on this clock.
  """

  def __init__(
      self, session: taskbridge.Session, target: float | None = None
  ):
    self.session = session
    self.target = TASK_BUDGET_SEC if target is None else float(target)
    left = session.time_left()
    if left is not None:
      self.budget = min(
          self.target, max(MIN_BUDGET_SEC, left - SESSION_MARGIN_SEC)
      )
    else:
      self.budget = self.target
    self.started = time.monotonic()
    self.deadline = self.started + self.budget

  def remaining(self) -> float:
    """Returns seconds left on the effective clock (never past the session)."""
    rem = self.deadline - time.monotonic()
    left = self.session.time_left()
    return min(left, rem) if left is not None else rem

  def elapsed(self) -> float:
    """Returns seconds spent since the budget started."""
    return max(0.0, time.monotonic() - self.started)

  def share(self, fraction: float) -> float:
    """Returns `fraction` of the effective budget, in seconds remaining."""
    return self.budget * fraction

  def can_start(self, until: float, min_sec: float) -> bool:
    """Whether at least `min_sec` fits before `until` seconds remaining."""
    return self.remaining() - until >= min_sec


def wrap_floor(
    until: float, next_until: float | None = None, next_min: float = 0.0
) -> float:
  """Returns the seconds-remaining floor for a role's wrap-up call.

  A role starts wrapping when `until` seconds remain; its wrap-up call may use
  up to WRAP_UP_SEC but must stop early enough to leave `next_min` seconds
  before `next_until` for the next stage. When that next window cannot fit
  even with MIN_WRAP_SEC left for the summary, only the hard stop is reserved
  and the scheduler decides whether the next stage is affordable.

  Args:
    until: Seconds remaining at which the role wraps up.
    next_until: Seconds-remaining threshold of the next stage, if any.
    next_min: Work window the next stage needs before `next_until`.

  Returns:
    Seconds remaining at which the wrap-up call must stop.
  """
  if next_until is None:
    return HARD_STOP_SEC
  want = next_until + max(0.0, next_min)
  if want >= until - MIN_WRAP_SEC:
    return HARD_STOP_SEC
  return max(HARD_STOP_SEC, want)


def verify_until(budget: Budget, round_no: int) -> float:
  """Returns the seconds-remaining threshold at which a verifier wraps up."""
  if round_no <= 1:
    return budget.share(VERIFY_SHARE)
  return max(HARD_STOP_SEC + FINAL_MARGIN_SEC, budget.share(REVERIFY_SHARE))


def repair_until(budget: Budget, round_no: int) -> float:
  """Returns the seconds-remaining threshold at which a repair wraps up."""
  if round_no <= 1:
    return budget.share(REPAIR_SHARE)
  return HARD_STOP_SEC + FINAL_MARGIN_SEC


def is_mutating(name: str) -> bool:
  """Returns whether an MCP tool name looks like it changes app state."""
  return bool(MUTATING.match(str(name or "").strip()))


def preview_args(args: Any, limit: int = 400) -> str:
  """Returns a compact, log-safe preview of tool arguments."""
  try:
    return json.dumps(args, ensure_ascii=False)[:limit]
  except (TypeError, ValueError):
    return repr(args)[:limit]


def retry_after_seconds(exc: Any) -> float | None:
  """Returns a provider's Retry-After header in seconds, when present."""
  response = getattr(exc, "response", None)
  headers = getattr(response, "headers", None)
  if headers is None:
    return None
  try:
    raw = headers.get("retry-after")
  except Exception:  # pylint: disable=broad-except
    return None
  if raw is None:
    return None
  try:
    value = float(raw)
  except (TypeError, ValueError):
    return None
  return value if 0 <= value < 1e9 else None


class MCPServer(taskbridge.MCPClient):
  """Client wrapper for a single task MCP server and its discovered tools."""

  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="custom-harness")
    self.name = spec["name"]
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    """Initializes the MCP session and fetches the server's tool list."""
    await self.initialize()
    self.tools = await self.list_tools()

  async def call(self, name: str, arguments: dict[str, Any]) -> str:
    """Calls tool `name` on the MCP server and formats the result as text.

    Args:
      name: Unprefixed MCP tool name on this server.
      arguments: Tool input arguments dictionary.

    Returns:
      Formatted text output (prefixed with `error: ` if `isError` is set).
    """
    result = await self.call_tool(name, arguments)
    parts = []
    content = (
        result.get("content") if isinstance(result.get("content"), list) else []
    )
    for item in content:
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:TOOL_RESULT_CHARS])
      elif kind == "resource_link":  # its uri, name and mimeType
        parts.append(json.dumps(item)[:TOOL_RESULT_CHARS])
      else:
        parts.append(f"[{kind or 'unknown'} content not shown]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    return f"error: {text}" if result.get("isError") else text


class Reply:
  """Accumulates a streamed chat-completion response and its tool calls."""

  def __init__(self):
    self.text, self.reasoning, self.calls, self.usage, self.finish = (
        "",
        "",
        {},
        None,
        None,
    )
    self.extra = {}  # fields beyond DELTA_FIELDS, sent back with the message
    self._by_index, self._by_id, self._last = {}, {}, None

  def add_call(self, part: Any) -> None:
    """Adds one streamed tool-call delta to the accumulated calls.

    Groups deltas by `index`, or by `id` when an endpoint omits or reuses
    `index`. Deltas with neither continue the most recent call unless
    `_another_call` detects a new call boundary. Preserves provider-specific
    extra fields on both the call and its `function`.

    Args:
      part: Streamed tool-call delta object from a completion chunk.
    """
    index, call_id = (
        getattr(part, "index", None),
        getattr(part, "id", None) or "",
    )
    function = getattr(part, "function", None)
    name = (getattr(function, "name", None) or "") if function else ""
    key = self._by_index.get(index) if index is not None else None
    if (
        key is not None
        and call_id
        and self.calls[key]["id"] not in ("", call_id)
    ):
      key = None
    if (
        key is not None
        and not call_id
        and name
        and self._another_call(self.calls[key], name)
    ):
      key = None
    if key is None and call_id:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._another_call(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (
        (getattr(function, "arguments", None) or "") if function else ""
    )
    call["extra"] = merged(call["extra"], extra_fields(part, CALL_FIELDS))
    if function:
      call["function_extra"] = merged(
          call["function_extra"], extra_fields(function, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _another_call(call: dict[str, Any], name: str) -> bool:
    """Checks whether a nameless-ID delta for `name` starts a new tool call.

    Returns `True` when `call` already has a function name and either `name`
    differs or `call["arguments"]` is already a complete JSON object.

    Args:
      call: Currently accumulating tool-call dictionary.
      name: Function name on the incoming delta.

    Returns:
      `True` if the delta begins a separate tool call, else `False`.
    """
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def message(self) -> dict[str, Any]:
    """Builds the assistant message dict for the conversation history.

    Preserves provider-specific fields while stripping unsigned thinking blocks
    that Claude would reject.

    Returns:
      The formatted assistant message dictionary.
    """
    message = {**self.extra, "role": "assistant", "content": self.text or None}
    if self.calls:
      message["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      message["reasoning_content"] = self.reasoning
    return drop_thinking(message, unless=signed)


class OutOfTime(Exception):  # pylint: disable=g-bad-exception-name
  """Raised when retrying a failed model call would exceed the time budget."""


class CutOff(asyncio.TimeoutError):  # pylint: disable=g-bad-exception-name
  """Raised when a streamed reply is cut off by its per-call deadline."""


class StreamBadRequest(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream reports a non-retryable bad request error.

  OpenAI streams report errors via `type` and `code` strings (such as
  `invalid_request_error` or `context_length_exceeded`) instead of an HTTP 400
  status. Treating them as 400-equivalent allows `remedy()` to adjust the
  request rather than retrying it unchanged.
  """


# `type` or `code` values of an in-stream error that mark a bad request
BAD_REQUEST = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})


def stream_error(error: Any) -> openai.OpenAIError:
  """Classifies an in-stream error object as a bad request or a truncated stream.

  Args:
    error: Error object or dict reported inside an SSE stream.

  Returns:
    `StreamBadRequest` if the error type, code, or message indicates an invalid
    request or context overflow; otherwise `StreamCut` so the call is retried.
  """
  def field(name: str) -> Any:
    if isinstance(error, dict):
      return error.get(name)
    return getattr(error, name, None)

  message = str(field("message") or "")
  named = {field("type"), field("code")} & BAD_REQUEST
  if named or CONTEXT_FULL.search(message):
    return StreamBadRequest(message)
  return StreamCut(f"the stream reported an error: {message}")


class StreamCut(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream ends before reporting a finish reason.

  Indicates a dropped connection, proxy timeout, or transient in-stream error.
  The partial response is discarded and the call is retried.
  """


class Agent:
  """Manages one role's conversation, tool execution, and compaction loop.

  The worker runs the task with all tools (including `record_plan`); a
  verifier runs in a fresh conversation with read-only tools. `until` is the
  seconds-remaining threshold at which the role wraps up, and `stop` is the
  seconds-remaining floor its wrap-up call must not cross.
  """

  def __init__(
      self,
      session: taskbridge.Session,
      *,
      role: str = "worker",
      model: str | None = None,
      effort: str | None = None,
      budget: Budget | None = None,
      until: float | None = None,
      stop: float | None = None,
      mcp: dict[str, tuple[MCPServer, dict[str, Any]]] | None = None,
      max_tool_rounds: int | None = None,
      task_started: float | None = None,
  ):
    self.session = session
    self.role = role
    # Task start time, for checkpoint preflight manifests (dir freshness and
    # workdir-scan fallback). run_task passes it; direct Agent use/tests may
    # leave it None and get a conservative fallback window.
    self.task_started = task_started
    self.model = model or MODEL
    self.read_only = role != "worker"
    self.update_final = role == "worker"
    self.budget = budget or Budget(session)
    self.until = FINISH_MARGIN_SEC if until is None else float(until)
    self.stop = HARD_STOP_SEC if stop is None else float(stop)
    # Full MCP registry shared with the verifier; None means discover on run().
    self.mcp_pool = mcp
    self.mcp: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    self.mcp_ready = False
    self.mcp_note = ""
    self.plan: dict[str, Any] | None = None
    self.max_tool_rounds = max_tool_rounds
    # Active ablation switches (copy so a task sees a stable configuration;
    # tests/simulations may patch serve.ABLATION before constructing agents).
    self.features = dict(ABLATION)
    worker_tools = (
        WORKER_TOOLS if self.features["plan"] else PLAIN_WORKER_TOOLS
    )
    self.tools = list(READ_ONLY_TOOLS if self.read_only else worker_tools)
    self.messages: list[dict[str, Any]] = []
    self.prompt_tokens = 0
    # Each call asks for output_limit(): output_ceiling (MAX_OUTPUT_TOKENS,
    # lowered by shrink_output when the endpoint refuses that many), or less
    # when the context window has less room beside the prompt.
    self.output_ceiling = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
    # CONTEXT_WINDOW seeds the context window before any 400; a context-full
    # error still teaches it when the env var is absent.
    window = os.environ.get("CONTEXT_WINDOW", "").strip()
    self.context_window: int | None = (
        int(window) if window.isdigit() and int(window) > 0 else None
    )
    self.max_output = self.output_ceiling  # the limit the last call asked for
    # max_tokens once an endpoint refuses this one
    self.token_limit = "max_completion_tokens"
    # empty once an endpoint refuses it
    self.effort = {
        "reasoning_effort": (
            effort if effort is not None else effort_for(self.model)
        )
    }
    # whether calls go to the Responses API rather than Chat Completions
    self.responses = self.model.lower().startswith(RESPONSES_MODELS)
    # kept for compatibility with the original single-agent loop; budget
    # reservations now live in `until` (wrap threshold) and `stop` (floor)
    self.finish_margin = FINISH_MARGIN_SEC
    self.last_text = ""
    # Local-dev shim for endpoints that drop tool-message output (see
    # mirror_tool_results): also append each round's outputs as text.
    self.mirror_results = mirror_tool_results()
    # Worker checkpoint nudges (never for the verifier; see WORKER_NUDGE and
    # the nudge helpers). `nudge_plan` is created once, at the start of the
    # worker's initial run; repair continuations do not repeat nudges.
    self.nudge_enabled = worker_nudge_enabled(role)
    # CHECKPOINT_PREFLIGHT: fold deterministic preflight evidence into the
    # nudge (worker only, off with WORKER_NUDGE=0; never for the verifier).
    self.checkpoint_preflight = checkpoint_preflight_enabled(role)
    self.nudge_plan: dict[str, Any] | None = None
    self.nudge_active = False

  def remaining(self) -> float:
    """Returns seconds left on the effective budget (never past the session)."""
    return self.budget.remaining()

  def work_reserve(self) -> float:
    """Seconds remaining at which ordinary work (calls, bash, MCP) must stop.

    Normally the wrap threshold (`until`) is above the hard stop (`stop`). On
    very short budgets `until` can fall below `stop`; work then stops at the
    hard stop instead of running past it.
    """
    return max(self.until, self.stop)

  def system_prompt(self, mcp_note: str) -> str:
    """Builds the role's system prompt with workdir, MCP note and minutes."""
    left = self.remaining()
    minutes = max(1, int(left // 60))
    if self.role != "worker":
      return VERIFIER_SYSTEM.format(
          workdir=self.session.workdir, mcp=mcp_note, minutes=minutes
      )
    plan_on = self.features["plan"]
    return WORKER_SYSTEM.format(
        workdir=self.session.workdir,
        mcp=mcp_note,
        minutes=minutes,
        plan_tool=PLAN_TOOL_NOTE if plan_on else "",
        plan_note=PLAN_NOTE if plan_on else "",
    )

  def wrap_prompt(self, why: str) -> str:
    """Returns the one-time wrap-up user message for this role."""
    if self.update_final:
      return (
          f"{why} Stop working now and answer with your final summary: what"
          " you delivered, where, and the key results."
      )
    return (
        f"{why} Stop inspecting now and reply with your verdict: PASS if"
        " every requirement holds and every check is verified; otherwise a"
        " numbered list of the remaining gaps, each with the requirement,"
        " evidence and a concrete fix."
    )

  def _fallback_text(self) -> str:
    """Returns the best text available when a model call cannot complete."""
    if self.update_final:
      return self.session.final_message or self.last_text or ""
    return self.last_text

  async def run(self, prompt: str | None = None) -> str:
    """Runs the role's tool-calling loop until the model answers.

    The first call builds the system prompt and initial user message; later
    calls on the same agent (repair) append `prompt` to the existing
    conversation and continue.

    Args:
      prompt: User message for this run; defaults to the task instruction on
        the first call.

    Returns:
      The final summary (worker) or verdict (verifier) text.
    """
    if not self.mcp_ready:
      self.mcp_note = await self.connect_mcp()
      self.mcp_ready = True
    mcp_note = self.mcp_note
    if self.read_only and mcp_note:
      mcp_note += MCP_READONLY
    if not self.messages:
      self.messages = [
          {"role": "system", "content": self.system_prompt(mcp_note)},
          {
              "role": "user",
              "content": (
                  prompt if prompt is not None else self.session.instruction
              ),
          },
      ]
    elif prompt is not None:
      self.messages.append({"role": "user", "content": prompt})
    # Worker checkpoints: schedule once, for the initial worker run only
    # (repair continuations pass a prompt and do not repeat nudges). The
    # schedule is anchored to the effective clock after MCP discovery, using
    # the seconds of work left before the worker's wrap floor.
    self.nudge_active = False
    if self.nudge_enabled and self.nudge_plan is None and prompt is None:
      self.nudge_plan = worker_nudge_plan(
          self.remaining(), self.work_reserve()
      )
      self.nudge_active = True
    # head: the text of an answer cut off at the output limit
    nudges, head, tool_rounds = 0, "", 0
    while True:
      left = self.remaining()
      if left <= self.until:
        return await self.finish("Time is almost up.")
      if (
          self.max_tool_rounds is not None
          and tool_rounds >= self.max_tool_rounds
      ):
        return await self.finish(
            "Inspection limit reached.",
            prompt=(
                "You have reached the inspection limit. Stop inspecting now"
                " and reply with your verdict: PASS if every requirement holds"
                " and every check is verified; otherwise a numbered list of the"
                " remaining gaps (requirement, evidence, fix)."
            ),
        )
      if self.nudge_active:
        # Appends a due checkpoint as a user message (not a model/tool turn);
        # the next complete() call below carries it to the model.
        await self.check_worker_nudges(tool_rounds)
      try:
        reply = await self.complete(head=head)
      except OutOfTime:
        return await self.finish(
            "Time is almost up, and the model is not answering."
        )
      # what it streamed is the answer if the summary call fails too
      except CutOff:
        return await self.finish("Time is almost up.")
      arguments = [parse_arguments(call) for call in reply.calls.values()]
      if reply.text or reply.calls:
        # A turn with neither (its output went to hidden reasoning, or a content
        # filter stopped it) is not sent back: endpoints refuse an assistant
        # message with null content and no tool calls.
        self.messages.append(reply.message())
      text = visible(head + reply.text)
      if text:
        self.last_text = text
        if self.update_final:
          self.session.final_message = text
      if not reply.calls:
        if visible(reply.text) and reply.finish == "length":
          # cut off at the output limit: ask for the rest, and reset the
          # empty-turn count
          nudges, head = 0, head + reply.text
          self.messages.append({
              "role": "user",
              "content": (
                  f"Your reply was cut off at the {self.max_output}-token"
                  " output limit. Continue where it stopped, and put long"
                  " content in files with write_file rather than in a reply."
              ),
          })
          continue
        if visible(reply.text) or nudges >= 2:
          self.nudge_active = False  # run finished; a repair turn re-arms nothing
          return text or self._fallback_text()
        nudges += 1  # only consecutive empty turns end the run
        self.messages.append({
            "role": "user",
            "content": (
                "Continue the task; when it is done, answer with "
                "your summary of the deliverables."
                if self.update_final
                else "Continue the check; when it is done, reply with PASS or"
                " a numbered list of gaps."
            ),
        })
        continue
      nudges, head = 0, ""
      tool_rounds += 1
      outputs: list[tuple[str, str]] = []
      for call, args in zip(reply.calls.values(), arguments):
        result = (
            await self.run_tool(call["name"], args)
            if isinstance(args, dict)
            else args
        )
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit; write"
              " large files in parts."
          )
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
        outputs.append((call["name"], result))
      left = self.remaining()
      note = f"\n[{max(0, int(left // 60))} minutes left]"
      if self.mirror_results and outputs:
        # Local-dev shim: a text copy of this round's outputs, for endpoints
        # that replay role:"tool" messages as empty (see mirror_tool_results).
        mirrored = [
            f"[{index}] {name}:\n{clip(result, MIRROR_RESULT_CHARS)}"
            for index, (name, result) in enumerate(outputs, 1)
        ]
        self.messages.append({
            "role": "user",
            "content": MIRROR_HEADER + "\n\n" + "\n\n".join(mirrored) + note,
        })
      else:
        self.messages[-1]["content"] += note
      if self.prompt_tokens > self.compact_at():
        await self.compact()

  async def _checkpoint_preflight(self) -> dict[str, Any] | None:
    """Runs deterministic preflight for a due worker checkpoint nudge.

    Builds the manifest from the current plan + instruction fallback (no
    `plan:` notes are logged again) and runs the real checker in the task
    container. Checker/manifest problems are logged as
    `worker: nudge preflight unavailable: <detail>` and return None so the
    caller keeps the plain nudge; cancellation still propagates.

    Returns:
      Summary from `checkpoint_preflight_summary`, or None when unavailable.
    """
    if not self.features["preflight"]:
      await self.session.log(
          "worker: nudge preflight unavailable: preflight disabled"
          " (DISABLE_PREFLIGHT=1)"
      )
      return None
    task_started = (
        self.task_started
        if self.task_started is not None
        else time.time() - 60.0
    )
    try:
      manifest = build_manifest(self.session, self.plan, task_started)
      result = await run_preflight(self.session, manifest, self.budget)
    except taskbridge.Cancelled:
      raise
    except Exception as exc:  # pylint: disable=broad-except
      await self.session.log(
          f"worker: nudge preflight unavailable:"
          f" {type(exc).__name__}: {clip(str(exc), 300)}"
      )
      return None
    summary = checkpoint_preflight_summary(result)
    if summary is None or summary.get("available") is False:
      detail = (
          str(summary.get("detail"))
          if isinstance(summary, dict) and summary.get("detail")
          else "preflight returned no usable result"
      )
      await self.session.log(
          f"worker: nudge preflight unavailable: {clip(detail, 400)}"
      )
      return None
    return summary

  async def check_worker_nudges(self, tool_rounds: int) -> bool:
    """Appends a due worker checkpoint nudge as a user message.

    A checkpoint is due at 45% / 65% of the worker's work allocation or at
    20 / 40 tool rounds, whichever comes first. At most one nudge is appended
    per check (the latest due checkpoint with enough work time left before
    the wrap deadline); due checkpoints that would land too close to the
    deadline are skipped. For the chosen nudge, when CHECKPOINT_PREFLIGHT is
    on (and preflight is enabled) and at least
    CHECKPOINT_PREFLIGHT_MIN_REMAINING_SEC remain, the deterministic preflight
    runs first and its counts/failures are folded into the message; if it is
    unavailable the plain nudge is kept and logged. Nudges are logged as
    `worker: nudge ...`, are user messages like the wrap-up prompt, and do not
    count as tool/model turns. Each checkpoint is fired and preflighted at
    most once.

    Args:
      tool_rounds: Tool-call rounds completed so far in this worker run.

    Returns:
      True if a nudge was appended to the conversation.
    """
    if not self.nudge_enabled or not self.nudge_active or self.nudge_plan is None:
      return False
    current = self.remaining()
    elapsed = max(0.0, self.nudge_plan["start_remaining"] - current)
    due = worker_nudge_due(self.nudge_plan, elapsed, tool_rounds, current)
    if not due:
      return False
    for item in due:
      self.nudge_plan["fired"][item["index"]] = True
    chosen = select_worker_nudge(due)["chosen"]
    message = chosen["message"] if chosen is not None else None
    if (
        chosen is not None
        and self.checkpoint_preflight
        and current >= CHECKPOINT_PREFLIGHT_MIN_REMAINING_SEC
    ):
      summary = await self._checkpoint_preflight()
      if summary is not None:
        # Recompute remaining work after the (possibly slow) preflight so the
        # minutes and work_left in the message/log stay accurate.
        after = self.remaining()
        chosen = {
            **chosen,
            "work_left": max(0.0, after - self.work_reserve()),
        }
        message = compose_nudge_message(
            chosen["kind"], chosen["work_left"], summary
        )
        await self.session.log(
            f"worker: nudge preflight: {summary['pass']} pass,"
            f" {summary['fail']} fail, {summary['warn']} warn"
        )
    if chosen is not None and message:
      self.messages.append({"role": "user", "content": message})
    for item in due:
      appended = chosen is not None and item["index"] == chosen["index"]
      detail = f": {clip(message, 160)}" if appended and message else ""
      work_left = (
          chosen["work_left"]
          if appended and chosen is not None
          else item["work_left"]
      )
      await self.session.log(
          f"worker: nudge {item['kind']}"
          f" {'appended' if appended else 'skipped'}"
          f" (tool_rounds={tool_rounds}, work_left={int(work_left)}s)"
          + detail
      )
    return chosen is not None

  async def finish(self, why: str, prompt: str | None = None) -> str:
    """Prompts the model for a final summary or verdict without tools.

    The wrap-up call gets at most WRAP_UP_SEC and stops at `self.stop` seconds
    remaining, so later stages (or final composition) still have time.

    Args:
      why: Reason string for the default wrap-up prompt.
      prompt: Explicit wrap-up prompt, overriding the role's default.

    Returns:
      The final text, or the role's fallback text when the call fails.
    """
    self.nudge_active = False  # wrapping up: stop checking worker checkpoints
    left = self.remaining()
    if left <= max(MIN_MODEL_SEC, self.stop + 2.0):
      return self._fallback_text()
    self.messages.append({
        "role": "user",
        "content": prompt if prompt is not None else self.wrap_prompt(why),
    })
    # stop at `self.stop`, and use at most WRAP_UP_SEC
    timeout = min(WRAP_UP_SEC, max(5.0, left - self.stop))
    reserve = max(0.0, left - timeout)
    try:
      text = visible(
          (
              await self.complete(tool_choice="none", reserve=reserve, head="")
          ).text
      )
    except (CutOff, openai.OpenAIError, OutOfTime):
      text = ""
    if text:
      self.last_text = text
      if self.update_final:
        self.session.final_message = text
    return text or self._fallback_text()

  async def discover_mcp(self) -> dict[str, tuple[MCPServer, dict[str, Any]]]:
    """Connects to the task's MCP servers and registers all their tools.

    Servers are started concurrently (bounded) inside a total discovery
    budget; a dead, slow or invalid server is logged and skipped, never fatal.

    Returns:
      Mapping of unique function name to (server, tool definition).
    """
    specs = list(self.session.mcp_servers)
    if not specs:
      return {}
    deadline = time.monotonic() + MCP_DISCOVERY_BUDGET_SEC
    semaphore = asyncio.Semaphore(MCP_DISCOVERY_CONCURRENCY)

    async def start_one(spec: Any):
      try:
        server = MCPServer(self.session, spec)
      except (KeyError, TypeError, ValueError) as exc:
        return None, "invalid MCP server spec: " + str(exc)
      async with semaphore:
        remaining = deadline - time.monotonic()
        if remaining <= 0.5:
          return server, (
              f"discovery budget ({MCP_DISCOVERY_BUDGET_SEC:.0f}s) exhausted"
          )
        timeout = min(MCP_SERVER_TIMEOUT_SEC, remaining)
        try:
          await asyncio.wait_for(server.start(), timeout)
        except taskbridge.Cancelled:
          raise
        except asyncio.TimeoutError:
          return server, f"timed out after {timeout:.0f}s"
        except (
            taskbridge.TaskError,
            taskbridge.MCPError,
            OSError,
            RuntimeError,
            ValueError,
        ) as exc:
          return server, str(exc)
        except Exception as exc:  # pylint: disable=broad-except
          return server, f"{type(exc).__name__}: {exc}"
      return server, None

    results = await asyncio.gather(*(start_one(spec) for spec in specs))
    pool: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    for server, error in results:
      if server is None:
        await self.session.log(f"MCP server skipped: {clip(str(error), 300)}")
        continue
      if error is not None:
        await self.session.log(
            f"MCP server {server.name} unavailable: {clip(str(error), 300)}"
        )
        continue
      for tool_def in server.tools:
        name = re.sub(
            r"[^A-Za-z0-9_-]", "_", f"{server.name}__{tool_def['name']}"
        )
        pool[unique_name(name, pool)] = (server, tool_def)
      await self.session.log(
          f"MCP server {server.name}: {len(server.tools)} tools"
      )
    return pool

  async def connect_mcp(self) -> str:
    """Registers this role's MCP tools and returns the system-prompt section.

    The worker sees every tool. A verifier reuses the worker's discovered
    registry and only gets tools whose names do not look mutating; mutating
    tools are also refused in `mcp_call`/direct dispatch (defense in depth).
    Small catalogs are exposed directly as OpenAI functions; for larger tool
    sets the prompt lists names and `mcp_find`/`mcp_call` are added.

    Returns:
      The system-prompt section describing the available MCP tools.
    """
    if self.mcp_pool is None:
      self.mcp_pool = await self.discover_mcp()
    hidden: list[str] = []
    allowed: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    for name, (server, tool_def) in self.mcp_pool.items():
      if self.read_only and is_mutating(tool_def.get("name") or name):
        hidden.append(name)
      else:
        allowed[name] = (server, tool_def)
    if hidden:
      listed = ", ".join(hidden[:12]) + (" ..." if len(hidden) > 12 else "")
      await self.session.log(
          f"MCP read-only filter for {self.role}: hid {len(hidden)} mutating"
          f" tool(s): {listed}"
      )
    self.mcp = allowed
    if not self.mcp:
      return ""
    functions = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": (tool_def.get("description") or tool_def["name"])[
                    :1024
                ],
                "parameters": (
                    {
                        k: v
                        for k, v in (tool_def.get("inputSchema") or {}).items()
                        if k != "$schema"
                    }
                    or {"type": "object", "properties": {}}
                ),
            },
        }
        for name, (_, tool_def) in self.mcp.items()
    ]
    if (
        len(json.dumps(functions)) <= DIRECT_MCP_CHARS
        and len(self.tools) + len(functions) <= MAX_TOOLS
    ):
      self.tools += functions
      return MCP_DIRECT
    self.tools += MCP_TOOLS
    servers: dict[str, list[str]] = {}
    for name, (server, _) in self.mcp.items():
      servers.setdefault(server.name, []).append(name)
    return MCP_CATALOG.format(
        catalog="\n".join(
            f"{s}: {', '.join(names)}" for s, names in servers.items()
        )
    )

  def find_mcp(self, query: str) -> str:
    """Finds MCP tools matching `query` and formats their schemas.

    Returns as many matching tool schemas as fit within `TOOL_RESULT_CHARS`
    (always at least one, without truncating any individual schema).

    Args:
      query: Tool name or search keywords.

    Returns:
      Formatted descriptions and JSON parameter schemas of matching tools.
    """
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item):
      name, (_, t) = item
      text = f"{name} {t.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [
        item
        for item in sorted(self.mcp.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return (
          f"no tool matches {query!r}; the names are listed in the system"
          " prompt"
      )
    found = [
        f"{name}: {(t.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(t.get('inputSchema') or {})}"
        for name, (_, t) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > TOOL_RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  async def complete(
      self,
      tool_choice: str = "auto",
      reserve: float | None = None,
      head: str | None = None,
  ) -> Reply:
    """Streams one model completion with retries and context-limit recovery.

    Stops streaming when `reserve` seconds remain on the effective budget (the
    role's wrap threshold, or its wrap-up floor). Automatically adapts token
    limit parameters, shrinks output ceilings, or compacts the conversation
    when the endpoint reports a context-length error.

    Args:
      tool_choice: OpenAI `tool_choice` value (`"auto"` or `"none"`).
      reserve: Seconds remaining at which to cut off the call.
      head: Prefix text from a prior length-truncated reply, if continuing.

    Returns:
      The completed `Reply` object.

    Raises:
      OutOfTime: If a transient error occurs and there is not enough time left
        to wait and retry.
      CutOff: If the response is still streaming when `reserve` is reached.
      openai.APIError: If a non-retryable API error occurs or retries are
        exhausted.
      StreamCut: If every stream, retries included, ends without a finish
        reason.
    """
    reserve = self.work_reserve() if reserve is None else reserve
    waits = iter(RETRY_WAITS)
    while True:
      try:
        reply = await self.stream(self.messages, tool_choice, reserve, head)
        if reply.finish is None:
          raise StreamCut("the stream ended without a finish reason")
        await self.record(reply)
        return reply
      except openai.APIStatusError as exc:
        if exc.status_code == 400 and await self.remedy(str(exc)):
          continue
        if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
          raise
        failure = exc
      except StreamBadRequest as exc:
        if await self.remedy(str(exc)):
          continue
        raise
      # a connection error, a timeout, or a stream that errored or ended early
      except (openai.APIError, StreamCut) as exc:
        failure = exc
      wait = next(waits, None)
      if wait is None:
        raise failure
      left = self.remaining()
      # A provider's Retry-After (free models return multi-hour 429s) is
      # honored only when it fits before the reserve; never sleep past it.
      hint = retry_after_seconds(failure)
      if hint is not None:
        wait = max(wait, hint)
      if left - wait < reserve:
        await self.session.log(
            f"{self.role}: model call failed ({clip(str(failure), 300)}); no"
            f" time left to wait {wait:.0f}s"
        )
        raise OutOfTime(str(failure)[:300]) from failure
      await self.session.log(
          f"{self.role}: model call failed ({clip(str(failure), 300)}); again"
          f" in {wait:.0f}s"
      )
      await asyncio.sleep(wait)

  async def remedy(self, error: str) -> bool:
    """Adjusts request parameters for the next call after a bad request.

    Args:
      error: The error message returned by a 400 response or stream failure.

    Returns:
      True if the request parameters were adjusted and the call can be retried.
    """
    if CONTEXT_FULL.search(error):
      # The conversation does not fit. Try in this order:
      # 1. fewer output tokens, when the error shows that alone makes room
      #    (restored as the prompt shrinks);
      # 2. compact() what the model has already read;
      # 3. fewer output tokens anyway, when the error did not give the
      #    prompt's size;
      # 4. cut_unread(), the tool results the model has not read yet.
      sent, measured = self.max_output, self.learn_context(error)
      if (
          measured
          and self.room() >= MIN_OUTPUT
          and self.output_limit() < sent
      ):
        return True
      return bool(
          await self.compact(force=True)
          or (not measured and self.output_limit() < sent)
          or self.cut_unread()
      )
    return (
        self.use_responses(error)
        or self.use_max_tokens(error)
        or self.drop_effort(error)
        or self.shrink_output(error)
    )

  def use_responses(self, error: str) -> bool:
    """Switches to the Responses API if a Chat Completions 400 points there.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if calls now go to the Responses API.
    """
    if self.responses or not RESPONSES_ONLY.search(error):
      return False
    self.responses = True
    return True

  def use_max_tokens(self, error: str) -> bool:
    """Switches to `max_tokens` if `error` rejects `max_completion_tokens`.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if the token limit parameter was switched to `max_tokens`.
    """
    if (
        self.token_limit != "max_completion_tokens"
        or "max_completion_tokens" not in error
        or not UNSUPPORTED.search(error)
    ):
      return False
    self.token_limit = "max_tokens"
    return True

  def drop_effort(self, error: str) -> bool:
    """Stops sending `reasoning_effort` once an endpoint refuses it.

    A model without reasoning, or a server that does not know the parameter,
    answers `400` naming it (`reasoning.effort` on the Responses API).

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `reasoning_effort` was being sent and is now dropped.
    """
    if not self.effort or not re.search(r"reasoning[._]effort", error):
      return False
    self.effort = {}
    return True

  def shrink_output(self, error: str) -> bool:
    """Lowers `output_ceiling` when `error` indicates a smaller output limit.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `output_ceiling` was reduced, else `False`.
    """
    if UNSUPPORTED.search(error):
      return False
    limit = re.search(r"(\d+)\s*\(exclusive\)", error)
    stated = re.search(
        r"at most (\d+)|(\d+), which is the maximum|maximum (?:allowed"
        r" )?(?:number of )?(?:output|"
        r"completion) tokens (?:is |of )?(\d+)",
        error,
        re.I,
    )
    if limit:
      new = int(limit.group(1)) - 1
    elif stated:
      new = int(next(g for g in stated.groups() if g))
    elif re.search(
        r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I
    ):
      new = self.max_output // 2
    else:
      return False
    if new >= self.max_output or new < MIN_OUTPUT:
      return False
    self.output_ceiling = new
    return True

  def learn_context(self, error: str) -> bool:
    """Extracts context window and prompt token counts from `error`.

    Args:
      error: Error message string from a context-length `APIStatusError`.

    Returns:
      `True` if both `context_window` and `prompt_tokens` are now known.
    """
    window, prompt = WINDOW_RE.search(error), PROMPT_RE.search(error)
    if window:
      self.context_window = int(next(g for g in window.groups() if g))
    if prompt:
      self.prompt_tokens = int(next(g for g in prompt.groups() if g))
    return bool(prompt and self.context_window)

  def room(self) -> int | None:
    """Returns remaining output token capacity in the known context window.

    Returns:
      Available tokens beside the prompt, or `None` if the window size is
      unknown.
    """
    return (
        self.context_window - self.prompt_tokens - CONTEXT_MARGIN
        if self.context_window
        else None
    )

  def output_limit(self) -> int:
    """Computes the max output tokens to request on the next completion call.

    Returns:
      `output_ceiling`, clamped down to `room()` when known (never below
      `MIN_OUTPUT`).
    """
    room = self.room()
    return (
        self.output_ceiling
        if room is None
        else max(MIN_OUTPUT, min(self.output_ceiling, room))
    )

  def compact_at(self) -> int:
    """Returns the prompt token threshold at which to trigger compaction.

    `COMPACT_AT_TOKENS` is honored when the context window is known (from
    CONTEXT_WINDOW or a context-full error), clamped down so that the output
    ceiling still fits beside the prompt in the window. This lets an operator
    set a low compaction threshold (e.g. 150k) even on a 4M-token window.

    Returns:
      The prompt token threshold for compaction.
    """
    if not self.context_window:
      return COMPACT_AT_TOKENS
    room = min(self.output_ceiling, self.context_window // 2)
    affordable = self.context_window - room - CONTEXT_MARGIN
    return max(MIN_OUTPUT, min(COMPACT_AT_TOKENS, affordable))

  def estimate_prompt_tokens(self) -> int:
    """Estimates prompt token count at four JSON characters per token.

    Skips `output_items`, which repeat a Responses API turn's text and calls
    plus encrypted reasoning whose length does not track its token count.

    Returns:
      Estimated number of tokens in `self.messages`.
    """
    return (
        sum(
            len(json.dumps({k: v for k, v in m.items() if k != "output_items"}))
            for m in self.messages
        )
        // 4
    )

  async def stream(
      self,
      messages: list[dict[str, Any]],
      tool_choice: str,
      reserve: float,
      head: str | None = None,
  ) -> Reply:
    """Streams one chat completion call until `reserve` seconds remain.

    If `head` is provided and the stream is cut off or cancelled, updates
    `self.session.final_message` with `visible(head + reply.text)`.

    Args:
      messages: Conversation message list to send.
      tool_choice: OpenAI `tool_choice` setting (`"auto"` or `"none"`).
      reserve: Seconds remaining on the effective budget at which to cut off.
      head: Prefix text from an earlier truncated response, or `None`.

    Returns:
      The accumulated `Reply` instance.

    Raises:
      CutOff: If the stream times out at `remaining() - reserve`.
      asyncio.CancelledError: If the task is cancelled during streaming.
    """
    left = self.remaining()
    self.max_output = self.output_limit()
    reply = Reply()

    async def read():
      if self.responses:
        await self.respond(reply, messages, tool_choice)
        return
      stream = await client.chat.completions.create(
          model=self.model,
          messages=marked(messages, self.model),
          tools=self.tools,
          tool_choice=tool_choice,
          stream=True,
          stream_options={"include_usage": True},
          **self.effort,
          **{self.token_limit: self.max_output},
      )
      async for chunk in stream:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merged(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call(part)

    try:
      await asyncio.wait_for(
          read(), None if left is None else max(0.05, left - reserve)
      )
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      if head is not None:
        self.session.final_message = (
            visible(head + reply.text) or self.session.final_message
        )
      if isinstance(exc, asyncio.CancelledError):
        raise
      raise CutOff() from None
    except openai.APIError as exc:
      # the SDK raises an error sent inside a chat stream as an APIError
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc
    for n, call in reply.calls.items():
      call["id"] = call["id"] or f"call_{n}_{len(self.messages)}"
      # some open models leak chat-template tokens into it
      call["name"] = call["name"].split("<|")[0].strip()
    return reply

  async def respond(
      self, reply: Reply, messages: list[dict[str, Any]], tool_choice: str
  ) -> None:
    """Streams a single Responses API call into `reply`.

    Keeps the conversation in Chat Completions format and converts it on each
    call via `response_input`. Because `store=False`, each response's output
    items (including encrypted reasoning) are saved and echoed back on
    subsequent turns. If the stream ends before `response.completed` or
    `response.incomplete`, `reply.finish` remains `None` so the call is retried.

    Args:
      reply: The `Reply` to populate as events arrive.
      messages: Conversation message list to send.
      tool_choice: `"auto"` or `"none"`.

    Raises:
      StreamCut: If the stream reports a transient error.
      StreamBadRequest: If the stream reports a non-retryable bad request.
    """
    effort = self.effort.get("reasoning_effort")
    stream = await client.responses.create(
        model=self.model,
        input=response_input(messages),
        tools=[
            {"type": "function", **t["function"], "strict": False}
            for t in self.tools
        ],
        tool_choice=tool_choice,
        stream=True,
        store=False,
        include=["reasoning.encrypted_content"],
        max_output_tokens=self.max_output,
        **({"reasoning": {"effort": effort}} if effort else {}),
    )
    async for event in stream:
      kind = getattr(event, "type", "")
      if kind == "response.output_text.delta":
        reply.text += event.delta or ""
      elif kind in ("error", "response.failed"):
        raise stream_error(
            getattr(getattr(event, "response", None), "error", None) or event
        )
      elif kind in ("response.completed", "response.incomplete"):
        done = event.response
        items = [i.model_dump(exclude_none=True) for i in done.output or []]
        reply.extra = {"output_items": items}
        reply.text = "".join(
            part.get("text", "")
            for item in items
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        )
        for item in items:
          if item.get("type") == "function_call":
            reply.calls[len(reply.calls)] = {
                "id": item.get("call_id") or "",
                "name": item.get("name") or "",
                "arguments": item.get("arguments") or "",
                "extra": {},
                "function_extra": {},
            }
        reply.usage = chat_usage(done.usage)
        reason = getattr(done.incomplete_details, "reason", None)
        if kind == "response.completed":
          reply.finish = "tool_calls" if reply.calls else "stop"
        else:
          reply.finish = reason if reason == "content_filter" else "length"

  async def record(self, reply: Reply) -> None:
    """Updates `prompt_tokens` from `reply` and reports token usage.

    Args:
      reply: Completed `Reply` from `stream()`.
    """
    if reply.usage is None:
      self.prompt_tokens = self.estimate_prompt_tokens()
      return
    self.prompt_tokens = reply.usage.prompt_tokens or 0
    await self.report(reply)

  async def report(self, reply: Reply) -> None:
    """Reports token usage from `reply` to the evaluator session if present.

    Args:
      reply: Completed `Reply` whose `usage` should be reported.
    """
    usage = reply.usage
    if usage is None:
      return
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    await self.session.usage(
        self.model, usage.prompt_tokens or 0, usage.completion_tokens or 0, cached
    )

  async def run_tool(self, name: str, args: dict[str, Any]) -> str:
    """Dispatches a tool call by `name` and returns its clipped text output.

    Verifiers are read-only: file-writing tools are refused even if a model
    hallucinates them, and mutating MCP tools are refused in both the direct
    and catalog paths.

    Args:
      name: Tool function name (`bash`, `read_file`, `write_file`, `edit_file`,
        `record_plan`, `mcp_find`, `mcp_call`, or a direct MCP tool name).
      args: Parsed tool arguments dictionary.

    Returns:
      The tool output or error string.
    """
    if self.read_only and name in ("write_file", "edit_file", "record_plan"):
      return (
          f"error: the {self.role} is read-only; {name} is not available"
      )
    if name == "record_plan" and not self.features["plan"]:
      return (
          "error: record_plan is disabled for this run"
          " (ablation DISABLE_PLAN=1); answer or use the other tools"
      )
    await self.session.log(f"{self.role}: {name} {preview_args(args)}")
    try:
      if name == "mcp_call":
        name, args = str(args.get("tool", "")), args.get("arguments") or {}
        args = json.loads(args) if isinstance(args, str) else args
        if not isinstance(args, dict):
          return "error: mcp_call arguments must be a JSON object"
        if name not in self.mcp:
          if self.read_only and name in (self.mcp_pool or {}):
            raw = self.mcp_pool[name][1].get("name") or name
            if is_mutating(raw):
              return (
                  "error: this verifier is read-only; that app tool changes"
                  " app state and is not available"
              )
          return f"error: no tool named {name!r}; use mcp_find"
      if name in self.mcp:
        server, tool_def = self.mcp[name]
        if self.read_only and is_mutating(tool_def.get("name") or name):
          return (
              "error: this verifier is read-only; that app tool changes app"
              " state and is not available"
          )
        return clip(await self.call_mcp(server, tool_def["name"], args))
      if name == "mcp_find":
        return self.find_mcp(str(args.get("query", "")))
      if name == "record_plan":
        return await self.record_plan(args)
      handler = {
          "bash": self.bash,
          "read_file": self.read_file,
          "write_file": self.write_file,
          "edit_file": self.edit_file,
      }.get(name)
      return (
          clip(await handler(**args))
          if handler
          else f"error: there is no tool named {name}"
      )
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  async def call_mcp(
      self, server: MCPServer, tool_name: str, args: dict[str, Any]
  ) -> str:
    """Calls one MCP tool, clamping its timeout to this role's phase budget."""
    left = self.remaining()
    cap = max(5, min(300, int(left - self.work_reserve())))
    original = server.timeout_sec
    server.timeout_sec = min(original, cap)
    try:
      return await server.call(tool_name, args)
    finally:
      server.timeout_sec = original

  async def record_plan(self, args: dict[str, Any]) -> str:
    """Stores the worker's structured plan without touching the filesystem.

    Args:
      args: Parsed `record_plan` arguments (deliverables, approach, ...).

    Returns:
      `"plan recorded"`, or an error string for malformed arguments.
    """
    if self.read_only:
      return f"error: the {self.role} is read-only; record_plan is not available"
    if not self.features["plan"]:
      return (
          "error: record_plan is disabled for this run"
          " (ablation DISABLE_PLAN=1); answer or use the other tools"
      )
    plan = args.get("plan") if isinstance(args.get("plan"), dict) else args
    if not isinstance(plan, dict):
      return "error: record_plan expects an object with a deliverables list"
    self.plan = plan
    # Dry-run the same normalization the manifest will use so the worker is
    # told right away when its paths were corrected (reconciled to a task
    # statement path, or archive members flattened onto an archive). Plans
    # with no instruction paths keep the plain "plan recorded" answer.
    workdir = self.session.workdir or "/"
    instruction_paths, _fallback = instruction_manifest_paths(
        self.session.instruction or "", workdir
    )
    _entries, notes = normalize_plan_deliverables(
        plan, workdir, instruction_paths
    )
    try:
      summary = json.dumps(plan, ensure_ascii=False)
    except (TypeError, ValueError):
      summary = repr(plan)
    await self.session.log(f"{self.role}: plan recorded: {clip(summary, 1000)}")
    feedback = "".join(
        f"; note: {text}"
        for text in (format_record_plan_note(note) for note in notes)
        if text
    )
    return "plan recorded" + feedback

  def path(self, path: str) -> str:
    """Resolves `path` relative to `self.session.workdir` if not absolute.

    Args:
      path: Absolute or workdir-relative file path.

    Returns:
      The resolved container path string.
    """
    return (
        path
        if path.startswith("/")
        else posixpath.join(self.session.workdir, path)
    )

  async def bash(self, command: str, timeout_sec: int = 120) -> str:
    """Executes `command` with bash in the task container.

    Args:
      command: Shell command string to run.
      timeout_sec: Timeout in seconds, cut to end at this role's wrap threshold
        so a command never eats the next stage's budget.

    Returns:
      Formatted exit code and command output string.
    """
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.remaining()
    cap = min(cap, max(1, int(left - self.work_reserve())))
    result = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 120, cap)
    )
    note = " (timed out)" if result.get("timed_out") else ""
    return (
        "exit code"
        f" {result['exit_code']}{note}\n{result['output'] or '(no output)'}"
    )

  async def read_file(
      self,
      path: str,
      offset: int | None = None,
      limit: int | None = None,
  ) -> str:
    """Reads a UTF-8 text file from `path` in the task container.

    Use `offset`/`limit` to page through long files instead of loading them
    whole. `offset` is 1-based; `limit` counts lines.

    Args:
      path: File path inside the task container.
      offset: First line to return (1-based), or None for the start.
      limit: Maximum number of lines to return, or None for all.

    Returns:
      Decoded file contents, or a notice if the file is binary or empty.
    """
    data = await self.session.read_file(self.path(path))
    if b"\0" in data[:8192]:
      return (
          f"{path} is a binary file ({len(data)} bytes); inspect it with bash"
          " (python3, unzip -l, ...)"
      )
    text = data.decode("utf-8", "replace")
    if offset is None and limit is None:
      return text or "(empty file)"
    lines = text.splitlines(keepends=True)
    try:
      start = max(0, int(offset) - 1) if offset is not None else 0
    except (TypeError, ValueError):
      start = 0
    try:
      count = max(1, int(limit)) if limit is not None else len(lines)
    except (TypeError, ValueError):
      count = len(lines)
    chunk = "".join(lines[start : start + count])
    if not chunk:
      return (
          f"(no lines at offset {start + 1}; the file has {len(lines)}"
          " line(s))"
      )
    end = min(start + count, len(lines))
    if start > 0 or end < len(lines):
      chunk += (
          f"\n[... lines {start + 1}-{end} of {len(lines)}; use offset/limit"
          " for more ...]"
      )
    return chunk

  async def write_file(
      self, path: str, content: str, append: bool = False
  ) -> str:
    """Writes or appends `content` to `path` in the task container.

    Args:
      path: Destination file path inside the task container.
      content: Text content to write.
      append: Whether to append to the file instead of overwriting.

    Returns:
      Confirmation string with the resulting file size in bytes.
    """
    size = await self.session.write_file(
        self.path(path), content, append=bool(append)
    )
    return f"{path} now holds {size} bytes"

  async def edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    """Replaces `old_text` with `new_text` in `path` inside the task container.

    Args:
      path: Target file path inside the task container.
      old_text: Substring to search for.
      new_text: Replacement string.
      replace_all: Whether to replace all occurrences instead of requiring one.

    Returns:
      Confirmation string or an error message if `old_text` is missing or
      ambiguous.
    """
    text = (await self.session.read_file(self.path(path))).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return f"error: old_text was not found in {path}"
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {path}; add context to make"
          " it unique, or set replace_all"
      )
    await self.session.write_file(
        self.path(path),
        text.replace(old_text, new_text, -1 if replace_all else 1),
    )
    return f"replaced {count if replace_all else 1} occurrence(s) in {path}"

  def unread(self) -> list[dict[str, Any]]:
    """Returns tool result messages appended after the last assistant turn.

    Returns:
      List of unread `"tool"` role message dictionaries.
    """
    last = max(
        (n for n, m in enumerate(self.messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in self.messages[last:] if m["role"] == "tool"]

  async def compact(self, force: bool = False) -> bool:
    """Compacts conversation history without modifying unread tool results.

    First truncates older read tool outputs (keeping `KEEP_RECENT_RESULTS`
    unless `force` is `True`). If that is insufficient, summarizes older turns
    via a model call. Claude's thinking blocks stay on the kept turns: a block's
    signature does not depend on the turns before it, and Claude refuses a tool
    loop whose newest turn lost its block.

    Args:
      force: Whether compaction was triggered by a context-full error.

    Returns:
      `True` if any tool results were truncated or turns were summarized.
    """
    unread = {id(m) for m in self.unread()}
    results = [
        (n, m) for n, m in enumerate(self.messages) if m["role"] == "tool"
    ]
    # with `force`, the endpoint's own count of the prompt wins when it is
    # larger: the estimate can run low
    cuts, size = [], max(
        self.estimate_prompt_tokens(), self.prompt_tokens if force else 0
    )
    for n, m in results if force else results[:-KEEP_RECENT_RESULTS]:
      if force and self.context_window and size <= self.compact_at():
        break
      if len(m["content"]) > 600 and id(m) not in unread:
        size -= (len(m["content"]) - 400) // 4
        m["content"] = (
            m["content"][:400]
            + "\n[... removed to save context; run the tool again if needed"
            " ...]"
        )
        cuts.append(n)
    if cuts:
      await self.session.log(f"context: cut {len(cuts)} old tool results")
      self.prompt_tokens = self.estimate_prompt_tokens()
      if (
          not force
          or not self.context_window
          or self.prompt_tokens <= self.compact_at()
      ):
        return True
    cut = len(self.messages) - 6
    # the kept turns must not start with tool results whose call was replaced by
    # the notes
    while cut > 3 and self.messages[cut]["role"] == "tool":
      cut -= 1
    if cut < 10:  # too few turns to be worth a notes call
      return bool(cuts)
    try:
      notes = await self.stream(
          self.messages[:cut] + [{"role": "user", "content": SUMMARY_PROMPT}],
          "none",
          self.until,
      )
    except (openai.APIError, StreamCut, asyncio.TimeoutError) as exc:
      await self.session.log(
          f"context: notes failed ({str(exc)[:200] or 'out of time'})"
      )
      return bool(cuts)
    await self.report(notes)
    if notes.finish is None:
      await self.session.log(
          "context: the notes were cut short, so the turns are kept"
      )
      return bool(cuts)
    text = visible(notes.text)
    if not text:
      await self.session.log(
          "context: the notes came back empty, so the turns are kept"
      )
      return bool(cuts)
    if notes.finish == "length":
      text += "\n[the notes were cut off at the output limit]"
    self.messages = (
        self.messages[:2]
        + [{
            "role": "user",
            "content": (
                "Your notes on the work so far (earlier "
                "turns were removed to save context):\n"
                + text
            ),
        }]
        + self.messages[cut:]
    )
    await self.session.log(f"context: replaced {cut - 2} messages with notes")
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True

  def cut_unread(self) -> bool:
    """Truncates unread tool results as a last resort when context is full.

    Clips each unread tool output exceeding `2 * UNREAD_KEEP` to an equal share
    of the remaining context window (or halves it when the window size is
    unknown).

    Returns:
      `True` if at least one unread tool result was shortened, else `False`.
    """
    unread = [m for m in self.unread() if len(m["content"]) > 2 * UNREAD_KEEP]
    if not unread:
      return False
    share = None
    if self.context_window:
      rest = (
          self.estimate_prompt_tokens()
          - sum(len(m["content"]) for m in unread) // 4
      )
      share = (self.compact_at() - rest) * 4 // len(unread)
    for m in unread:
      size = len(m["content"])
      # a share within 100 characters of the size would barely shrink it
      keep = size // 2 if share is None or share >= size - 100 else share
      m["content"] = clip(m["content"], max(UNREAD_KEEP, keep))
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True


# ===========================================================================
# Plan / manifest helpers
# ===========================================================================

# Deliverable directories and file extensions used for the no-plan fallback
# (generic, from the task text only; no task ids or answers).
DIRECTORY_ROOTS = (
    "/app/files",
    "/filesystem",
    "/app/output",
    "/app/tools/.apps_data",
)
DELIVERABLE_EXTS = frozenset({
    ".ifc", ".zip", ".docx", ".xlsx", ".pptx", ".pdf", ".py", ".json",
    ".csv", ".md", ".txt", ".html", ".htm", ".xml", ".yaml", ".yml",
    ".step", ".stp", ".stl", ".obj", ".dxf", ".dwg", ".sql", ".js", ".ts",
    ".c", ".cpp", ".h", ".sh", ".png", ".jpg", ".jpeg", ".svg", ".ipynb",
})
# Archive/office extensions whose path may be followed by member segments in
# a plan or task statement (e.g. `out/submission.zip/member.xlsx`). A nested
# path like that is a member of the archive, never a standalone deliverable.
ARCHIVE_MEMBER_EXTS = frozenset({".zip", ".docx", ".xlsx", ".pptx"})


def split_archive_member(path: str) -> tuple[str, str] | None:
  """Splits `<archive>/<member>` when an ancestor is an archive/office file.

  Args:
    path: POSIX path, absolute or relative.

  Returns:
    `(archive_path, member_path)` for the first path segment (other than the
    last) whose extension is in `ARCHIVE_MEMBER_EXTS`, else None. The member
    may itself contain slashes.
  """
  if not path:
    return None
  leading = "/" if path.startswith("/") else ""
  parts = [part for part in path.split("/") if part]
  for index in range(len(parts) - 1):
    if posixpath.splitext(parts[index])[1].lower() in ARCHIVE_MEMBER_EXTS:
      archive = leading + "/".join(parts[: index + 1])
      member = "/".join(parts[index + 1:])
      if archive and member:
        return archive, member
  return None
DIR_FORMATS = frozenset({"dir", "directory", "folder", "files"})
REFERENCE_MARKERS = (
    "/input/", "/inputs/", "/reference/", "/references/", "/spec/",
    "/specs/", "/fixture/", "/fixtures/", "/assets/", "/vendor/",
    "/templates/", "/data/", "/tmp/",
)
SYSTEM_ROOTS = (
    "/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc", "/opt", "/proc",
    "/sys", "/dev", "/run", "/var", "/boot", "/root", "/home", "/snap",
    "/nix", "/srv",
)
ABS_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+/?"
)


def resolve_work_path(workdir: str, raw: str) -> str:
  """Resolves a deliverable path against the task workdir (POSIX)."""
  raw = str(raw or "").strip()
  if not raw:
    return ""
  if not raw.startswith("/"):
    raw = posixpath.join(workdir or "/", raw)
  return posixpath.normpath(raw)


def extract_absolute_paths(text: str) -> list[str]:
  """Extracts absolute POSIX-looking paths from task text (URLs excluded)."""
  found: list[str] = []
  for match in ABS_PATH_RE.finditer(text or ""):
    raw = match.group(0).rstrip(".,;:!?")
    if raw and raw not in found:
      found.append(raw)
  return found


def reference_like(path: str, workdir: str) -> bool:
  """Returns whether `path` sits under a reference/input/spec-like directory.

  For paths inside the workdir the markers match the workdir-relative path,
  so a workdir that itself lives under e.g. `/tmp` does not taint every path.
  """
  normalized = path.rstrip("/") or "/"
  root = (workdir or "/").rstrip("/") or "/"
  lowered = normalized.lower()
  if root != "/" and (
      normalized == root or normalized.startswith(root + "/")
  ):
    lowered = ("/" + normalized[len(root):].lstrip("/")).lower()
  return any(marker in lowered for marker in REFERENCE_MARKERS)


def allowed_path_root(path: str, workdir: str) -> bool:
  """Returns whether `path` is in the workdir, a deliverable root, or /filesystem."""
  if any(path == root or path.startswith(root + "/") for root in SYSTEM_ROOTS):
    return False
  root = (workdir or "/").rstrip("/") or "/"
  if root != "/" and (path == root or path.startswith(root + "/")):
    return True
  return any(
      path == item or path.startswith(item + "/") for item in DIRECTORY_ROOTS
  )


def clean_string_list(value: Any) -> list[str]:
  """Returns non-empty strings from a list-like plan field."""
  if not isinstance(value, list):
    return []
  return [
      str(item)
      for item in value
      if isinstance(item, (str, int, float)) and str(item).strip()
  ]


def _plan_extra_fields(item: dict[str, Any], entry: dict[str, Any]) -> None:
  """Copies plan provenance fields (required_content, verification) through."""
  content = item.get("required_content")
  if isinstance(content, str) and content.strip():
    entry["required_content"] = content.strip()
  elif isinstance(content, list):
    cleaned = clean_string_list(content)
    if cleaned:
      entry["required_content"] = cleaned
  verification = item.get("verification")
  if isinstance(verification, str) and verification.strip():
    entry["verification"] = verification.strip()
  elif isinstance(verification, list):
    cleaned = clean_string_list(verification)
    if cleaned:
      entry["verification"] = cleaned


def _merge_plan_entries(target: dict[str, Any], extra: dict[str, Any]) -> None:
  """Merges a duplicate plan entry into `target` without losing fields."""
  for field in ("zip_members", "required_terms"):
    values = extra.get(field)
    if isinstance(values, list):
      have = target.setdefault(field, [])
      for value in values:
        if value not in have:
          have.append(value)
  for field in ("format", "verification"):
    if not target.get(field) and extra.get(field):
      target[field] = extra[field]
  if "required_content" not in target and extra.get("required_content"):
    target["required_content"] = extra["required_content"]


def _instruction_candidates(
    instruction_paths: list[str] | None, workdir: str
) -> list[str]:
  """Returns non-reference, deliverable-like instruction paths for matching."""
  out: list[str] = []
  for raw in instruction_paths or []:
    if not isinstance(raw, str) or not raw.strip():
      continue
    path = resolve_work_path(workdir, raw)
    if not path or path in out:
      continue
    if reference_like(path, workdir):
      continue
    # A nested archive member is not a standalone path candidate.
    if split_archive_member(path) is not None:
      continue
    ext = posixpath.splitext(path)[1].lower()
    if path not in DIRECTORY_ROOTS and ext not in DELIVERABLE_EXTS:
      continue
    out.append(path)
  return out


def choose_instruction_path(
    old: str, candidates: list[str]
) -> str | None:
  """Picks the instruction path to reconcile `old` to (same basename).

  Preference order, highest first:
    1. the candidate whose parent directory exists (when the harness process
       can see it; useful in local runs/tests, always false for the task
       container's `/filesystem` paths);
    2. the candidate file itself existing;
    3. the deepest parent folder (the real task folder adds path segments, so
       a shallow `/filesystem/output/...` typo loses to
       `/filesystem/<task>/output/...`);
    4. the longest shared directory prefix with `old`;
    5. instruction order.

  Args:
    old: Original plan deliverable path.
    candidates: Instruction paths sharing `old`'s basename.

  Returns:
    The chosen candidate, or None when `candidates` is empty.
  """
  if not candidates:
    return None
  old_dir = posixpath.dirname(old)

  def score(item: tuple[int, str]) -> tuple[int, int, int, int, int]:
    index, candidate = item
    parent = posixpath.dirname(candidate)
    depth = len([part for part in parent.split("/") if part])
    shared = 0
    for left, right in zip(old_dir.split("/"), parent.split("/")):
      if left != right:
        break
      shared += 1
    return (
        1 if os.path.isdir(parent) else 0,
        1 if os.path.exists(candidate) else 0,
        depth,
        shared,
        -index,
    )

  return max(enumerate(candidates), key=score)[1]


def normalize_plan_deliverables(
    plan: Any,
    workdir: str,
    instruction_paths: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
  """Normalizes plan deliverables: flatten archive members, reconcile paths.

  Two generic corrections run before preflight sees the plan:

  1. Archive members: a plan entry whose path has an ancestor ending in a
     common archive/office extension (e.g. `out/submission.zip/member.xlsx`)
     is never a standalone deliverable. Its remainder is attached to the
     archive's `zip_members` when the archive is itself a deliverable;
     otherwise the nested entry is skipped. Either way a `flattened` note is
     emitted (`plan: flattened nested path <p> -> member of <archive>`).
  2. Instruction reconciliation: a plan deliverable whose basename matches a
     task-statement path (e.g. wrong task folder but the same
     `submission.zip`) is moved to the instruction path, because the task
     statement is authoritative. Format/required_content/verification and
     attached members are kept. When basenames collide among instruction
     paths, `choose_instruction_path` picks the candidate whose parent exists
     or the deepest task folder. The preferred instruction path is always
     present in the manifest: if the plan only listed archive members, the
     archive path itself is added from the task statement (`added` note).

  Args:
    plan: Recorded plan dictionary.
    workdir: Task workdir for resolving relative plan paths.
    instruction_paths: Paths extracted from the task statement, if any.

  Returns:
    `(entries, notes)`; notes are structured dicts in plan order: reconciled
    notes first, then flattened, then added-instruction-path notes.
  """
  if not isinstance(plan, dict):
    return [], []
  items = plan.get("deliverables")
  if not isinstance(items, list):
    return [], []
  candidates = _instruction_candidates(instruction_paths, workdir)
  by_basename: dict[str, list[str]] = {}
  for candidate in candidates:
    by_basename.setdefault(posixpath.basename(candidate), []).append(candidate)

  raw_entries: list[dict[str, Any]] = []
  nested: list[dict[str, Any]] = []
  for position, item in enumerate(items):
    if isinstance(item, str):
      item = {"path": item}
    if not isinstance(item, dict):
      continue
    raw = str(item.get("path") or "").strip()
    if not raw:
      continue
    path = resolve_work_path(workdir, raw)
    if not path:
      continue
    fmt = str(item.get("format") or "").strip().lower().lstrip(".")
    kind = (
        "dir"
        if raw.endswith("/") or fmt in DIR_FORMATS or fmt.startswith("dir")
        else "file"
    )
    ext = posixpath.splitext(path)[1].lower()
    if ext in ARCHIVE_MEMBER_EXTS:
      # An archive/office path is a file even if typed with a trailing slash.
      kind = "file"
    split = split_archive_member(path)
    if split is not None:
      archive, member = split
      nested.append({
          "position": position,
          "path": path,
          "archive": archive,
          "member": member,
      })
      continue
    entry: dict[str, Any] = {"path": path, "kind": kind}
    if fmt:
      entry["format"] = fmt
    terms = clean_string_list(item.get("required_terms"))
    if terms:
      entry["required_terms"] = terms
    members = clean_string_list(item.get("zip_members"))
    if members:
      entry["zip_members"] = members
    _plan_extra_fields(item, entry)
    raw_entries.append({"position": position, "entry": entry, "path": path})

  # Basenames that belong to the plan (non-nested deliverables plus the
  # archive paths of flattened members). Used to ensure the preferred
  # instruction path is present in the manifest.
  originals: dict[str, str] = {}
  for row in raw_entries:
    originals.setdefault(posixpath.basename(row["path"]), row["path"])
  for item in nested:
    originals.setdefault(posixpath.basename(item["archive"]), item["archive"])

  # 1. Reconcile each deliverable against instruction paths with its basename.
  reconciled_events: list[tuple[int, dict[str, Any]]] = []
  entries: list[dict[str, Any]] = []
  index_by_path: dict[str, dict[str, Any]] = {}
  for row in raw_entries:
    entry = row["entry"]
    old = entry["path"]
    matches = by_basename.get(posixpath.basename(old), [])
    chosen = choose_instruction_path(old, matches) if matches else None
    if chosen and chosen != old:
      entry["path"] = chosen
      reconciled_events.append((
          row["position"],
          {"kind": "reconciled", "old": old, "new": chosen},
      ))
    existing = index_by_path.get(entry["path"])
    if existing is not None:
      _merge_plan_entries(existing, entry)
      continue
    entries.append(entry)
    index_by_path[entry["path"]] = entry

  # 2. Preferred instruction path per plan basename: add it when missing
  # (e.g. the plan listed only archive members, or an entry was deduped).
  added_events: list[tuple[int, dict[str, Any]]] = []
  next_position = len(items)
  for base, old in originals.items():
    matches = by_basename.get(base, [])
    if not matches:
      continue
    preferred = choose_instruction_path(old, matches)
    if not preferred or preferred in index_by_path:
      continue
    added: dict[str, Any] = {"path": preferred, "kind": "file"}
    ext = posixpath.splitext(preferred)[1].lower()
    if ext in DELIVERABLE_EXTS:
      added["format"] = ext.lstrip(".")
    entries.append(added)
    index_by_path[preferred] = added
    added_events.append((
        next_position,
        {
            "kind": "added_instruction_path",
            "path": preferred,
            "matched": old,
        },
    ))
    next_position += 1

  # 3. Flatten nested archive-member paths onto their archive deliverable.
  flattened_events: list[tuple[int, dict[str, Any]]] = []
  for item in nested:
    archive_old = item["archive"]
    archive_final = archive_old
    matches = by_basename.get(posixpath.basename(archive_old), [])
    if matches:
      preferred = choose_instruction_path(archive_old, matches)
      if preferred:
        archive_final = preferred
    target = index_by_path.get(archive_final)
    attached = False
    if target is not None and target.get("kind") != "dir":
      members = target.setdefault("zip_members", [])
      if item["member"] not in members:
        members.append(item["member"])
      attached = True
    flattened_events.append((
        item["position"],
        {
            "kind": "flattened",
            "path": item["path"],
            "archive": target["path"] if target is not None else archive_final,
            "attached": attached,
        },
    ))

  notes = [note for _, note in sorted(reconciled_events, key=lambda p: p[0])]
  notes += [note for _, note in sorted(flattened_events, key=lambda p: p[0])]
  notes += [note for _, note in sorted(added_events, key=lambda p: p[0])]
  return entries, notes


def plan_deliverables(
    plan: Any,
    workdir: str,
    instruction_paths: list[str] | None = None,
) -> list[dict[str, Any]]:
  """Normalizes the deliverables from a recorded plan into manifest entries.

  Thin wrapper over `normalize_plan_deliverables` (flattening is always on;
  reconciliation runs when instruction paths are supplied).
  """
  entries, _notes = normalize_plan_deliverables(
      plan, workdir, instruction_paths
  )
  return entries


def format_plan_note(note: dict[str, Any]) -> str:
  """Formats a normalization note for harness log lines (`plan: ...`)."""
  kind = note.get("kind")
  if kind == "flattened":
    text = (
        f"flattened nested path {note.get('path')} ->"
        f" member of {note.get('archive')}"
    )
    if note.get("attached") is False:
      text += " (archive is not a deliverable; nested entry skipped)"
    return text
  if kind == "reconciled":
    return f"reconciled {note.get('old')} -> {note.get('new')} (instruction path)"
  if kind == "added_instruction_path":
    return (
        f"added instruction path {note.get('path')}"
        f" (basename matches {note.get('matched')})"
    )
  return ""


def format_record_plan_note(note: dict[str, Any]) -> str:
  """Formats a normalization note for the `record_plan` tool result."""
  kind = note.get("kind")
  if kind == "reconciled":
    return f"reconciled deliverable {note.get('old')} to {note.get('new')}"
  if kind == "flattened":
    text = (
        f"flattened nested path {note.get('path')} ->"
        f" member of {note.get('archive')}"
    )
    if note.get("attached") is False:
      text += " (archive is not in the plan; record the archive path as the deliverable)"
    return text
  if kind == "added_instruction_path":
    return (
        f"added deliverable {note.get('path')} from the task statement"
        f" (basename matches {note.get('matched')})"
    )
  return ""


def instruction_manifest_paths(
    instruction: str, workdir: str
) -> tuple[list[str], list[dict[str, Any]]]:
  """Extracts (instruction_paths, fallback_deliverables) from the task text.

  Fallback is used only when the worker recorded no plan deliverables:
  deliverable-like absolute paths under the workdir or known deliverable roots
  become file entries; the known deliverable directories become directory
  entries. Reference/input/spec-like paths are reported as instruction paths
  (warn if missing) but never guessed to be deliverables. A path nested under
  an archive/office file (e.g. `out/submission.zip/member.xlsx`) is folded
  into its archive path: the archive is the instruction path and fallback
  deliverable, and the remainder is listed in its `zip_members`.
  """
  instruction_paths: list[str] = []
  deliverables: list[dict[str, Any]] = []
  seen_dirs: set[str] = set()
  seen_files: set[str] = set()
  by_path: dict[str, dict[str, Any]] = {}
  archive_members: dict[str, list[str]] = {}
  archive_order: list[str] = []
  for raw in extract_absolute_paths(instruction):
    path = resolve_work_path(workdir, raw)
    if not path:
      continue
    split = split_archive_member(path)
    if split is not None:
      archive, member = split
      if not allowed_path_root(archive, workdir):
        continue
      if archive not in instruction_paths:
        instruction_paths.append(archive)
      if reference_like(archive, workdir):
        continue
      if archive not in archive_members:
        archive_members[archive] = []
        archive_order.append(archive)
      if member not in archive_members[archive]:
        archive_members[archive].append(member)
      continue
    if not allowed_path_root(path, workdir):
      continue
    ext = posixpath.splitext(path)[1].lower()
    is_dir = path in DIRECTORY_ROOTS
    if not is_dir and ext not in DELIVERABLE_EXTS:
      continue
    if path not in instruction_paths:
      instruction_paths.append(path)
    if reference_like(path, workdir):
      continue
    if is_dir:
      if path not in seen_dirs:
        seen_dirs.add(path)
        entry: dict[str, Any] = {"path": path, "kind": "dir"}
        deliverables.append(entry)
        by_path[path] = entry
    elif path not in seen_files:
      seen_files.add(path)
      entry = {"path": path, "kind": "file"}
      deliverables.append(entry)
      by_path[path] = entry
  # Attach folded archive members to the archive fallback deliverable,
  # creating the archive entry when the task names only member paths.
  for archive in archive_order:
    entry = by_path.get(archive)
    if entry is None:
      entry = {"path": archive, "kind": "file"}
      deliverables.append(entry)
      by_path[archive] = entry
      seen_files.add(archive)
    members = archive_members.get(archive) or []
    if members:
      have = entry.setdefault("zip_members", [])
      for member in members:
        if member not in have:
          have.append(member)
  return instruction_paths, deliverables


def build_manifest(
    session: taskbridge.Session,
    plan: Any,
    task_started: float,
    notes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
  """Builds the preflight manifest from the plan, with instruction fallback.

  Plan deliverables are normalized first (archive members flattened, paths
  reconciled against task-statement paths), then the instruction fallback is
  used only when the plan produced no deliverables. Normalization notes are
  appended to `notes` when provided so the caller can log them as `plan: ...`.

  Args:
    session: Active task session.
    plan: Recorded plan (or None).
    task_started: Epoch seconds when the task started.
    notes: Optional list collecting structured normalization notes.

  Returns:
    Manifest dictionary with workdir, task_started, deliverables,
    instruction_paths.
  """
  workdir = session.workdir or "/"
  instruction = session.instruction or ""
  instruction_paths, fallback = instruction_manifest_paths(
      instruction, workdir
  )
  deliverables, plan_notes = normalize_plan_deliverables(
      plan, workdir, instruction_paths
  )
  if not deliverables:
    deliverables = fallback
    _attach_members_to_fallback(deliverables, plan_notes)
  if notes is not None:
    notes.extend(plan_notes)
  return {
      "workdir": workdir,
      "task_started": task_started,
      "deliverables": deliverables,
      "instruction_paths": instruction_paths,
  }


def _attach_members_to_fallback(
    deliverables: list[dict[str, Any]], notes: list[dict[str, Any]]
) -> None:
  """Attaches flattened members to instruction-fallback archive entries."""
  if not deliverables or not notes:
    return
  by_path = {entry["path"]: entry for entry in deliverables}
  by_basename: dict[str, list[dict[str, Any]]] = {}
  for entry in deliverables:
    by_basename.setdefault(posixpath.basename(entry["path"]), []).append(entry)
  for note in notes:
    if note.get("kind") != "flattened" or note.get("attached"):
      continue
    archive = note.get("archive")
    target = by_path.get(archive)
    if target is None:
      matches = by_basename.get(posixpath.basename(str(archive)), [])
      target = matches[0] if len(matches) == 1 else None
    if target is None or target.get("kind") == "dir":
      continue
    members = target.setdefault("zip_members", [])
    if note.get("member") not in members:
      members.append(note.get("member"))
    note["archive"] = target["path"]
    note["attached"] = True


# ===========================================================================
# Deterministic preflight bridge
# ===========================================================================


def preflight_source() -> str:
  """Reads preflight.py from the harness directory (next to serve.py)."""
  path = os.path.join(
      os.path.dirname(os.path.abspath(__file__)), "preflight.py"
  )
  with open(path, "r", encoding="utf-8") as handle:
    return handle.read()


def preflight_warn(detail: str) -> dict[str, Any]:
  """Builds a non-failing preflight result for checker/manifest problems."""
  return {
      "ok": True,
      "checks": [{
          "path": "",
          "check": "preflight",
          "status": "warn",
          "detail": clip(detail, 1500),
      }],
      "deliverables": [],
  }


async def run_preflight(
    session: taskbridge.Session, manifest: dict[str, Any], budget: Budget
) -> dict[str, Any]:
  """Runs the deterministic preflight script inside the task container.

  The script and manifest are written under /tmp (never under /app). The result
  is the last JSON line printed by the script. A checker timeout, crash or
  manifest problem is reported as a warning, never as a deliverable failure,
  so a broken checker cannot zero a task.

  Args:
    session: Active task session.
    manifest: Preflight manifest dictionary.
    budget: Shared effective budget.

  Returns:
    Normalized `{"ok", "checks", "deliverables"}` result.
  """
  if budget.remaining() <= 4.0:
    await safe_log(session, "preflight: skipped (less than 4s left)")
    return preflight_warn("skipped: less than 4 s of budget left")
  try:
    source = preflight_source()
  except OSError as exc:
    await safe_log(session, f"preflight: cannot read checker: {exc}")
    return preflight_warn(f"cannot read preflight.py: {exc}")
  try:
    await session.write_file(PREFLIGHT_SCRIPT_REMOTE, source)
    await session.write_file(
        PREFLIGHT_MANIFEST_REMOTE, json.dumps(manifest, ensure_ascii=False)
    )
    timeout = max(1, min(PREFLIGHT_TIMEOUT_SEC, int(budget.remaining() - 2)))
    result = await session.exec(
        f"python3 {PREFLIGHT_SCRIPT_REMOTE} {PREFLIGHT_MANIFEST_REMOTE}",
        timeout_sec=timeout,
    )
  except taskbridge.Cancelled:
    raise
  except taskbridge.TaskError as exc:
    detail = f"preflight request failed: {clip(str(exc), 300)}"
    await safe_log(session, detail)
    return preflight_warn(detail)
  except Exception as exc:  # pylint: disable=broad-except
    traceback.print_exc()
    detail = f"preflight failed to run: {type(exc).__name__}: {clip(str(exc), 300)}"
    await safe_log(session, detail)
    return preflight_warn(detail)
  output = str(result.get("output") or "")
  parsed: dict[str, Any] | None = None
  for line in reversed(output.replace("\r", "\n").splitlines()):
    line = line.strip()
    if not line:
      continue
    try:
      candidate = json.loads(line)
    except ValueError:
      continue
    if isinstance(candidate, dict) and (
        "checks" in candidate or "ok" in candidate
    ):
      parsed = candidate
      break
  if parsed is None:
    why = (
        "timed out"
        if result.get("timed_out")
        else f"exit code {result.get('exit_code')}"
    )
    detail = f"preflight script produced no JSON ({why})"
    if output.strip():
      detail += f"; output: {clip(output.strip()[-600:], 600)}"
    await safe_log(session, detail)
    return preflight_warn(detail)
  if "error" in parsed and not parsed.get("checks"):
    detail = f"preflight manifest error: {clip(str(parsed.get('error')), 300)}"
    await safe_log(session, detail)
    return preflight_warn(detail)
  raw_checks, raw_deliverables = parsed.get("checks"), parsed.get("deliverables")
  checks = (
      [row for row in raw_checks if isinstance(row, dict)]
      if isinstance(raw_checks, list)
      else []
  )
  deliverables = (
      [row for row in raw_deliverables if isinstance(row, dict)]
      if isinstance(raw_deliverables, list)
      else []
  )
  ok = parsed.get("ok")
  if not isinstance(ok, bool):
    ok = not any(row.get("status") == "fail" for row in checks)
  normalized = {"ok": ok, "checks": checks, "deliverables": deliverables}
  counts = preflight_counts(normalized)
  failures = [
      f"{row.get('check')} {row.get('path')}: {clip(str(row.get('detail', '')), 160)}"
      for row in checks
      if row.get("status") == "fail"
  ]
  summary = (
      f"preflight: {counts['pass']} pass, {counts['fail']} fail,"
      f" {counts['warn']} warn"
  )
  if failures:
    summary += " — " + clip("; ".join(failures[:4]), 500)
  await safe_log(session, summary)
  return normalized


# ===========================================================================
# Gaps, verifier prompt, and final message composition
# ===========================================================================


def preflight_counts(preflight: Any) -> dict[str, int]:
  """Counts pass/fail/warn checks in a preflight result."""
  counts = {"pass": 0, "fail": 0, "warn": 0}
  if isinstance(preflight, dict) and isinstance(preflight.get("checks"), list):
    for row in preflight["checks"]:
      if isinstance(row, dict) and row.get("status") in counts:
        counts[row["status"]] += 1
  return counts


PREFLIGHT_FIX_HINTS = {
    "exists": (
        "Create or restore the deliverable as a regular file/directory (not a"
        " symlink) at the requested path, written during this run."
    ),
    "size": "Write the real content so the file is non-empty and under 95 MiB.",
    "format": (
        "Rebuild the file as a valid {format} of the requested kind"
        " (regenerate it with the proper code/library; check member paths,"
        " required parts, labels and trailers), then re-check it."
    ),
    "required_terms": "Include the required terms in the deliverable content.",
    "zip_members": (
        "Add the missing members to the zip at the expected paths (or correct"
        " the archive layout)."
    ),
    "fresh_files": (
        "Write the task's updated deliverable files into the directory; the"
        " files currently there are older than the task start."
    ),
    "instruction_path": (
        "Create the path named in the task, or write the file at the exact"
        " path the task asks for."
    ),
}


def fix_hint(check_name: str, fmt: str = "") -> str:
  """Returns a concrete repair hint for a failed preflight check."""
  hint = PREFLIGHT_FIX_HINTS.get(check_name)
  if hint is None:
    return "Fix the problem reported in the evidence and re-check it."
  if check_name == "format":
    return hint.format(format=fmt or "valid file")
  return hint


def preflight_gaps(preflight: Any) -> list[dict[str, Any]]:
  """Turns hard (fail) preflight checks into gap dictionaries."""
  gaps: list[dict[str, Any]] = []
  if not isinstance(preflight, dict):
    return gaps
  checks = preflight.get("checks")
  if not isinstance(checks, list):
    return gaps
  formats: dict[str, str] = {}
  deliverables = preflight.get("deliverables")
  if isinstance(deliverables, list):
    for row in deliverables:
      if isinstance(row, dict) and row.get("path"):
        formats[str(row["path"])] = str(row.get("format") or "")
  for row in checks:
    if not isinstance(row, dict) or row.get("status") != "fail":
      continue
    path = str(row.get("path") or "")
    check_name = str(row.get("check") or "check")
    detail = str(row.get("detail") or "")
    where = f" at {path}" if path else ""
    gaps.append({
        "source": "preflight",
        "severity": "hard",
        "requirement": f"preflight {check_name} check{where} must pass",
        "evidence": f"preflight {check_name}{where}: {detail}",
        "fix": fix_hint(check_name, formats.get(path, "")),
        "path": path,
        "raw": "",
    })
  return gaps


ITEM_START_RE = re.compile(
    r"(?m)^[ \t]*(?:[-*][ \t]+)?(?:G-?\d+|(?:Gap|Issue|Finding)[ \t]*#?\d+|"
    r"\d+)[ \t]*[.):\-][ \t]+"
)
PASS_RE = re.compile(r"\bPASS\b", re.I)
NOT_PASS_RE = re.compile(
    r"\b(?:not|no|cannot|can't|never|fail(?:ed|s)?(?:\s+to)?|unable\s+to)\b"
    r"[^.\n]{0,30}\bPASS\b",
    re.I,
)
LABEL_RE = re.compile(
    r"(?i)\b(requirement|evidence|fix|expected|actual|problem|issue|finding|why)"
    r"\s*[:=]\s*"
)
# A numbered verifier item can recap an already-fixed gap (e.g.
# "1. **[FIXED] G-01 / G-02 — deliverable exists ...** ... PASS"). Such recap
# items are not open gaps and must not trigger a repair round.
FIXED_STATUS_WORDS = r"(?:fixed|resolved|closed)"
FIXED_ITEM_PREFIX_RE = re.compile(
    r"^[*_`~>\s]*"
    r"(?:"
    r"\[" + FIXED_STATUS_WORDS + r"\]"
    r"|\((?:" + FIXED_STATUS_WORDS + r")\)"
    r"|" + FIXED_STATUS_WORDS + r"\b[*_`~]*\s*"
    r"(?:(?:[:—–-]|$)|(?=(?:G-?\d+|Gap|Issue|Finding)\b))"
    r")",
    re.I,
)
FIXED_MARKER_RE = re.compile(
    r"\[" + FIXED_STATUS_WORDS + r"\]|\((?:" + FIXED_STATUS_WORDS + r")\)",
    re.I,
)
FIXED_STATUS_LINE_RE = re.compile(
    r"(?im)^[ \t]*(?:[-*•][ \t]+)?(?:[*_`~]+[ \t]*)?(?:status|state)"
    r"[ \t]*[:=][ \t]*(?:[*_`~]+[ \t]*)?"
    + FIXED_STATUS_WORDS + r"\b"
)
FIXED_JSON_WORDS = frozenset({
    "fixed", "resolved", "closed", "true", "yes", "1", "done", "complete",
    "completed",
})


def is_fixed_verifier_item(body: str) -> bool:
  """Returns whether a numbered verifier item explicitly marks a fixed gap.

  Recognizes a leading ``[FIXED]``/``[RESOLVED]``/``[CLOSED]``,
  ``(fixed)``/``(resolved)``/``(closed)``, ``FIXED:``/``FIXED —`` (with
  optional markdown emphasis, also ``**FIXED** G-01 …``), a
  ``Status: fixed`` / ``State: resolved`` line, and a bracket marker in the
  item headline before the first ``—``, ``–``, `` - `` or ``:`` separator
  (hyphens inside identifiers such as ``G-01`` do not count as separators).

  Args:
    body: Text of one numbered verifier item (number stripped).

  Returns:
    True when the item reports an already-fixed/resolved/closed gap.
  """
  text = (body or "").strip()
  if not text:
    return False
  head = text.splitlines()[0].strip()
  stripped = re.sub(r"^[*_`~>#\s]+", "", head)
  if FIXED_ITEM_PREFIX_RE.match(stripped):
    return True
  if FIXED_STATUS_LINE_RE.search(text):
    return True
  marker = FIXED_MARKER_RE.search(head)
  if not marker:
    return False
  cut = len(head)
  for sep in ("—", "–", " - ", ":"):
    pos = head.find(sep)
    if 0 <= pos < cut:
      cut = pos
  for hyp in re.finditer(r"-", head):
    pos = hyp.start()
    if pos >= cut:
      break
    before = head[pos - 1] if pos > 0 else " "
    after = head[pos + 1] if pos + 1 < len(head) else " "
    if before.isalnum() and after.isalnum():
      continue  # a hyphen inside an identifier (G-01) is not a separator
    cut = pos
    break
  return marker.start() < cut


def _fixed_value(value: Any) -> bool:
  """Returns whether a JSON status/fixed value means fixed/resolved/closed."""
  if value is True:
    return True
  return isinstance(value, str) and value.strip().lower() in FIXED_JSON_WORDS


def is_fixed_json_gap(item: Any) -> bool:
  """Returns whether a structured verifier gap entry marks itself fixed.

  Checks `fixed`/`resolved`/`closed` flags and `status`/`state`/`resolution`/
  `result`/`disposition` fields; `true`, "fixed", "resolved", "closed" (and
  similar closed-state words) skip the entry.

  Args:
    item: One element of a JSON `gaps` list.

  Returns:
    True when the entry should not be treated as an open gap.
  """
  if not isinstance(item, dict):
    return False
  for key in ("fixed", "resolved", "closed", "status", "state", "resolution",
              "result", "disposition"):
    if _fixed_value(item.get(key)):
      return True
  return False


def try_json_object(text: str) -> dict[str, Any] | None:
  """Parses the first JSON object in `text` (whole text, fence, or braces)."""
  candidates = [text.strip()]
  fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
  if fenced:
    candidates.append(fenced.group(1))
  start, end = text.find("{"), text.rfind("}")
  if 0 <= start < end:
    candidates.append(text[start : end + 1])
  for candidate in candidates:
    try:
      data = json.loads(candidate)
    except ValueError:
      continue
    if isinstance(data, dict):
      return data
  return None


def unstructured_gap(text: str) -> dict[str, Any]:
  """Wraps an unstructured verifier report as one actionable gap."""
  body = (text or "").strip()
  return {
      "source": "verifier",
      "severity": "hard",
      "requirement": clip(body, 500) or "verifier reported gaps",
      "evidence": "verifier report (unstructured)",
      "fix": (
          "Address every issue in the verifier's report and make the files or"
          " app state show the fix."
      ),
      "path": "",
      "raw": clip(body, 2000),
  }


def gap_from_json(item: Any) -> dict[str, Any] | None:
  """Normalizes one gap from a structured verifier reply."""
  if isinstance(item, str):
    body = item.strip()
    if not body:
      return None
    return {
        "source": "verifier",
        "severity": "hard",
        "requirement": clip(body, 600),
        "evidence": "reported by the verifier",
        "fix": (
            "Fix the reported problem so the requirement holds, then re-check"
            " it."
        ),
        "path": "",
        "raw": clip(body, 1600),
    }
  if not isinstance(item, dict):
    return None
  if is_fixed_json_gap(item):
    return None
  requirement = (
      item.get("requirement")
      or item.get("description")
      or item.get("title")
      or item.get("gap")
      or ""
  )
  evidence = item.get("evidence") or item.get("actual") or item.get("why") or ""
  fix = item.get("fix") or item.get("suggestion") or item.get("action") or ""
  severity = str(item.get("severity") or "hard").strip().lower()
  severity = "soft" if severity == "soft" else "hard"
  try:
    raw = json.dumps(item, ensure_ascii=False)
  except (TypeError, ValueError):
    raw = str(item)
  return {
      "source": "verifier",
      "severity": severity,
      "requirement": clip(str(requirement), 600) or "verifier reported a gap",
      "evidence": clip(str(evidence), 900) or "reported by the verifier",
      "fix": clip(str(fix), 600)
      or "Fix the reported problem so the requirement holds, then re-check it.",
      "path": "",
      "raw": clip(raw, 1600),
  }


def split_numbered_items(text: str) -> list[str]:
  """Splits a numbered gap list into item bodies (empty if not a list)."""
  matches = list(ITEM_START_RE.finditer(text or ""))
  if not matches:
    return []
  items: list[str] = []
  for index, match in enumerate(matches):
    end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
    body = text[match.end() : end].strip()
    if body:
      items.append(body)
  return items


def gap_from_item(body: str) -> dict[str, Any] | None:
  """Builds a gap from one numbered verifier item, extracting labels if present.

  Returns None when the item explicitly reports a fixed/resolved/closed gap
  (see `is_fixed_verifier_item`), so recap items never trigger a repair round.
  """
  if is_fixed_verifier_item(body):
    return None
  labels: dict[str, str] = {}
  matches = list(LABEL_RE.finditer(body))
  for index, match in enumerate(matches):
    end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
    labels[match.group(1).lower()] = body[match.end() : end].strip().strip(";,")
  requirement = (
      labels.get("requirement")
      or labels.get("problem")
      or labels.get("issue")
      or labels.get("finding")
      or ""
  )
  evidence = labels.get("evidence") or labels.get("actual") or labels.get("why") or ""
  fix = labels.get("fix") or labels.get("expected") or ""
  if not requirement:
    first = body.strip().splitlines()[0] if body.strip() else body
    requirement = first
  return {
      "source": "verifier",
      "severity": "hard",
      "requirement": clip(requirement, 600) or "verifier reported a gap",
      "evidence": clip(evidence, 900) or "reported by the verifier (see report)",
      "fix": clip(fix, 600)
      or "Fix the reported problem so the requirement holds, then re-check it.",
      "path": "",
      "raw": clip(body, 1600),
  }


def parse_verifier_reply(text: str) -> list[dict[str, Any]]:
  """Parses a verifier reply into gaps; an empty list means PASS/no gaps.

  Rules: an empty reply names no gaps; a JSON object with `gaps` (or
  `verdict`/`checks`) is parsed structurally (`gaps` entries marked
  fixed/resolved/closed are skipped; if every entry is fixed there are no
  open gaps); a numbered list becomes one gap per item, except items
  explicitly marked fixed/resolved/closed (e.g. `[FIXED]`, `**[FIXED] …**`,
  `FIXED:`, `(fixed)`, `Status: fixed`) — if every listed item is fixed, the
  reply is PASS only when it contains PASS and no negated PASS; otherwise a
  reply containing PASS and no numbered list is treated as PASS; anything else
  becomes one unstructured gap carrying the reply text so the worker still
  sees it.

  Args:
    text: Raw verifier reply.

  Returns:
    List of open gap dictionaries (empty when the verifier reported PASS).
  """
  body = visible(text or "").strip()
  if not body:
    return []
  data = try_json_object(body)
  if isinstance(data, dict):
    raw_gaps = data.get("gaps")
    all_fixed_gaps = False
    if isinstance(raw_gaps, list) and raw_gaps:
      parsed = [gap_from_json(item) for item in raw_gaps]
      parsed = [gap for gap in parsed if gap]
      if parsed:
        return parsed
      # Every structured gap was marked fixed/resolved/closed: no open gap
      # remains (a stale GAPS verdict does not reopen them), but any
      # unverified/failed checks are still surfaced below.
      all_fixed_gaps = all(is_fixed_json_gap(item) for item in raw_gaps)
    verdict = str(data.get("verdict") or "").strip().upper()
    if verdict == "PASS":
      return []
    derived: list[dict[str, Any]] = []
    checks = data.get("checks")
    if isinstance(checks, list):
      for row in checks:
        if not isinstance(row, dict):
          continue
        status = str(row.get("status") or "").strip().lower()
        if status in ("fail", "failed", "unverified", "missing", "error", "gap"):
          derived.append(gap_from_json({
              "requirement": row.get("requirement") or row.get("check") or "",
              "evidence": row.get("evidence") or "",
              "fix": row.get("fix") or "",
          }))
    derived = [gap for gap in derived if gap]
    if derived:
      return derived
    if all_fixed_gaps:
      return []
    if verdict in ("GAPS", "FAIL", "FAILED", "REJECT", "REJECTED"):
      return [unstructured_gap(body)]
  items = split_numbered_items(body)
  if items:
    gaps = [
        gap for gap in (gap_from_item(item) for item in items) if gap
    ]
    if gaps:
      return gaps
    # Every numbered item was explicitly marked fixed/resolved/closed: only a
    # clean PASS (with no negated PASS) means there are no gaps; otherwise
    # fall through to the general PASS / unstructured rules below.
  if PASS_RE.search(body) and not NOT_PASS_RE.search(body):
    return []
  return [unstructured_gap(body)]


def gap_key(gap: dict[str, Any]) -> tuple[str, str]:
  """Returns a rough dedupe key for a gap (normalized requirement + evidence)."""
  def norm(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()

  return norm(gap.get("requirement")), norm(gap.get("evidence"))[:120]


def merge_gaps(
    preflight_gap_list: list[dict[str, Any]],
    verifier_gap_list: list[dict[str, Any]],
) -> list[dict[str, Any]]:
  """Merges preflight and verifier gaps, dedupes roughly, and assigns IDs."""
  merged: list[dict[str, Any]] = []
  seen: set[tuple[str, str]] = set()
  for gap in list(preflight_gap_list or []) + list(verifier_gap_list or []):
    key = gap_key(gap)
    if key in seen:
      continue
    seen.add(key)
    merged.append(dict(gap))
  for index, gap in enumerate(merged, 1):
    gap["id"] = f"G-{index:02d}"
  return merged


def format_gaps(gaps: list[dict[str, Any]]) -> str:
  """Formats numbered gaps with requirement, evidence, fix and raw report."""
  lines: list[str] = []
  for gap in gaps:
    lines.append(
        f"[{gap.get('id', '?')}] ({gap.get('severity', 'hard')},"
        f" {gap.get('source', 'verifier')}) requirement:"
        f" {gap.get('requirement', '')}"
    )
    if gap.get("evidence"):
      lines.append(f"    evidence: {clip(str(gap['evidence']), 900)}")
    if gap.get("fix"):
      lines.append(f"    fix: {clip(str(gap['fix']), 600)}")
    if gap.get("raw"):
      lines.append(f"    report: {clip(str(gap['raw']), 1500)}")
  return "\n".join(lines)


def repair_prompt(gaps: list[dict[str, Any]], round_no: int) -> str:
  """Builds the repair user message appended to the worker conversation.

  The first line redirects repair time toward getting missing deliverables on
  disk (using whatever scripts/calculations already exist) before any further
  analysis; the gap list follows.
  """
  return (
      "First priority: make every missing deliverable exist at its exact path"
      " (use the state, scripts and calculations already in /tmp or elsewhere);"
      " do not redo analysis before the files exist.\n\n"
      f"A reviewer checked your files and found these gaps (repair round"
      f" {round_no}):\n\n"
      + format_gaps(gaps)
      + "\n\nFix every gap; do not argue that a gap is already fixed — make the"
      " file or app state show it; then reply with your updated summary."
  )


VERIFY_SUMMARY_CHARS = 20_000
VERIFY_PLAN_CHARS = 12_000
VERIFY_PREFLIGHT_CHARS = 16_000


def summarize_preflight(preflight: Any) -> dict[str, Any]:
  """Builds the compact preflight JSON summary shown to the verifier."""
  if preflight is None:
    # DISABLE_PREFLIGHT=1: tell the verifier the report is absent, not clean.
    return {
        "disabled": True,
        "ok": True,
        "checks": [],
        "deliverables": [],
    }
  checks: list[dict[str, Any]] = []
  deliverables: list[dict[str, Any]] = []
  if isinstance(preflight, dict):
    raw_checks = preflight.get("checks")
    if isinstance(raw_checks, list):
      for row in raw_checks[:80]:
        if not isinstance(row, dict):
          continue
        checks.append({
            "path": str(row.get("path") or ""),
            "check": str(row.get("check") or ""),
            "status": str(row.get("status") or ""),
            "detail": clip(str(row.get("detail") or ""), 300),
        })
    raw_deliverables = preflight.get("deliverables")
    if isinstance(raw_deliverables, list):
      for row in raw_deliverables[:40]:
        if not isinstance(row, dict):
          continue
        item: dict[str, Any] = {
            "path": row.get("path"),
            "kind": row.get("kind", "file"),
            "format": row.get("format"),
            "size": row.get("size"),
        }
        if row.get("sha256"):
          item["sha256"] = str(row["sha256"])[:16]
        if row.get("files"):
          item["files"] = list(row["files"])[:10]
        if row.get("magic"):
          item["magic"] = row["magic"]
        deliverables.append(item)
  return {
      "ok": bool(preflight.get("ok")) if isinstance(preflight, dict) else False,
      "checks": checks,
      "deliverables": deliverables,
  }


def deliverables_listing(
    manifest: dict[str, Any], preflight: Any
) -> str:
  """Lists planned/checked deliverables with sizes and formats for the verifier."""
  lines: list[str] = []
  seen: set[str] = set()
  by_path: dict[str, dict[str, Any]] = {}
  preflight_deliverables = []
  if isinstance(preflight, dict) and isinstance(
      preflight.get("deliverables"), list
  ):
    preflight_deliverables = preflight["deliverables"]
  for row in preflight_deliverables:
    if isinstance(row, dict) and row.get("path"):
      by_path[str(row["path"])] = row
  manifest_deliverables = manifest.get("deliverables")
  if not isinstance(manifest_deliverables, list):
    manifest_deliverables = []
  for entry in manifest_deliverables:
    if not isinstance(entry, dict) or not entry.get("path"):
      continue
    path = str(entry["path"])
    seen.add(path)
    found = by_path.get(path)
    if found:
      extra = ""
      if found.get("kind") == "dir" or found.get("files"):
        files = found.get("files") or []
        extra = "; files: " + ", ".join(str(f) for f in files[:12])
        if len(files) > 12:
          extra += " ..."
      lines.append(
          f"- {path} ({found.get('format', entry.get('format', '?'))},"
          f" {found.get('size', 0)} bytes){extra}"
      )
    else:
      lines.append(
          f"- {path} (planned deliverable; no preflight entry — missing or"
          " not checked)"
      )
  for path, found in by_path.items():
    if path in seen:
      continue
    lines.append(
        f"- {path} ({found.get('format', '?')}, {found.get('size', 0)}"
        " bytes) (found by preflight)"
    )
  if not lines:
    lines.append(
        "(no deliverables were listed in the plan; find what the task asks"
        " for with bash)"
    )
  others = [
      path
      for path in (manifest.get("instruction_paths") or [])
      if isinstance(path, str) and path not in seen
  ]
  if others:
    lines.append(
        "Other paths named in the task (may be inputs or unplanned"
        " deliverables): " + ", ".join(others[:20])
    )
  return "\n".join(lines)


def build_verifier_prompt(
    session: taskbridge.Session,
    plan: Any,
    summary: str,
    preflight: Any,
    manifest: dict[str, Any],
    previous_gaps: list[dict[str, Any]] | None = None,
    final: bool = False,
) -> str:
  """Builds the fresh verifier's user message (task, plan, summary, reports)."""
  plan_text = "none"
  if isinstance(plan, dict) and plan:
    try:
      plan_text = json.dumps(plan, ensure_ascii=False, indent=2)
    except (TypeError, ValueError):
      plan_text = str(plan)
    plan_text = clip(plan_text, VERIFY_PLAN_CHARS)
  summary_text = (
      clip(summary.strip(), VERIFY_SUMMARY_CHARS)
      if summary and summary.strip()
      else "(the engineer returned no summary)"
  )
  preflight_text = clip(
      json.dumps(summarize_preflight(preflight), ensure_ascii=False),
      VERIFY_PREFLIGHT_CHARS,
  )
  sections = [
      "## Task",
      session.instruction,
      "",
      "## Plan",
      plan_text,
      "",
      "## The engineer's summary",
      summary_text,
      "",
      "## Deterministic preflight report",
      preflight_text,
      "",
      "## Deliverables to check",
      deliverables_listing(manifest, preflight),
      "",
  ]
  if previous_gaps:
    sections += [
        "## Gaps from the previous review (re-check each one)",
        format_gaps(previous_gaps),
        "",
        "Re-check each gap above against the current files and app state. For"
        " each gap, state whether it is fixed and give the new evidence"
        " (path:line or command + output). Then check for regressions and any"
        " new gaps. If every previous gap is fixed and no new gap exists, reply"
        " PASS; otherwise reply with a numbered list of the remaining gaps"
        " (only unresolved ones; never list fixed items as gaps).",
        "",
    ]
  else:
    sections += [
        "This is a fresh, independent review: inspect the actual files and app"
        " state now, not just the summary and the preflight report.",
        "",
    ]
  if final:
    sections += [
        "This is the final re-check after repair; there is no time for another"
        " repair round, so report accurately whether any gap is still open"
        " (list only unresolved gaps; do not list fixed items as gaps) and any"
        " new gap.",
        "",
    ]
  sections += [
      "Reply PASS only when every requirement holds and every check is"
      " verified; otherwise reply with a numbered list of only the unresolved"
      " gaps, each with the requirement, the evidence and a concrete fix."
  ]
  return "\n".join(sections)


def verification_note(
    preflight: Any,
    rounds: list[dict[str, Any]],
    final_verify: dict[str, Any] | None,
    unresolved: list[dict[str, Any]],
    unverified_gaps: list[dict[str, Any]],
    budget: Budget,
) -> str:
  """Builds the short `[verification] ...` note appended to the final message."""
  if preflight is None:
    # DISABLE_PREFLIGHT=1: say disabled rather than "0 pass, 0 fail, 0 warn".
    parts = ["preflight: disabled (DISABLE_PREFLIGHT=1)"]
  else:
    counts = preflight_counts(preflight)
    parts = [
        f"preflight: {counts['pass']} pass, {counts['fail']} fail,"
        f" {counts['warn']} warn"
    ]
  for record in rounds:
    text = (
        f"round {record.get('round')}: verifier"
        f" {record.get('verifier', 'skipped')}"
    )
    if record.get("repair"):
      text += f" -> repair {record['repair']}"
    parts.append(text)
  if final_verify:
    parts.append(
        f"final re-verify: verifier {final_verify.get('verifier', 'skipped')}"
    )
  if unresolved:
    shown = "; ".join(
        f"[{gap.get('id', '?')}] {clip(str(gap.get('requirement', '')), 140)}"
        for gap in unresolved[:5]
    )
    more = f" (+{len(unresolved) - 5} more)" if len(unresolved) > 5 else ""
    parts.append(f"unresolved: {shown}{more}")
  elif unverified_gaps:
    parts.append(
        "not re-verified after the final repair:"
        f" {len(unverified_gaps)} gap(s)"
    )
  parts.append(f"time {int(budget.elapsed())}/{int(budget.budget)}s")
  return "[verification] " + "; ".join(parts) + "."


def fallback_summary(
    plan: Any, manifest: dict[str, Any], preflight: Any
) -> str:
  """Composes a summary from the plan and deliverables when the worker's is empty."""
  lines: list[str] = []
  if isinstance(plan, dict):
    approach = str(plan.get("approach") or "").strip()
    if approach:
      lines.append(clip(approach, 1500))
  entries: list[str] = []
  seen: set[str] = set()
  if isinstance(preflight, dict) and isinstance(
      preflight.get("deliverables"), list
  ):
    for row in preflight["deliverables"]:
      if not isinstance(row, dict) or not row.get("path"):
        continue
      seen.add(str(row["path"]))
      kind = " [directory]" if row.get("kind") == "dir" else ""
      entries.append(
          f"- {row['path']} ({row.get('format', '?')}, {row.get('size', 0)}"
          f" bytes){kind}"
      )
  for row in manifest.get("deliverables") or []:
    if (
        isinstance(row, dict)
        and row.get("path")
        and str(row["path"]) not in seen
    ):
      entries.append(f"- {row['path']} (planned; not found by preflight)")
  if entries:
    lines.append("Deliverables:\n" + "\n".join(entries[:40]))
  if not lines:
    return "The task finished; no worker summary was produced."
  return (
      "The worker did not return a summary; composed from the plan and"
      " deliverables:\n\n" + "\n".join(lines)
  )


def compose_final(
    *,
    summary: str,
    plan: Any,
    manifest: dict[str, Any],
    preflight: Any,
    rounds: list[dict[str, Any]],
    final_verify: dict[str, Any] | None,
    unresolved: list[dict[str, Any]],
    unverified_gaps: list[dict[str, Any]],
    budget: Budget,
) -> str:
  """Composes the final message: worker summary plus a short verification note."""
  worker_part = (summary or "").strip()
  if not worker_part:
    worker_part = fallback_summary(plan, manifest, preflight)
  if not worker_part:
    worker_part = "The task finished, but no summary was produced."
  note = verification_note(
      preflight, rounds, final_verify, unresolved, unverified_gaps, budget
  )
  if len(worker_part) + len(note) + 2 <= MAX_FINAL_CHARS:
    return worker_part + "\n\n" + note
  return worker_part[:MAX_FINAL_CHARS]


async def safe_log(session: taskbridge.Session, text: str) -> None:
  """Logs to the evaluator and stderr; logging never fails the task."""
  try:
    await session.log(text)
  except taskbridge.Cancelled:
    raise
  except Exception:  # pylint: disable=broad-except
    pass
  print(f"[pele] {text[:500]}", file=sys.stderr, flush=True)


async def run_verifier(
    session: taskbridge.Session,
    budget: Budget,
    mcp_pool: Any,
    *,
    label: str,
    until: float,
    stop: float,
    prompt: str,
) -> tuple[str, str, list[dict[str, Any]]]:
  """Runs one fresh, read-only verifier and parses its verdict.

  Args:
    session: Active task session.
    budget: Shared effective budget.
    mcp_pool: MCP registry discovered by the worker (shared, read-only filtered).
    label: Human-readable label for logs ("round 1", "final re-check").
    until: Seconds-remaining threshold at which the verifier wraps up.
    stop: Seconds-remaining floor for its wrap-up call.
    prompt: User message for the verifier.

  Returns:
    (status, raw_reply, gaps). status is "PASS", "gaps: N", "empty reply
    (not verified)", or "error (...)".
  """
  model = role_model("verifier")
  await safe_log(
      session,
      f"verifier {label}: start (model={model}, until={int(until)}s,"
      f" left={int(max(0.0, budget.remaining()))}s)",
  )
  agent = Agent(
      session,
      role="verifier",
      model=model,
      budget=budget,
      until=until,
      stop=stop,
      mcp=mcp_pool,
      max_tool_rounds=VERIFIER_MAX_TOOL_ROUNDS,
  )
  try:
    reply = await agent.run(prompt=prompt)
  except taskbridge.Cancelled:
    raise
  except Exception as exc:  # pylint: disable=broad-except
    traceback.print_exc()
    print(
        f"verifier failed: {type(exc).__name__}: {exc}",
        file=sys.stderr,
        flush=True,
    )
    await safe_log(
        session,
        f"verifier {label}: error {type(exc).__name__}: {clip(str(exc), 300)}",
    )
    return f"error ({type(exc).__name__})", "", []
  reply = reply or ""
  gaps = parse_verifier_reply(reply)
  if not reply.strip():
    status = "empty reply (not verified)"
  elif gaps:
    status = f"gaps: {len(gaps)}"
  else:
    status = "PASS"
  detail = "" if not gaps else f" — {clip(reply, 800)}"
  await safe_log(session, f"verifier {label}: {status}{detail}")
  return status, reply, gaps


# ===========================================================================
# Task orchestration: plan/execute -> preflight -> verify -> repair -> re-verify
# ===========================================================================


async def run_task(
    session: taskbridge.Session, task_started: float
) -> str:
  """Runs the plan/execute/preflight/verify/repair loop for one task.

  The four ablation switches (DISABLE_PLAN / DISABLE_PREFLIGHT / DISABLE_VERIFY
  / DISABLE_REPAIR) default to on; each skips its stage while keeping the rest
  of the loop, the budget, and the final-message composition intact.
  """
  budget = Budget(session)
  features = dict(ABLATION)
  verifier_model = role_model("verifier")
  session_left = session.time_left()
  left_text = (
      "untimed" if session_left is None else f"{session_left:.0f}s"
  )
  await safe_log(
      session,
      f"start: model={MODEL}, verifier={verifier_model},"
      f" workdir={session.workdir}, budget={budget.budget:.0f}s"
      f" (target={budget.target:.0f}s, session_left={left_text}),"
      f" mcp_servers={len(session.mcp_servers)}",
  )
  # Evidence line: one exact "ablation: plan=... preflight=... ..." log record
  # per task so run logs / frames JSON can identify the configuration.
  await safe_log(session, ablation_summary(features))
  if not features["preflight"]:
    await safe_log(session, "preflight disabled (DISABLE_PREFLIGHT=1)")

  # --- Plan + execute: one worker conversation; it calls record_plan early.
  worker_until = budget.share(WORKER_SHARE)
  worker = Agent(
      session,
      role="worker",
      budget=budget,
      until=worker_until,
      stop=wrap_floor(
          worker_until, budget.share(VERIFY_SHARE), MIN_VERIFY_SEC
      ),
      task_started=task_started,
  )
  summary = ""
  worker_error: str | None = None
  try:
    summary = await worker.run()
  except taskbridge.Cancelled:
    raise
  except Exception as exc:  # pylint: disable=broad-except
    worker_error = f"{type(exc).__name__}: {exc}"
    traceback.print_exc()
    print(f"worker failed: {worker_error}", file=sys.stderr, flush=True)
    await safe_log(session, f"worker failed: {clip(worker_error, 300)}")
    summary = (session.final_message or "").strip()
  summary = (summary or "").strip() or (session.final_message or "").strip()
  mcp_pool = worker.mcp_pool
  plan = worker.plan
  plan_notes: list[dict[str, Any]] = []
  manifest = build_manifest(session, plan, task_started, notes=plan_notes)
  plan_source = (
      "plan"
      if plan_deliverables(plan, manifest["workdir"],
                           manifest["instruction_paths"])
      else ("instruction-fallback" if manifest["deliverables"] else "none")
  )
  listed = ", ".join(
      f"{entry['path']}({entry['kind']})"
      for entry in manifest["deliverables"][:12]
  )
  await safe_log(
      session,
      f"plan: {plan_source}; deliverables={listed or '(none)'};"
      f" instruction_paths={len(manifest['instruction_paths'])}"
      + (f"; worker_error={clip(worker_error, 160)}" if worker_error else "")
      + f"; elapsed={int(budget.elapsed())}s"
      f" left={int(max(0.0, budget.remaining()))}s",
  )
  for note in plan_notes:
    note_text = format_plan_note(note)
    if note_text:
      await safe_log(session, f"plan: {note_text}")

  # --- Preflight / verify / repair loop (max 2 rounds).
  rounds: list[dict[str, Any]] = []
  preflight: dict[str, Any] | None = None
  previous_gaps: list[dict[str, Any]] = []
  unresolved: list[dict[str, Any]] = []
  last_repaired_gaps: list[dict[str, Any]] = []
  post_repair_verified = False
  final_verify: dict[str, Any] | None = None
  final_verify_gaps: list[dict[str, Any]] = []
  need_preflight = True

  for round_no in range(1, MAX_FIX_ROUNDS + 1):
    # (a) Deterministic preflight first: missing/corrupt files are caught
    # without spending verifier model calls. DISABLE_PREFLIGHT=1 skips it.
    if need_preflight:
      if features["preflight"]:
        preflight = await run_preflight(session, manifest, budget)
      else:
        preflight = None
      need_preflight = False
    preflight_gap_list = preflight_gaps(preflight)

    # (b) Fresh read-only verifier, when the budget can afford it.
    v_until = verify_until(budget, round_no)
    if round_no == 1:
      v_min = MIN_VERIFY_SEC
      v_stop = wrap_floor(
          v_until, budget.share(REPAIR_SHARE), MIN_REPAIR_WORK_SEC
      )
    else:
      v_min = MIN_RECHECK_SEC
      v_stop = wrap_floor(
          v_until, repair_until(budget, round_no), MIN_ROUND2_SEC
      )
    record: dict[str, Any] = {
        "round": round_no,
        "preflight": preflight_counts(preflight),
        "verifier": "skipped (not enough time)",
        "gaps": 0,
        "repair": None,
    }
    verifier_gap_list: list[dict[str, Any]] = []
    if not features["verify"]:
      record["verifier"] = "disabled"
      await safe_log(
          session,
          f"round {round_no}: verifier disabled (DISABLE_VERIFY=1)",
      )
    elif budget.can_start(v_until, v_min):
      prompt = build_verifier_prompt(
          session,
          plan,
          summary,
          preflight,
          manifest,
          previous_gaps=previous_gaps if round_no > 1 else None,
      )
      status, _reply, verifier_gap_list = await run_verifier(
          session,
          budget,
          mcp_pool,
          label=f"round {round_no}",
          until=v_until,
          stop=v_stop,
          prompt=prompt,
      )
      record["verifier"] = status
      post_repair_verified = True
    else:
      await safe_log(
          session,
          f"round {round_no}: verifier skipped"
          f" (left={int(max(0.0, budget.remaining()))}s,"
          f" needs {int(v_until + v_min)}s)",
      )

    # (c) Merge hard preflight failures and verifier gaps.
    merged = merge_gaps(preflight_gap_list, verifier_gap_list)
    record["gaps"] = len(merged)
    if not merged:
      rounds.append(record)
      break

    # (d/e) Repair on the worker's conversation with the repair deadline.
    # DISABLE_REPAIR=1: no repair turn; the gaps stay unresolved and the loop
    # goes straight to the final gate/composition after this round.
    if not features["repair"]:
      unresolved = merged
      record["repair"] = "disabled"
      rounds.append(record)
      await safe_log(
          session,
          f"round {round_no}: repair disabled (DISABLE_REPAIR=1);"
          f" {len(merged)} gap(s) left unresolved",
      )
      break
    r_until = repair_until(budget, round_no)
    if round_no == 1:
      # A short repair is still better than none: round 1 only needs
      # MIN_REPAIR_WORK_SEC of work before its deadline. Round 2 is the
      # last-resort round and only starts with at least MIN_ROUND2_SEC left.
      affordable = budget.remaining() - r_until >= MIN_REPAIR_WORK_SEC
    else:
      affordable = (
          budget.remaining() >= MIN_ROUND2_SEC
          and budget.remaining() > r_until + 5.0
      )
    if not affordable:
      unresolved = merged
      record["repair"] = "skipped (not enough time)"
      rounds.append(record)
      await safe_log(
          session,
          f"round {round_no}: repair skipped"
          f" (left={int(max(0.0, budget.remaining()))}s;"
          f" {len(merged)} gap(s) unresolved)",
      )
      break
    if round_no == 1:
      r_stop = wrap_floor(r_until, verify_until(budget, 2), MIN_RECHECK_SEC)
    else:
      r_stop = HARD_STOP_SEC
    worker.until = r_until
    worker.stop = r_stop
    previous_gaps = merged
    last_repaired_gaps = merged
    post_repair_verified = False
    need_preflight = True
    await safe_log(
        session,
        f"round {round_no}: repair start with {len(merged)} gap(s);"
        f" left={int(max(0.0, budget.remaining()))}s until={int(r_until)}s",
    )
    try:
      new_summary = await worker.run(prompt=repair_prompt(merged, round_no))
    except taskbridge.Cancelled:
      raise
    except Exception as exc:  # pylint: disable=broad-except
      traceback.print_exc()
      print(
          f"repair failed: {type(exc).__name__}: {exc}",
          file=sys.stderr,
          flush=True,
      )
      await safe_log(
          session,
          f"round {round_no}: repair error {type(exc).__name__}:"
          f" {clip(str(exc), 300)}",
      )
      record["repair"] = f"error ({type(exc).__name__})"
      rounds.append(record)
      unresolved = merged
      break
    if new_summary and new_summary.strip():
      summary = new_summary.strip()
    record["repair"] = "done"
    rounds.append(record)
    await safe_log(
        session,
        f"round {round_no}: repair done; summary {len(summary)} chars;"
        f" left={int(max(0.0, budget.remaining()))}s",
    )

  # --- Final gate: refresh preflight after the last repair, optionally run a
  # fresh re-verify (up to a third verifier call), then collect open gaps.
  if need_preflight:
    if features["preflight"] and budget.remaining() > 3.0:
      preflight = await run_preflight(session, manifest, budget)
    need_preflight = False
  final_preflight_gaps = preflight_gaps(preflight)
  if last_repaired_gaps and not post_repair_verified:
    if not features["verify"]:
      await safe_log(session, "final re-verify disabled (DISABLE_VERIFY=1)")
    else:
      v_until = verify_until(budget, 2)
      if budget.can_start(v_until, MIN_RECHECK_SEC):
        prompt = build_verifier_prompt(
            session,
            plan,
            summary,
            preflight,
            manifest,
            previous_gaps=last_repaired_gaps,
            final=True,
        )
        status, _reply, final_verify_gaps = await run_verifier(
            session,
            budget,
            mcp_pool,
            label="final re-check",
            until=v_until,
            stop=HARD_STOP_SEC,
            prompt=prompt,
        )
        final_verify = {
            "verifier": status,
            "gaps": len(final_verify_gaps),
        }
        post_repair_verified = True
      else:
        await safe_log(
            session,
            "final re-verify skipped"
            f" (left={int(max(0.0, budget.remaining()))}s)",
        )
  combined_final = merge_gaps(
      final_preflight_gaps, final_verify_gaps if final_verify else []
  )
  if final_verify is not None:
    unresolved = combined_final
  else:
    unresolved = merge_gaps(unresolved, final_preflight_gaps)
  # With DISABLE_VERIFY=1 there is no independent re-check to miss: remaining
  # deterministic failures are already in `unresolved`, so do not add the
  # "not re-verified after the final repair" note.
  unverified_gaps = (
      list(last_repaired_gaps)
      if last_repaired_gaps
      and not post_repair_verified
      and features["verify"]
      else []
  )
  if not summary:
    summary = (session.final_message or "").strip()
  final = compose_final(
      summary=summary,
      plan=plan,
      manifest=manifest,
      preflight=preflight,
      rounds=rounds,
      final_verify=final_verify,
      unresolved=unresolved,
      unverified_gaps=unverified_gaps,
      budget=budget,
  )
  if not final.strip():
    final = "The task finished, but no summary was produced."
  session.final_message = final
  await safe_log(session, f"done: {clip(final, 400)}")
  return final


async def solve(session: taskbridge.Session) -> str:
  """Runs the plan/verify/repair pipeline on `session` and returns the answer.

  Never lets a harness bug crash a graded task: any exception is logged to
  stderr and the best available summary (or a composed fallback) is returned.

  Args:
    session: Active task session.

  Returns:
    A non-empty final message string.
  """
  task_started = time.time()
  print(
      f"task: workdir {session.workdir}, model {MODEL},"
      f" verifier {role_model('verifier')},"
      f" {len(session.mcp_servers)} MCP server(s)",
      file=sys.stderr,
      flush=True,
  )
  try:
    return await run_task(session, task_started)
  except taskbridge.Cancelled:
    print("cancelled: returning the summary so far", file=sys.stderr, flush=True)
    return (session.final_message or "").strip() or "(stopped: time is up)"
  except Exception as exc:  # pylint: disable=broad-except
    traceback.print_exc()
    print(
        f"harness error: {type(exc).__name__}: {exc}",
        file=sys.stderr,
        flush=True,
    )
    return (session.final_message or "").strip() or (
        f"(the harness stopped early: {type(exc).__name__}:"
        f" {clip(str(exc), 300)})"
    )


if __name__ == "__main__":
  taskbridge.run(solve)
