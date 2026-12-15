#!/usr/bin/env python3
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

"""Tests for serve.py's budget math, role/model selection, plan manifest,
verifier-reply parsing, and final-message composition (stdlib only).

Run from the harness directory:

    python3 tests/test_budget.py

`serve.py` imports `openai` and `taskbridge` at module import time; when those
third-party modules are not installed on the test host, minimal stand-ins are
injected into `sys.modules` so the pure logic can be tested without a model
endpoint.  Nothing here touches the network or the task container.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
  sys.path.insert(0, ROOT)

# Defaults for module-level env reads in serve.py; individual tests patch
# module globals or restore the environment.
os.environ.setdefault("MODEL_NAME", "worker-model")
os.environ.setdefault("MODEL_API", "google-cloud/worker-model")
os.environ.setdefault("TASK_BUDGET_SEC", "3600")
os.environ.setdefault("MAX_OUTPUT_TOKENS", "16000")
os.environ.setdefault("COMPACT_AT_TOKENS", "150000")
os.environ.setdefault("CONTEXT_WINDOW", "4194304")
for _name in (
    "VERIFIER_MODEL",
    "PLANNER_MODEL",
    "REASONING_EFFORT",
    "DISABLE_PLAN",
    "DISABLE_PREFLIGHT",
    "DISABLE_VERIFY",
    "DISABLE_REPAIR",
    "WORKER_NUDGE",
):
  os.environ.pop(_name, None)


def _install_stubs() -> None:
  """Installs minimal openai/taskbridge stand-ins if the real ones are absent."""
  try:
    import openai  # noqa: F401  pylint: disable=unused-import,import-outside-toplevel
    import taskbridge  # noqa: F401  pylint: disable=unused-import,import-outside-toplevel
    return
  except Exception:  # pylint: disable=broad-except
    pass

  openai_stub = types.ModuleType("openai")

  class OpenAIError(Exception):
    pass

  class APIError(OpenAIError):
    pass

  class APIStatusError(APIError):
    def __init__(self, message="", status_code=None, response=None):
      super().__init__(message)
      self.status_code = status_code
      self.response = response

  class AsyncOpenAI:
    def __init__(self, **kwargs):
      self.kwargs = kwargs

  openai_stub.OpenAIError = OpenAIError
  openai_stub.APIError = APIError
  openai_stub.APIStatusError = APIStatusError
  openai_stub.AsyncOpenAI = AsyncOpenAI
  sys.modules["openai"] = openai_stub

  tb_stub = types.ModuleType("taskbridge")

  class Cancelled(Exception):
    pass

  class TaskError(Exception):
    pass

  class MCPError(RuntimeError):
    pass

  class MCPClient:
    def __init__(self, session, url, *, client="harness", timeout_sec=300):
      self.session, self.url, self.client = session, url, client
      self.timeout_sec = timeout_sec
      self.headers = {}

  tb_stub.Cancelled = Cancelled
  tb_stub.TaskError = TaskError
  tb_stub.MCPError = MCPError
  tb_stub.MCPClient = MCPClient
  tb_stub.positive_int = lambda value, default, cap=None: (
      default if value is None else int(value)
  )
  tb_stub.time_share = lambda left, reserve, fraction=0.25: left
  sys.modules["taskbridge"] = tb_stub


_install_stubs()
import serve  # noqa: E402  pylint: disable=wrong-import-position


class FakeSession:
  """Minimal taskbridge.Session stand-in for pure-logic tests."""

  def __init__(
      self,
      left: float | None = None,
      *,
      workdir: str = "/app",
      instruction: str = "",
      limits: dict | None = None,
      mcp_servers: list | None = None,
  ):
    self._left = left
    self.workdir = workdir
    self.instruction = instruction
    self.limits = limits or {}
    self.mcp_servers = mcp_servers or []
    self.final_message = ""
    self.logs: list[str] = []
    self.usage_records: list[tuple] = []

  def time_left(self) -> float | None:
    return self._left

  async def log(self, text: str) -> None:
    self.logs.append(text)

  async def usage(self, *args) -> None:
    self.usage_records.append(args)


class FixedBudget(serve.Budget):
  """Budget stand-in with a fixed remaining time (no clock/session needed)."""

  def __init__(self, budget: float, remaining: float, elapsed: float = 0.0):
    self.budget = budget
    self._remaining = remaining
    self._elapsed = elapsed

  def remaining(self) -> float:
    return self._remaining

  def elapsed(self) -> float:
    return self._elapsed

  def share(self, fraction: float) -> float:
    return self.budget * fraction


class BudgetTests(unittest.TestCase):
  """Effective budget and phase arithmetic."""

  def test_effective_budget_is_capped_by_session_left(self) -> None:
    budget = serve.Budget(FakeSession(4000), target=3600)
    self.assertAlmostEqual(budget.budget, 3600, delta=1)
    self.assertLessEqual(budget.remaining(), 3600)
    self.assertGreater(budget.remaining(), 3590)

  def test_short_session_caps_budget_and_never_exceeds_it(self) -> None:
    session = FakeSession(1000)
    budget = serve.Budget(session, target=3600)
    self.assertAlmostEqual(budget.budget, 970, delta=1)
    self.assertLessEqual(budget.remaining(), 970)
    self.assertGreater(budget.remaining(), 960)
    self.assertLessEqual(budget.remaining(), session.time_left())

  def test_tiny_session_floor_is_30s_but_remaining_never_exceeds_session(self) -> None:
    session = FakeSession(20)
    budget = serve.Budget(session, target=3600)
    self.assertEqual(budget.budget, 30)
    self.assertLessEqual(budget.remaining(), 20.1)

  def test_untimed_session_uses_target(self) -> None:
    budget = serve.Budget(FakeSession(None), target=3600)
    self.assertEqual(budget.budget, 3600)
    self.assertLessEqual(budget.remaining(), 3600)
    self.assertGreater(budget.remaining(), 3590)

  def test_smoke_and_mcp_budgets(self) -> None:
    self.assertEqual(serve.Budget(FakeSession(600), target=3600).budget, 570)
    self.assertEqual(serve.Budget(FakeSession(420), target=3600).budget, 390)

  def test_phase_shares_v2(self) -> None:
    # 60-min target: worker 36 min (60%), verifier 6 min work, repair round 1
    # ~10.8 min work / ~14.5 min including wrap-up, round 2 ~3 min.
    self.assertEqual(serve.WORKER_SHARE, 0.40)
    self.assertEqual(serve.VERIFY_SHARE, 0.30)
    self.assertEqual(serve.REPAIR_SHARE, 0.12)
    self.assertEqual(serve.REVERIFY_SHARE, 0.05)
    self.assertEqual(serve.MIN_REPAIR_WORK_SEC, 90.0)
    self.assertEqual(serve.MIN_ROUND2_SEC, 90.0)
    self.assertEqual(serve.FINAL_MARGIN_SEC, 15.0)
    self.assertEqual(serve.HARD_STOP_SEC, 30.0)
    b = FixedBudget(3600, 3600)
    self.assertEqual(b.share(serve.WORKER_SHARE), 1440)
    self.assertEqual(b.share(serve.VERIFY_SHARE), 1080)
    self.assertEqual(b.share(serve.REPAIR_SHARE), 432)
    self.assertEqual(serve.verify_until(b, 2), 180)
    self.assertEqual(serve.repair_until(b, 1), 432)
    # Worker work phase: 3600 - 1440 = 2160 s = 36 min.
    self.assertEqual(3600 - b.share(serve.WORKER_SHARE), 2160)

  def test_wrap_floor_math(self) -> None:
    # Default 60-min task: worker summary stops at 1155s (leaves verify room).
    self.assertEqual(serve.wrap_floor(1440, 1080, 75), 1155)
    # First verifier summary stops at 522s (leaves repair room).
    self.assertEqual(serve.wrap_floor(1080, 432, 90), 522)
    # Repair round 1 summary stops at 210s (leaves re-verify room).
    self.assertEqual(serve.wrap_floor(432, 180, 30), 210)
    # Second verifier summary stops at 135s (leaves repair-2 room).
    self.assertEqual(serve.wrap_floor(180, 45, 90), 135)
    # No next stage: hard stop.
    self.assertEqual(serve.wrap_floor(100, None), 30)
    # Short budgets fall back to the hard stop when the next window cannot fit.
    self.assertEqual(serve.wrap_floor(240, 180, 75), 30)
    self.assertEqual(serve.wrap_floor(720, 540, 75), 615)
    self.assertEqual(serve.wrap_floor(960, 720, 75), 795)

  def test_phase_thresholds_scale_with_budget(self) -> None:
    b3600 = FixedBudget(3600, 3600)
    self.assertEqual(serve.verify_until(b3600, 1), 1080)
    self.assertEqual(serve.verify_until(b3600, 2), 180)
    self.assertEqual(serve.repair_until(b3600, 1), 432)
    self.assertEqual(serve.repair_until(b3600, 2), 45)
    b2400 = FixedBudget(2400, 2400)
    self.assertEqual(serve.verify_until(b2400, 1), 720)
    self.assertEqual(serve.verify_until(b2400, 2), 120)
    self.assertEqual(serve.repair_until(b2400, 1), 288)
    b1800 = FixedBudget(1800, 1800)
    self.assertEqual(serve.verify_until(b1800, 1), 540)
    self.assertEqual(serve.verify_until(b1800, 2), 90)
    self.assertEqual(serve.repair_until(b1800, 1), 216)
    b570 = FixedBudget(570, 570)
    self.assertAlmostEqual(serve.verify_until(b570, 1), 171.0)
    self.assertEqual(serve.verify_until(b570, 2), 45)
    self.assertAlmostEqual(serve.repair_until(b570, 1), 68.4)
    self.assertEqual(serve.repair_until(b570, 2), 45)
    b420 = FixedBudget(420, 420)
    self.assertAlmostEqual(serve.verify_until(b420, 1), 126.0)
    self.assertEqual(serve.verify_until(b420, 2), 45)
    b900 = FixedBudget(900, 900)
    self.assertEqual(serve.verify_until(b900, 1), 270)
    self.assertEqual(serve.repair_until(b900, 1), 108)

  def test_verifier_start_gating(self) -> None:
    # First verifier starts only with verify_until + 75 s left.
    # B=3600: worker wrap threshold 1440, wrap-up floor 1155; 1155 - 1080 =
    # 75 >= 75 -> a first verifier can start even from the worker's wrap floor.
    b3600 = FixedBudget(3600, 3600)
    self.assertTrue(
        FixedBudget(3600, 1155).can_start(
            serve.verify_until(b3600, 1), serve.MIN_VERIFY_SEC
        )
    )
    self.assertFalse(
        FixedBudget(3600, 1140).can_start(
            serve.verify_until(b3600, 1), serve.MIN_VERIFY_SEC
        )
    )
    # B=600: worker wraps at 0.40*B = 240 s; verify_until = 180; 240 - 180 = 60
    # < 75 -> skipped if the worker runs to its wrap threshold. An early
    # finish with 300 s left can start it (300 - 180 = 120 >= 75).
    b600 = FixedBudget(600, 240)
    self.assertFalse(
        b600.can_start(serve.verify_until(b600, 1), serve.MIN_VERIFY_SEC)
    )
    early600 = FixedBudget(600, 300)
    self.assertTrue(
        early600.can_start(
            serve.verify_until(early600, 1), serve.MIN_VERIFY_SEC
        )
    )
    # B=570 (kit smoke): worker wraps at 228 s; 228 - 171 = 57 < 75 -> skip.
    b570 = FixedBudget(570, 228)
    self.assertFalse(
        b570.can_start(serve.verify_until(b570, 1), serve.MIN_VERIFY_SEC)
    )
    # It can start once at least 171 + 75 = 246 s remain.
    self.assertTrue(
        FixedBudget(570, 246).can_start(171, serve.MIN_VERIFY_SEC)
    )
    # B=420 (kit MCP): worker wraps at 168 s; 168 - 126 = 42 < 75.
    b420 = FixedBudget(420, 168)
    self.assertFalse(
        b420.can_start(serve.verify_until(b420, 1), serve.MIN_VERIFY_SEC)
    )
    # Repair round 1: affordable when remaining >= repair_until + 90 s.
    # B=3600: repair_until = 432 -> needs remaining >= 522.
    b3600 = FixedBudget(3600, 3600)
    self.assertTrue(
        FixedBudget(3600, 540).can_start(
            serve.repair_until(b3600, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )
    self.assertTrue(
        FixedBudget(3600, 522).can_start(
            serve.repair_until(b3600, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )
    self.assertFalse(
        FixedBudget(3600, 520).can_start(
            serve.repair_until(b3600, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )
    # B=1800: repair_until = 216 -> needs remaining >= 306 (the verifier's
    # wrap floor is 306; even a slow verifier summary leaves exactly 90 s).
    b1800 = FixedBudget(1800, 1800)
    self.assertEqual(serve.repair_until(b1800, 1), 216)
    self.assertEqual(serve.wrap_floor(540, 216, 90), 306)
    self.assertTrue(
        FixedBudget(1800, 540).can_start(
            serve.repair_until(b1800, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )
    self.assertTrue(
        FixedBudget(1800, 306).can_start(
            serve.repair_until(b1800, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )
    self.assertFalse(
        FixedBudget(1800, 300).can_start(
            serve.repair_until(b1800, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )
    # B=2400: repair_until = 288 -> needs remaining >= 378.
    b2400 = FixedBudget(2400, 2400)
    self.assertTrue(
        FixedBudget(2400, 378).can_start(
            serve.repair_until(b2400, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )
    self.assertFalse(
        FixedBudget(2400, 360).can_start(
            serve.repair_until(b2400, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )
    # Short mock smoke budget (B=210): repair_until = 25.2; needs remaining
    # >= 115.2. At left=120 repair can run; at left=100 it is skipped.
    short = FixedBudget(210, 120)
    self.assertTrue(
        short.can_start(
            serve.repair_until(short, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )
    too_late_short = FixedBudget(210, 100)
    self.assertFalse(
        too_late_short.can_start(
            serve.repair_until(too_late_short, 1), serve.MIN_REPAIR_WORK_SEC
        )
    )

  def test_second_repair_requires_90s(self) -> None:
    b = FixedBudget(3600, 95)
    self.assertTrue(b.remaining() >= serve.MIN_ROUND2_SEC)
    b2 = FixedBudget(3600, 80)
    self.assertFalse(b2.remaining() >= serve.MIN_ROUND2_SEC)


class RoleAndModelTests(unittest.TestCase):
  """role_model overrides are local-only; per-agent model/effort wiring."""

  def setUp(self) -> None:
    self._saved = {
        "MODEL": serve.MODEL,
        "MODEL_API": serve.MODEL_API,
        "VERIFIER_MODEL": os.environ.get("VERIFIER_MODEL"),
        "REASONING_EFFORT": os.environ.get("REASONING_EFFORT"),
    }

  def tearDown(self) -> None:
    serve.MODEL = self._saved["MODEL"]
    serve.MODEL_API = self._saved["MODEL_API"]
    for key in ("VERIFIER_MODEL", "REASONING_EFFORT"):
      value = self._saved[key]
      if value is None:
        os.environ.pop(key, None)
      else:
        os.environ[key] = value

  def test_verifier_override_ignored_for_google_cloud(self) -> None:
    serve.MODEL = "google-cloud/claude-opus-5-5"
    serve.MODEL_API = "google-cloud/claude-opus-5-5"
    os.environ["VERIFIER_MODEL"] = "iceman-contributor-free"
    self.assertEqual(serve.role_model("verifier"), "google-cloud/claude-opus-5-5")
    self.assertEqual(serve.role_model("worker"), "google-cloud/claude-opus-5-5")

  def test_verifier_override_honored_for_local_openai_compatible(self) -> None:
    serve.MODEL = "ple-worker"
    serve.MODEL_API = "openai-compatible/ple-worker"
    os.environ["VERIFIER_MODEL"] = "iceman-contributor-free"
    self.assertEqual(serve.role_model("verifier"), "iceman-contributor-free")
    self.assertEqual(serve.role_model("worker"), "ple-worker")
    os.environ.pop("VERIFIER_MODEL")
    self.assertEqual(serve.role_model("verifier"), "ple-worker")

  def test_agent_per_role_model_effort_and_tools(self) -> None:
    worker = serve.Agent(
        FakeSession(4000), role="worker", model="google-cloud/claude-opus-5-5"
    )
    self.assertEqual(worker.model, "google-cloud/claude-opus-5-5")
    self.assertEqual(worker.effort, {"reasoning_effort": "max"})
    worker_tools = {t["function"]["name"] for t in worker.tools}
    self.assertTrue(
        {"bash", "read_file", "write_file", "edit_file", "record_plan"}
        <= worker_tools
    )
    verifier = serve.Agent(
        FakeSession(4000), role="verifier", model="iceman-contributor-free"
    )
    self.assertEqual(verifier.effort, {"reasoning_effort": "high"})
    verifier_tools = {t["function"]["name"] for t in verifier.tools}
    self.assertEqual(verifier_tools, {"bash", "read_file"})
    self.assertTrue(verifier.read_only)
    self.assertFalse(worker.read_only)

  def test_agent_remaining_uses_effective_budget(self) -> None:
    agent = serve.Agent(FakeSession(4000), role="worker")
    self.assertLessEqual(agent.remaining(), 3600)
    self.assertGreater(agent.remaining(), 3590)
    short = serve.Agent(FakeSession(1000), role="worker")
    self.assertLessEqual(short.remaining(), 970)
    self.assertGreater(short.remaining(), 960)

  def test_compact_at_honors_compact_threshold(self) -> None:
    agent = serve.Agent(FakeSession(4000))
    agent.context_window = 4194304
    agent.output_ceiling = 16000
    self.assertEqual(agent.compact_at(), serve.COMPACT_AT_TOKENS)
    agent.context_window = 131072
    agent.output_ceiling = 32000
    self.assertEqual(agent.compact_at(), 131072 - 32000 - 1024)
    agent.context_window = None
    self.assertEqual(agent.compact_at(), serve.COMPACT_AT_TOKENS)

  def test_retry_after_parsing(self) -> None:
    class Response:
      def __init__(self, headers):
        self.headers = headers

    class Exc(Exception):
      def __init__(self, headers=None):
        self.response = Response(headers) if headers is not None else None

    self.assertIsNone(serve.retry_after_seconds(Exception("x")))
    self.assertIsNone(serve.retry_after_seconds(Exc({"retry-after": "nope"})))
    self.assertEqual(
        serve.retry_after_seconds(Exc({"retry-after": "7"})), 7.0
    )
    self.assertIsNone(
        serve.retry_after_seconds(Exc({"retry-after": "99999999999"}))
    )


class MirrorAndModuleTests(unittest.TestCase):
  """Local-dev tool-result mirroring toggle and harness.py re-exports."""

  def setUp(self) -> None:
    self._saved = {
        "MODEL_API": serve.MODEL_API,
        "MIRROR_TOOL_RESULTS": os.environ.get("MIRROR_TOOL_RESULTS"),
    }

  def tearDown(self) -> None:
    serve.MODEL_API = self._saved["MODEL_API"]
    value = self._saved["MIRROR_TOOL_RESULTS"]
    if value is None:
      os.environ.pop("MIRROR_TOOL_RESULTS", None)
    else:
      os.environ["MIRROR_TOOL_RESULTS"] = value

  def test_mirror_auto_follows_model_api(self) -> None:
    os.environ.pop("MIRROR_TOOL_RESULTS", None)
    serve.MODEL_API = "openai-compatible/ple-worker"
    self.assertTrue(serve.mirror_tool_results())
    serve.MODEL_API = "google-cloud/claude-opus-5-5"
    self.assertFalse(serve.mirror_tool_results())

  def test_mirror_force_on_and_off(self) -> None:
    serve.MODEL_API = "google-cloud/claude-opus-5-5"
    os.environ["MIRROR_TOOL_RESULTS"] = "1"
    self.assertTrue(serve.mirror_tool_results())
    serve.MODEL_API = "openai-compatible/ple-worker"
    os.environ["MIRROR_TOOL_RESULTS"] = "0"
    self.assertFalse(serve.mirror_tool_results())

  def test_agent_sets_mirror_flag(self) -> None:
    serve.MODEL_API = "openai-compatible/ple-worker"
    os.environ.pop("MIRROR_TOOL_RESULTS", None)
    self.assertTrue(serve.Agent(FakeSession(4000)).mirror_results)
    serve.MODEL_API = "google-cloud/claude-opus-5-5"
    self.assertFalse(serve.Agent(FakeSession(4000)).mirror_results)

  def test_harness_module_reexports_public_surface(self) -> None:
    import harness  # noqa: E402  pylint: disable=import-outside-toplevel

    self.assertIs(harness.solve, serve.solve)
    self.assertIs(harness.run_task, serve.run_task)
    self.assertIs(harness.Agent, serve.Agent)
    self.assertIs(harness.Budget, serve.Budget)
    for name in ("build_manifest", "merge_gaps", "parse_verifier_reply",
                 "role_model", "parse_ablation", "ablation_summary"):
      self.assertIn(name, harness.__all__)
    self.assertEqual(harness.ABLATION, serve.ABLATION)


class AblationTests(unittest.TestCase):
  """DISABLE_* switch parsing and plan-tool gating."""

  def setUp(self) -> None:
    self._saved_ablation = dict(serve.ABLATION)
    self._saved_env = {
        name: os.environ.get(name)
        for name in ("DISABLE_PLAN", "DISABLE_PREFLIGHT", "DISABLE_VERIFY",
                     "DISABLE_REPAIR")
    }

  def tearDown(self) -> None:
    serve.ABLATION = self._saved_ablation
    for name, value in self._saved_env.items():
      if value is None:
        os.environ.pop(name, None)
      else:
        os.environ[name] = value

  def test_default_is_full_pipeline(self) -> None:
    self.assertEqual(
        serve.parse_ablation({}),
        {"plan": True, "preflight": True, "verify": True, "repair": True},
    )
    self.assertEqual(
        serve.parse_ablation({
            "DISABLE_PLAN": "0",
            "DISABLE_PREFLIGHT": "false",
            "DISABLE_VERIFY": "",
            "DISABLE_REPAIR": "no",
        }),
        {"plan": True, "preflight": True, "verify": True, "repair": True},
    )
    # test_budget pops DISABLE_* before importing serve, so the module default
    # must be the full pipeline.
    self.assertEqual(
        serve.ABLATION,
        {"plan": True, "preflight": True, "verify": True, "repair": True},
    )

  def test_disable_values(self) -> None:
    for truthy in ("1", "true", "TRUE", " yes ", "on"):
      self.assertEqual(
          serve.parse_ablation({"DISABLE_PLAN": truthy}),
          {"plan": False, "preflight": True, "verify": True, "repair": True},
          truthy,
      )
    self.assertEqual(
        serve.parse_ablation({"DISABLE_PREFLIGHT": "1"}),
        {"plan": True, "preflight": False, "verify": True, "repair": True},
    )
    self.assertEqual(
        serve.parse_ablation({"DISABLE_VERIFY": "1"}),
        {"plan": True, "preflight": True, "verify": False, "repair": True},
    )
    self.assertEqual(
        serve.parse_ablation({"DISABLE_REPAIR": "1"}),
        {"plan": True, "preflight": True, "verify": True, "repair": False},
    )

  def test_ladder_configs(self) -> None:
    a0 = serve.parse_ablation({
        "DISABLE_PLAN": "1", "DISABLE_PREFLIGHT": "1",
        "DISABLE_VERIFY": "1", "DISABLE_REPAIR": "1",
    })
    self.assertEqual(
        serve.ablation_summary(a0),
        "ablation: plan=off preflight=off verify=off repair=off",
    )
    a1 = serve.parse_ablation({
        "DISABLE_PREFLIGHT": "1", "DISABLE_VERIFY": "1",
        "DISABLE_REPAIR": "1",
    })
    self.assertEqual(
        serve.ablation_summary(a1),
        "ablation: plan=on preflight=off verify=off repair=off",
    )
    a2 = serve.parse_ablation({"DISABLE_VERIFY": "1", "DISABLE_REPAIR": "1"})
    self.assertEqual(
        serve.ablation_summary(a2),
        "ablation: plan=on preflight=on verify=off repair=off",
    )
    a3 = serve.parse_ablation({"DISABLE_REPAIR": "1"})
    self.assertEqual(
        serve.ablation_summary(a3),
        "ablation: plan=on preflight=on verify=on repair=off",
    )
    self.assertEqual(
        serve.ablation_summary(serve.parse_ablation({})),
        "ablation: plan=on preflight=on verify=on repair=on",
    )

  def test_parse_ablation_reads_environment_when_not_given(self) -> None:
    os.environ["DISABLE_PLAN"] = "1"
    os.environ["DISABLE_REPAIR"] = "true"
    flags = serve.parse_ablation()
    self.assertFalse(flags["plan"])
    self.assertTrue(flags["preflight"])
    self.assertTrue(flags["verify"])
    self.assertFalse(flags["repair"])
    os.environ.pop("DISABLE_PLAN")
    os.environ.pop("DISABLE_REPAIR")
    self.assertTrue(serve.parse_ablation()["plan"])
    self.assertEqual(
        serve.ablation_summary(),
        "ablation: plan=on preflight=on verify=on repair=on",
    )

  def test_plan_switch_controls_tool_and_prompt(self) -> None:
    # Default: record_plan offered and instructed.
    worker = serve.Agent(FakeSession(4000), role="worker")
    self.assertIn("record_plan", {t["function"]["name"] for t in worker.tools})
    self.assertIn("call record_plan", worker.system_prompt(""))
    # DISABLE_PLAN=1: absent from tools, no instruction, calls are refused.
    serve.ABLATION = serve.parse_ablation({"DISABLE_PLAN": "1"})
    worker = serve.Agent(FakeSession(4000), role="worker")
    names = {t["function"]["name"] for t in worker.tools}
    self.assertEqual(names, {"bash", "read_file", "write_file", "edit_file"})
    prompt = worker.system_prompt("")
    self.assertNotIn("record_plan", prompt)
    self.assertIn("edit_file.", prompt)
    result = asyncio.run(
        worker.run_tool("record_plan", {"deliverables": [{"path": "x"}]})
    )
    self.assertIn("disabled", result)
    self.assertIsNone(worker.plan)
    # Verifier tools are unchanged by the plan switch.
    verifier = serve.Agent(FakeSession(4000), role="verifier")
    self.assertEqual(
        {t["function"]["name"] for t in verifier.tools},
        {"bash", "read_file"},
    )

  def test_preflight_disabled_note_and_summary(self) -> None:
    self.assertTrue(serve.summarize_preflight(None)["disabled"])
    self.assertEqual(serve.summarize_preflight(None)["checks"], [])
    note = serve.verification_note(
        None,
        [{"round": 1, "verifier": "disabled", "repair": None}],
        None,
        [],
        [],
        FixedBudget(3600, 3600, elapsed=5.0),
    )
    self.assertIn("preflight: disabled", note)
    self.assertIn("round 1: verifier disabled", note)
    self.assertNotIn("0 pass", note)

  def test_disabled_repair_and_verify_note_wording(self) -> None:
    merged = serve.merge_gaps([{
        "source": "preflight", "severity": "hard",
        "requirement": "preflight format check at /app/out.zip must pass",
        "evidence": "not a valid zip", "fix": "rebuild it",
        "path": "/app/out.zip", "raw": "",
    }], [])
    note = serve.verification_note(
        {"ok": False, "checks": [
            {"path": "/app/out.zip", "check": "format", "status": "fail"},
        ]},
        [{"round": 1, "verifier": "disabled", "repair": "disabled"}],
        None,
        merged,
        [],
        FixedBudget(3600, 3600, elapsed=5.0),
    )
    self.assertIn("round 1: verifier disabled -> repair disabled", note)
    self.assertIn("unresolved:", note)
    self.assertIn("G-01", note)


class CheckpointSession(FakeSession):
  """FakeSession with a real temp workdir and subprocess exec.

  Used by the checkpoint-preflight tests: worker paths resolve directly under
  `workdir`, and `/tmp/ple_*` scratch files map into a private temp dir so the
  real `preflight.py` runs via `python3` exactly as in the task container.
  """

  def __init__(self, workdir: str, *, instruction: str = "", left=None):
    super().__init__(left, workdir=workdir, instruction=instruction)
    self._tmp = tempfile.mkdtemp(prefix="ple-nudge-tmp-")
    self.exec_calls = 0

  def cleanup(self) -> None:
    shutil.rmtree(self._tmp, ignore_errors=True)

  def _map(self, path: str) -> str:
    if path == self.workdir or path.startswith(self.workdir + "/"):
      return path
    if path.startswith("/tmp/"):
      return os.path.join(self._tmp, os.path.basename(path))
    return os.path.join(self.workdir, path)

  async def write_file(self, path, data, append=False):
    local = self._map(path)
    os.makedirs(os.path.dirname(local), exist_ok=True)
    with open(local, "ab" if append else "wb") as handle:
      handle.write(data.encode() if isinstance(data, str) else data)
    return os.path.getsize(local)

  async def read_file(self, path):
    with open(self._map(path), "rb") as handle:
      return handle.read()

  async def exec(self, command, timeout_sec=120):
    self.exec_calls += 1
    cmd = command.replace("/tmp/ple_", os.path.join(self._tmp, "ple_"))
    proc = subprocess.run(
        ["bash", "-c", cmd], cwd=self.workdir, capture_output=True, text=True,
        timeout=30,
    )
    return {
        "exit_code": proc.returncode,
        "output": ((proc.stdout or "") + (proc.stderr or ""))[-100000:],
        "truncated": False,
        "timed_out": False,
    }


class WorkerNudgeTests(unittest.TestCase):
  """Worker checkpoint-nudge scheduling, gating, and prompt text."""

  def setUp(self) -> None:
    self._saved_env = {
        name: os.environ.get(name)
        for name in ("WORKER_NUDGE", "CHECKPOINT_PREFLIGHT")
    }
    self._saved_ablation = dict(serve.ABLATION)
    os.environ.pop("WORKER_NUDGE", None)
    os.environ.pop("CHECKPOINT_PREFLIGHT", None)
    serve.ABLATION = serve.parse_ablation({})

  def tearDown(self) -> None:
    serve.ABLATION = self._saved_ablation
    for name, value in self._saved_env.items():
      if value is None:
        os.environ.pop(name, None)
      else:
        os.environ[name] = value

  def test_nudge_schedule_constants_v2(self) -> None:
    self.assertEqual(serve.NUDGE_FRACTIONS, (0.45, 0.65))
    self.assertEqual(serve.NUDGE_ROUNDS, (20, 40))
    self.assertEqual(serve.NUDGE_MIN_LEAD_SEC, 20.0)
    self.assertEqual(serve.CHECKPOINT_PREFLIGHT_MIN_REMAINING_SEC, 45.0)

  def test_worker_nudge_gating(self) -> None:
    self.assertTrue(serve.worker_nudge_enabled("worker", {}))
    self.assertTrue(
        serve.worker_nudge_enabled("worker", {"WORKER_NUDGE": "auto"})
    )
    for on in ("1", "true", " TRUE ", "yes", "on"):
      self.assertTrue(
          serve.worker_nudge_enabled("worker", {"WORKER_NUDGE": on}), on
      )
    for off in ("0", "false", "no", "off", "disabled"):
      self.assertFalse(
          serve.worker_nudge_enabled("worker", {"WORKER_NUDGE": off}), off
      )
    # The verifier never gets nudges, even when WORKER_NUDGE forces them on.
    for on in ("auto", "1", "true"):
      self.assertFalse(
          serve.worker_nudge_enabled("verifier", {"WORKER_NUDGE": on}), on
      )
    os.environ["WORKER_NUDGE"] = "0"
    self.assertFalse(serve.worker_nudge_enabled("worker"))
    os.environ["WORKER_NUDGE"] = "1"
    self.assertTrue(serve.worker_nudge_enabled("worker"))
    os.environ.pop("WORKER_NUDGE")

  def test_plan_from_work_allocation_not_wall_clock(self) -> None:
    # B=3600 with WORKER_SHARE=0.40: worker until 1440 -> allocation 2160.
    plan = serve.worker_nudge_plan(3600, 1440)
    self.assertEqual(plan["allocation"], 2160)
    self.assertEqual(
        [c["kind"] for c in plan["checkpoints"]],
        ["checkpoint", "final_stretch"],
    )
    self.assertAlmostEqual(plan["checkpoints"][0]["elapsed"], 0.45 * 2160)
    self.assertAlmostEqual(plan["checkpoints"][1]["elapsed"], 0.65 * 2160)
    self.assertEqual(
        [c["rounds"] for c in plan["checkpoints"]], [20, 40]
    )
    self.assertEqual(plan["fired"], [False, False])
    # Allocations never go negative (tiny budgets where the floor is the hard
    # stop), and the schedule scales with the remaining budget, not task time.
    self.assertEqual(serve.worker_nudge_plan(30, 30)["allocation"], 0.0)
    small = serve.worker_nudge_plan(120, 33.6)
    self.assertAlmostEqual(small["allocation"], 86.4)
    self.assertAlmostEqual(small["checkpoints"][0]["elapsed"], 0.45 * 86.4)
    self.assertAlmostEqual(small["checkpoints"][1]["elapsed"], 0.65 * 86.4)

  def test_due_triggers_time_or_tool_rounds(self) -> None:
    plan = serve.worker_nudge_plan(3600, 1440)
    self.assertEqual(serve.worker_nudge_due(plan, 0.0, 0, 3600), [])
    # 45% of the 2160 s allocation: elapsed 972 s, work_left 1188 s
    # (19.8 -> 20 minutes).
    elapsed = 0.45 * 2160
    due = serve.worker_nudge_due(plan, elapsed, 0, 3600 - elapsed)
    self.assertEqual([d["kind"] for d in due], ["checkpoint"])
    self.assertIn(
        "Checkpoint: about 20 minutes of your work phase remain.",
        due[0]["message"],
    )
    self.assertIn(
        "If you have not yet written a complete valid-format version of every"
        " required deliverable at its exact path, do that now, then improve"
        " it.",
        due[0]["message"],
    )
    self.assertIn("Do not wait until the end.", due[0]["message"])
    # Round trigger: 20 tool rounds fires the 45% nudge with no elapsed time.
    due = serve.worker_nudge_due(plan, 0.0, 20, 3600)
    self.assertEqual([d["kind"] for d in due], ["checkpoint"])
    self.assertEqual(due[0]["work_left"], 2160)
    self.assertEqual(serve.worker_nudge_due(plan, 0.0, 19, 3600), [])
    # One-time each: once fired, the checkpoint is not due again.
    plan["fired"][0] = True
    self.assertEqual(serve.worker_nudge_due(plan, 0.0, 25, 3600), [])
    # 65% time trigger (45% already fired): elapsed 1404 s, work_left 756 s
    # (12.6 -> 13 minutes).
    elapsed = 0.65 * 2160
    due = serve.worker_nudge_due(plan, elapsed, 0, 3600 - elapsed)
    self.assertEqual([d["kind"] for d in due], ["final_stretch"])
    self.assertIn(
        "Final stretch: about 13 minutes remain for your work.",
        due[0]["message"],
    )
    self.assertIn(
        "Make sure every required deliverable exists, opens, and is non-empty;"
        " fix the most important gaps first.",
        due[0]["message"],
    )
    # Round trigger: 40 tool rounds fires the final-stretch nudge when 45% is
    # fired.
    due = serve.worker_nudge_due(plan, 0.0, 40, 3600)
    self.assertEqual([d["kind"] for d in due], ["final_stretch"])

  def test_late_checks_are_skipped_on_short_budgets(self) -> None:
    # B=80 s, floor 30 s -> allocation 50 s. At 45% (elapsed 22.5 s) there are
    # 27.5 s of work left, so the checkpoint nudge is usable.
    plan = serve.worker_nudge_plan(80, 30)
    elapsed = 0.45 * 50
    due = serve.worker_nudge_due(plan, elapsed, 0, 80 - elapsed)
    self.assertEqual([d["kind"] for d in due], ["checkpoint"])
    selected = serve.select_worker_nudge(due)
    self.assertEqual(selected["chosen"]["kind"], "checkpoint")
    self.assertEqual(selected["skipped"], [])
    # At 65% (elapsed 32.5 s) only 17.5 s remain before the wrap floor, below
    # NUDGE_MIN_LEAD_SEC (20 s): the nudge is dropped. The 45% checkpoint
    # fired earlier in this scenario.
    plan["fired"][0] = True
    elapsed = 0.65 * 50
    due = serve.worker_nudge_due(plan, elapsed, 0, 80 - elapsed)
    self.assertEqual([d["kind"] for d in due], ["final_stretch"])
    self.assertLess(due[0]["work_left"], serve.NUDGE_MIN_LEAD_SEC)
    selected = serve.select_worker_nudge(due)
    self.assertIsNone(selected["chosen"])
    self.assertEqual([d["kind"] for d in selected["skipped"]],
                     ["final_stretch"])
    # B=60 s: allocation 30 s; 45% leaves 16.5 s and 65% leaves 10.5 s, both
    # below the 20 s lead -> no nudge is appended.
    tiny = serve.worker_nudge_plan(60, 30)
    due = serve.worker_nudge_due(tiny, 0.65 * 30, 0, 60 - 0.65 * 30)
    self.assertEqual([d["kind"] for d in due], ["checkpoint", "final_stretch"])
    selected = serve.select_worker_nudge(due)
    self.assertIsNone(selected["chosen"])
    self.assertEqual(len(selected["skipped"]), 2)
    # A jump past both thresholds with too little lead time appends nothing.
    plan2 = serve.worker_nudge_plan(80, 30)
    due = serve.worker_nudge_due(plan2, 40.0, 0, 40.0)
    self.assertEqual(
        [d["kind"] for d in due], ["checkpoint", "final_stretch"]
    )
    selected = serve.select_worker_nudge(due)
    self.assertIsNone(selected["chosen"])
    self.assertEqual(len(selected["skipped"]), 2)
    # If both are due with enough lead time, only the later one is appended.
    plan3 = serve.worker_nudge_plan(3600, 1440)
    due = serve.worker_nudge_due(plan3, 2000.0, 0, 1600.0)
    self.assertEqual(
        [d["kind"] for d in due], ["checkpoint", "final_stretch"]
    )
    selected = serve.select_worker_nudge(due)
    self.assertEqual(selected["chosen"]["kind"], "final_stretch")
    self.assertEqual([d["kind"] for d in selected["skipped"]],
                     ["checkpoint"])

  def test_agent_appends_nudges_once_and_logs(self) -> None:
    agent = serve.Agent(FakeSession(4000), role="worker")
    self.assertTrue(agent.nudge_enabled)
    self.assertIsNone(agent.nudge_plan)
    # Scheduling/logging only: checkpoint preflight has its own test class.
    agent.checkpoint_preflight = False
    agent.nudge_plan = serve.worker_nudge_plan(3600, 1440)
    agent.nudge_active = True
    # 45% elapsed: budget remaining = 3600 - 972.
    agent.budget = FixedBudget(3600, 3600 - 0.45 * 2160)
    self.assertTrue(asyncio.run(agent.check_worker_nudges(0)))
    self.assertEqual(agent.messages[-1]["role"], "user")
    self.assertIn(
        "Checkpoint: about 20 minutes", agent.messages[-1]["content"]
    )
    logs = [l for l in agent.session.logs if l.startswith("worker: nudge ")]
    self.assertEqual(len(logs), 1)
    self.assertIn("checkpoint appended", logs[0])
    self.assertIn("tool_rounds=0", logs[0])
    self.assertIn("work_left=1188s", logs[0])
    # One-time: the same checkpoint does not fire again.
    self.assertFalse(asyncio.run(agent.check_worker_nudges(0)))
    self.assertEqual(
        len([l for l in agent.session.logs if l.startswith("worker: nudge ")]),
        1,
    )
    # 65% elapsed appends the final-stretch nudge.
    agent.budget = FixedBudget(3600, 3600 - 0.65 * 2160)
    self.assertTrue(asyncio.run(agent.check_worker_nudges(0)))
    self.assertIn(
        "Final stretch: about 13 minutes remain for your work.",
        agent.messages[-1]["content"],
    )
    logs = [l for l in agent.session.logs if l.startswith("worker: nudge ")]
    self.assertEqual(len(logs), 2)
    self.assertIn("final_stretch appended", logs[1])
    self.assertEqual(agent.nudge_plan["fired"], [True, True])

  def test_agent_tool_round_trigger_and_verifier_exclusion(self) -> None:
    agent = serve.Agent(FakeSession(4000), role="worker")
    agent.checkpoint_preflight = False
    agent.nudge_plan = serve.worker_nudge_plan(3600, 1440)
    agent.nudge_active = True
    # No elapsed time: round 19 does nothing, round 20 fires the 45% nudge.
    self.assertFalse(asyncio.run(agent.check_worker_nudges(19)))
    self.assertTrue(asyncio.run(agent.check_worker_nudges(20)))
    self.assertIn("Checkpoint: about 36 minutes", agent.messages[-1]["content"])
    # Round 40 fires the final-stretch nudge (45% already fired).
    self.assertTrue(asyncio.run(agent.check_worker_nudges(40)))
    self.assertIn("Final stretch: about 36 minutes", agent.messages[-1]["content"])
    self.assertEqual(agent.nudge_plan["fired"], [True, True])
    # Verifier agents never schedule or append nudges.
    verifier = serve.Agent(FakeSession(4000), role="verifier")
    self.assertFalse(verifier.nudge_enabled)
    self.assertFalse(verifier.checkpoint_preflight)
    verifier.nudge_plan = serve.worker_nudge_plan(3600, 1440)
    verifier.nudge_active = True
    self.assertFalse(asyncio.run(verifier.check_worker_nudges(20)))
    self.assertFalse(
        any("nudge" in log for log in verifier.session.logs)
    )

  def test_agent_run_schedules_once_for_initial_worker_run_only(self) -> None:
    async def fake_complete(**kwargs):
      reply = serve.Reply()
      reply.text = "done"
      reply.finish = "stop"
      return reply

    worker = serve.Agent(FakeSession(4000), role="worker", until=1440)
    worker.complete = fake_complete
    self.assertEqual(asyncio.run(worker.run()), "done")
    self.assertIsNotNone(worker.nudge_plan)
    self.assertAlmostEqual(worker.nudge_plan["allocation"], 2160, delta=3)
    self.assertFalse(worker.nudge_active)
    plan = worker.nudge_plan
    # A repair continuation (prompt not None) does not reschedule or re-arm.
    self.assertEqual(asyncio.run(worker.run(prompt="fix gaps")), "done")
    self.assertIs(worker.nudge_plan, plan)
    self.assertFalse(worker.nudge_active)
    # WORKER_NUDGE=0: the worker still runs, but never schedules nudges.
    os.environ["WORKER_NUDGE"] = "0"
    disabled = serve.Agent(FakeSession(4000), role="worker")
    self.assertFalse(disabled.nudge_enabled)
    self.assertFalse(disabled.checkpoint_preflight)
    disabled.complete = fake_complete
    self.assertEqual(asyncio.run(disabled.run()), "done")
    self.assertIsNone(disabled.nudge_plan)
    os.environ.pop("WORKER_NUDGE", None)

  def test_prompt_early_write_language(self) -> None:
    prompt = serve.Agent(FakeSession(4000), role="worker").system_prompt("")
    self.assertIn(
        "Write a first COMPLETE, valid-format version of EVERY deliverable at"
        " its exact path early",
        prompt,
    )
    self.assertIn("within your first ~20-30 tool calls", prompt)
    self.assertIn("a missing deliverable scores 0 while an imperfect complete"
                  " submission earns partial credit", prompt)
    self.assertIn("Then improve it in place.", prompt)
    self.assertIn(
        "Never claim a file was written unless you created it at the exact"
        " path; verify with ls/read before finishing.",
        prompt,
    )
    # The early-write language is independent of the plan switch.
    serve.ABLATION = serve.parse_ablation({"DISABLE_PLAN": "1"})
    no_plan = serve.Agent(FakeSession(4000), role="worker").system_prompt("")
    self.assertNotIn("record_plan", no_plan)
    self.assertIn("partial credit", no_plan)
    self.assertIn("Never claim a file was written", no_plan)
    verifier_prompt = serve.Agent(
        FakeSession(4000), role="verifier"
    ).system_prompt("")
    self.assertNotIn("COMPLETE, valid-format", verifier_prompt)
    self.assertNotIn("Never claim a file", verifier_prompt)


class CheckpointPreflightTests(unittest.TestCase):
  """CHECKPOINT_PREFLIGHT: preflight evidence folded into worker nudges."""

  def setUp(self) -> None:
    self._saved_env = {
        name: os.environ.get(name)
        for name in ("WORKER_NUDGE", "CHECKPOINT_PREFLIGHT")
    }
    self._saved_ablation = dict(serve.ABLATION)
    self._saved_run_preflight = serve.run_preflight
    os.environ.pop("WORKER_NUDGE", None)
    os.environ.pop("CHECKPOINT_PREFLIGHT", None)
    serve.ABLATION = serve.parse_ablation({})

  def tearDown(self) -> None:
    serve.ABLATION = self._saved_ablation
    serve.run_preflight = self._saved_run_preflight
    for name, value in self._saved_env.items():
      if value is None:
        os.environ.pop(name, None)
      else:
        os.environ[name] = value

  def _worker_agent(self, task, instruction, *, plan=None, remaining=None,
                    until=1440):
    session = CheckpointSession(task, instruction=instruction)
    self.addCleanup(session.cleanup)
    budget = FixedBudget(3600, 3600 if remaining is None else remaining)
    agent = serve.Agent(
        session,
        role="worker",
        budget=budget,
        until=until,
        task_started=time.time() - 5.0,
    )
    agent.nudge_plan = serve.worker_nudge_plan(3600, until)
    agent.nudge_active = True
    if plan is not None:
      agent.plan = plan
    return agent, session

  def test_compose_nudge_message_plain_and_evidence(self) -> None:
    # Plain messages (no preflight / unavailable) keep the original wording.
    plain45 = serve.compose_nudge_message("checkpoint", 1188.0)
    self.assertEqual(
        plain45,
        "Checkpoint: about 20 minutes of your work phase remain. If you have"
        " not yet written a complete valid-format version of every required"
        " deliverable at its exact path, do that now, then improve it. Do not"
        " wait until the end.",
    )
    plain65 = serve.compose_nudge_message("final_stretch", 756.0)
    self.assertEqual(
        plain65,
        "Final stretch: about 13 minutes remain for your work. Make sure every"
        " required deliverable exists, opens, and is non-empty; fix the most"
        " important gaps first.",
    )
    self.assertEqual(
        serve.compose_nudge_message("checkpoint", 1188.0, None), plain45
    )
    self.assertEqual(
        serve.compose_nudge_message(
            "checkpoint", 1188.0, {"available": False, "detail": "x"}
        ),
        plain45,
    )
    # 45% checkpoint with a hard failure: counts, detail, path and NOW/action.
    fail45 = {
        "available": True, "pass": 0, "fail": 1, "warn": 0,
        "failures": ["exists at /filesystem/task/output/submission.zip:"
                     " file does not exist"],
    }
    msg45 = serve.compose_nudge_message("checkpoint", 1188.0, fail45)
    self.assertIn(
        "Checkpoint: about 20 minutes of your work phase remain."
        " Deterministic preflight at this checkpoint: 0 pass, 1 fail, 0 warn"
        " — exists at /filesystem/task/output/submission.zip:"
        " file does not exist.",
        msg45,
    )
    self.assertIn("stop expanding analysis: write a complete valid-format"
                  " version of every required deliverable at its exact path"
                  " NOW (copy paths from the task statement)", msg45)
    self.assertIn("Do not wait until the end.", msg45)
    # Final-stretch with failures: STOP wording and both failure details.
    fail65 = {
        "available": True, "pass": 2, "fail": 2, "warn": 3,
        "failures": [
            "exists at /a/out/submission.zip: file does not exist",
            "zip_members at /a/out/submission.zip: missing expected member(s):"
            " deck_design.xlsx",
        ],
    }
    msg65 = serve.compose_nudge_message("final_stretch", 756.0, fail65)
    self.assertIn(
        "Final stretch: about 13 minutes remain for your work."
        " Deterministic preflight at this checkpoint: 2 pass, 2 fail, 3 warn"
        " — exists at /a/out/submission.zip: file does not exist;"
        " zip_members at /a/out/submission.zip: missing expected member(s):"
        " deck_design.xlsx.",
        msg65,
    )
    self.assertIn(
        "STOP analysis now and, in your next tool call(s), create or repair"
        " every missing deliverable at its exact path (copy the paths from"
        " the task statement) using the calculations you already have;"
        " verify the files exist and open, then improve if time remains.",
        msg65,
    )
    # All-pass: counts + "deliverables exist", no action demand.
    all_pass = {"available": True, "pass": 4, "fail": 0, "warn": 0,
                "failures": []}
    msg_pass = serve.compose_nudge_message("checkpoint", 1188.0, all_pass)
    self.assertIn(
        "Deterministic preflight at this checkpoint: 4 pass, 0 fail —"
        " deliverables exist; keep improving content.",
        msg_pass,
    )
    self.assertNotIn("NOW", msg_pass)
    self.assertNotIn("STOP", msg_pass)
    # Warnings without failures still count as all-pass for the message.
    warned = {"available": True, "pass": 3, "fail": 0, "warn": 1,
              "failures": []}
    self.assertIn(
        "Deterministic preflight at this checkpoint: 3 pass, 0 fail —"
        " deliverables exist; keep improving content.",
        serve.compose_nudge_message("final_stretch", 756.0, warned),
    )
    # Nothing checked yet (plan-less task before any file exists): do not
    # claim deliverables exist.
    empty = {"available": True, "pass": 0, "fail": 0, "warn": 0,
             "failures": []}
    msg_empty = serve.compose_nudge_message("checkpoint", 1188.0, empty)
    self.assertIn(
        "Deterministic preflight at this checkpoint: 0 pass, 0 fail — no"
        " deliverables checked yet; write every required deliverable at its"
        " exact path if it is missing.",
        msg_empty,
    )
    # Warning-only summary (0 pass, 0 fail, W warn): e.g. only missing
    # reference/out-of-workdir instruction paths warned and no deliverable
    # check ran. It must NOT claim deliverables exist.
    warn_only = {"available": True, "pass": 0, "fail": 0, "warn": 2,
                 "failures": []}
    msg_warn = serve.compose_nudge_message("final_stretch", 756.0, warn_only)
    self.assertIn(
        "Final stretch: about 13 minutes remain for your work."
        " Deterministic preflight at this checkpoint: 0 pass, 0 fail, 2 warn"
        " — no deliverables verified yet; write every required deliverable at"
        " its exact path if it is missing. Do not wait until the end.",
        msg_warn,
    )
    self.assertNotIn("deliverables exist", msg_warn)
    self.assertNotIn("keep improving content", msg_warn)
    one_warn = {"available": True, "pass": 0, "fail": 0, "warn": 1,
                "failures": []}
    self.assertIn(
        "0 pass, 0 fail, 1 warn — no deliverables verified yet",
        serve.compose_nudge_message("checkpoint", 1188.0, one_warn),
    )

  def test_checkpoint_preflight_summary(self) -> None:
    result = {
        "ok": False,
        "checks": [
            {"path": "/a", "check": "exists", "status": "pass"},
            {"path": "/a", "check": "size", "status": "pass"},
            {"path": "/a", "check": "format", "status": "warn"},
            {"path": "/a/out/submission.zip", "check": "exists",
             "status": "fail", "detail": "file does not exist"},
            {"path": "/a/out/plan.dxf", "check": "exists", "status": "fail",
             "detail": "file does not exist"},
            {"path": "/a/out/b.xlsx", "check": "format", "status": "fail",
             "detail": "x" * 400},
        ],
        "deliverables": [],
    }
    summary = serve.checkpoint_preflight_summary(result)
    self.assertTrue(summary["available"])
    self.assertEqual(summary["pass"], 2)
    self.assertEqual(summary["fail"], 3)
    self.assertEqual(summary["warn"], 1)
    self.assertEqual(len(summary["failures"]), 2)
    self.assertEqual(
        summary["failures"][0],
        "exists at /a/out/submission.zip: file does not exist",
    )
    self.assertEqual(
        summary["failures"][1],
        "exists at /a/out/plan.dxf: file does not exist",
    )
    # Warning-only result (e.g. only missing reference-like instruction
    # paths): available with 0 pass / 0 fail / W warn, no failures.
    warn_result = {
        "ok": True,
        "checks": [{
            "path": "/a/data/input.csv", "check": "instruction_path",
            "status": "warn", "detail": "looks like an input path",
        }],
        "deliverables": [],
    }
    warn_summary = serve.checkpoint_preflight_summary(warn_result)
    self.assertTrue(warn_summary["available"])
    self.assertEqual(
        (warn_summary["pass"], warn_summary["fail"], warn_summary["warn"]),
        (0, 0, 1),
    )
    self.assertEqual(warn_summary["failures"], [])
    # preflight_warn() (checker crashed/timed out) -> unavailable, not counts.
    unavailable = serve.checkpoint_preflight_summary(
        serve.preflight_warn("preflight script produced no JSON (timed out)")
    )
    self.assertFalse(unavailable["available"])
    self.assertIn("no JSON", unavailable["detail"])
    self.assertIsNone(serve.checkpoint_preflight_summary(None))
    self.assertIsNone(serve.checkpoint_preflight_summary("nope"))
    self.assertIsNone(serve.checkpoint_preflight_summary({}))

  def test_checkpoint_preflight_gating(self) -> None:
    self.assertTrue(serve.checkpoint_preflight_enabled("worker", {}))
    for on in ("auto", "1", "true", "yes", "on"):
      self.assertTrue(
          serve.checkpoint_preflight_enabled(
              "worker", {"CHECKPOINT_PREFLIGHT": on}
          ),
          on,
      )
    for off in ("0", "false", "no", "off", "disabled"):
      self.assertFalse(
          serve.checkpoint_preflight_enabled(
              "worker", {"CHECKPOINT_PREFLIGHT": off}
          ),
          off,
      )
    # WORKER_NUDGE=0 turns checkpoint preflight off too.
    self.assertFalse(
        serve.checkpoint_preflight_enabled(
            "worker", {"WORKER_NUDGE": "0", "CHECKPOINT_PREFLIGHT": "1"}
        )
    )
    # Never for the verifier, even if both vars are forced on.
    self.assertFalse(
        serve.checkpoint_preflight_enabled(
            "verifier", {"WORKER_NUDGE": "1", "CHECKPOINT_PREFLIGHT": "1"}
        )
    )
    os.environ["CHECKPOINT_PREFLIGHT"] = "0"
    self.assertFalse(
        serve.Agent(FakeSession(4000), role="worker").checkpoint_preflight
    )
    os.environ["CHECKPOINT_PREFLIGHT"] = "1"
    self.assertTrue(
        serve.Agent(FakeSession(4000), role="worker").checkpoint_preflight
    )
    os.environ.pop("CHECKPOINT_PREFLIGHT", None)

  def test_missing_deliverable_nudge_has_preflight_evidence(self) -> None:
    task = tempfile.mkdtemp(prefix="ple-ckpt-task-")
    self.addCleanup(shutil.rmtree, task, True)
    deliverable = os.path.join(task, "out", "submission.zip")
    wrong = os.path.join(task, "output", "submission.zip")
    instruction = f"Create the submission archive at `{deliverable}`."
    plan = {"deliverables": [{"path": wrong, "format": "zip"}]}
    agent, session = self._worker_agent(
        task, instruction, plan=plan, remaining=3600 - 0.45 * 2160
    )
    self.assertTrue(agent.checkpoint_preflight)
    self.assertTrue(asyncio.run(agent.check_worker_nudges(0)))
    message = agent.messages[-1]["content"]
    self.assertEqual(agent.messages[-1]["role"], "user")
    self.assertIn("Checkpoint: about 20 minutes of your work phase remain.",
                  message)
    self.assertIn(
        "Deterministic preflight at this checkpoint: 0 pass, 1 fail, 0 warn"
        f" — exists at {deliverable}: file does not exist.",
        message,
    )
    self.assertIn("NOW", message)
    self.assertIn("Do not wait until the end.", message)
    self.assertIn("copy paths from the task statement", message)
    # The reconciled plan path (not the bogus plan path) is the failure.
    self.assertNotIn(wrong, message)
    self.assertFalse(os.path.exists(deliverable))
    # Logs: nudge preflight counts + appended nudge, and no re-logged plan:
    # notes from the checkpoint manifest build.
    self.assertIn(
        "worker: nudge preflight: 0 pass, 1 fail, 0 warn", session.logs
    )
    self.assertTrue(
        any("nudge checkpoint appended" in log for log in session.logs),
        session.logs,
    )
    self.assertFalse(
        any(log.startswith("plan:") for log in session.logs), session.logs
    )
    self.assertEqual(session.exec_calls, 1)
    # The checkpoint already fired: no second nudge and no second preflight.
    self.assertFalse(asyncio.run(agent.check_worker_nudges(0)))
    self.assertEqual(session.exec_calls, 1)
    self.assertEqual(
        len([l for l in session.logs if l.startswith("worker: nudge preflight:")]),
        1,
    )

  def test_all_pass_nudge_has_counts(self) -> None:
    task = tempfile.mkdtemp(prefix="ple-ckpt-task-")
    self.addCleanup(shutil.rmtree, task, True)
    deliverable = os.path.join(task, "hello.txt")
    with open(deliverable, "w", encoding="utf-8") as handle:
      handle.write("HELLO\n")
    instruction = f"Write the note to `{deliverable}`."
    agent, session = self._worker_agent(
        task, instruction, remaining=3600 - 0.65 * 2160
    )
    self.assertTrue(asyncio.run(agent.check_worker_nudges(0)))
    message = agent.messages[-1]["content"]
    self.assertIn(
        "Final stretch: about 13 minutes remain for your work."
        " Deterministic preflight at this checkpoint: 3 pass, 0 fail —"
        " deliverables exist; keep improving content.",
        message,
    )
    self.assertNotIn("STOP", message)
    self.assertNotIn("NOW", message)
    self.assertIn(
        "worker: nudge preflight: 3 pass, 0 fail, 0 warn", session.logs
    )
    self.assertTrue(
        any("nudge final_stretch appended" in log for log in session.logs),
        session.logs,
    )
    self.assertEqual(session.exec_calls, 1)

  def test_warn_only_nudge_does_not_claim_deliverables_exist(self) -> None:
    task = tempfile.mkdtemp(prefix="ple-ckpt-task-")
    self.addCleanup(shutil.rmtree, task, True)
    # Only a missing reference-like input path is named; no deliverable path
    # resolves and no plan is recorded, so preflight emits one instruction_path
    # warning with 0 pass and 0 fail.
    instruction = (
        f"Read `{os.path.join(task, 'data', 'input.csv')}` and write the report."
    )
    agent, session = self._worker_agent(
        task, instruction, remaining=3600 - 0.45 * 2160
    )
    self.assertTrue(asyncio.run(agent.check_worker_nudges(0)))
    message = agent.messages[-1]["content"]
    self.assertIn("Checkpoint: about 20 minutes of your work phase remain.",
                  message)
    self.assertIn(
        "Deterministic preflight at this checkpoint: 0 pass, 0 fail, 1 warn"
        " — no deliverables verified yet; write every required deliverable at"
        " its exact path if it is missing. Do not wait until the end.",
        message,
    )
    self.assertNotIn("deliverables exist", message)
    self.assertNotIn("keep improving content", message)
    self.assertIn(
        "worker: nudge preflight: 0 pass, 0 fail, 1 warn", session.logs
    )
    self.assertEqual(session.exec_calls, 1)

  def test_preflight_warn_keeps_plain_nudge(self) -> None:
    task = tempfile.mkdtemp(prefix="ple-ckpt-task-")
    self.addCleanup(shutil.rmtree, task, True)
    instruction = f"Write the note to `{os.path.join(task, 'hello.txt')}`."

    async def fake_preflight(session, manifest, budget):
      return serve.preflight_warn("simulated checker failure")

    serve.run_preflight = fake_preflight
    agent, session = self._worker_agent(
        task, instruction, remaining=3600 - 0.65 * 2160
    )
    self.assertTrue(asyncio.run(agent.check_worker_nudges(0)))
    message = agent.messages[-1]["content"]
    self.assertEqual(
        message,
        serve.NUDGE_FINAL_STRETCH_TEMPLATE.format(minutes=13),
    )
    self.assertNotIn("Deterministic preflight", message)
    self.assertIn(
        "worker: nudge preflight unavailable: simulated checker failure",
        session.logs,
    )
    self.assertFalse(
        any(log.startswith("worker: nudge preflight:") for log in session.logs),
        session.logs,
    )
    self.assertEqual(session.exec_calls, 0)

  def test_checkpoint_preflight_off_by_env_and_worker_nudge(self) -> None:
    task = tempfile.mkdtemp(prefix="ple-ckpt-task-")
    self.addCleanup(shutil.rmtree, task, True)
    instruction = f"Write the note to `{os.path.join(task, 'hello.txt')}`."
    calls = []

    async def fake_preflight(session, manifest, budget):
      calls.append(manifest)
      return {"ok": True, "checks": [], "deliverables": []}

    serve.run_preflight = fake_preflight
    # CHECKPOINT_PREFLIGHT=0: nudge is plain and no preflight runs.
    os.environ["CHECKPOINT_PREFLIGHT"] = "0"
    agent, session = self._worker_agent(
        task, instruction, remaining=3600 - 0.45 * 2160
    )
    self.assertFalse(agent.checkpoint_preflight)
    self.assertTrue(asyncio.run(agent.check_worker_nudges(0)))
    self.assertEqual(
        agent.messages[-1]["content"],
        serve.NUDGE_CHECKPOINT_TEMPLATE.format(minutes=20),
    )
    self.assertEqual(calls, [])
    self.assertFalse(
        any("nudge preflight" in log for log in session.logs), session.logs
    )
    # WORKER_NUDGE=0: no nudge, no preflight, even with CHECKPOINT_PREFLIGHT=1.
    os.environ["WORKER_NUDGE"] = "0"
    os.environ["CHECKPOINT_PREFLIGHT"] = "1"
    agent2, session2 = self._worker_agent(
        task, instruction, remaining=3600 - 0.45 * 2160
    )
    self.assertFalse(agent2.nudge_enabled)
    self.assertFalse(agent2.checkpoint_preflight)
    agent2.nudge_plan = serve.worker_nudge_plan(3600, 1440)
    agent2.nudge_active = True
    self.assertFalse(asyncio.run(agent2.check_worker_nudges(20)))
    self.assertEqual(agent2.messages, [])
    self.assertEqual(calls, [])
    self.assertFalse(any("nudge" in log for log in session2.logs),
                     session2.logs)
    # The verifier never nudges and never runs checkpoint preflight.
    os.environ.pop("WORKER_NUDGE", None)
    os.environ["CHECKPOINT_PREFLIGHT"] = "1"
    vsession = CheckpointSession(task, instruction=instruction)
    self.addCleanup(vsession.cleanup)
    verifier = serve.Agent(
        vsession, role="verifier", until=1440, task_started=time.time() - 5.0
    )
    self.assertFalse(verifier.nudge_enabled)
    self.assertFalse(verifier.checkpoint_preflight)
    verifier.nudge_plan = serve.worker_nudge_plan(3600, 1440)
    verifier.nudge_active = True
    self.assertFalse(asyncio.run(verifier.check_worker_nudges(20)))
    self.assertEqual(calls, [])
    self.assertFalse(any("nudge" in log for log in vsession.logs))

  def test_preflight_min_remaining_gate_and_disable_preflight(self) -> None:
    task = tempfile.mkdtemp(prefix="ple-ckpt-task-")
    self.addCleanup(shutil.rmtree, task, True)
    instruction = f"Write the note to `{os.path.join(task, 'hello.txt')}`."
    calls = []

    async def fake_preflight(session, manifest, budget):
      calls.append(manifest)
      return {"ok": True, "checks": [], "deliverables": []}

    serve.run_preflight = fake_preflight
    # remaining 44 s < 45 s: nudge fires (round trigger) but preflight does not.
    agent, session = self._worker_agent(
        task, instruction, remaining=44.0, until=10.0
    )
    self.assertTrue(asyncio.run(agent.check_worker_nudges(0)))
    message = agent.messages[-1]["content"]
    self.assertNotIn("Deterministic preflight", message)
    self.assertIn("Final stretch: about 1 minutes", message)
    self.assertEqual(calls, [])
    self.assertFalse(
        any("nudge preflight" in log for log in session.logs), session.logs
    )
    # DISABLE_PREFLIGHT=1 (ablation): plain nudge + unavailable log.
    serve.ABLATION = serve.parse_ablation({"DISABLE_PREFLIGHT": "1"})
    agent2, session2 = self._worker_agent(
        task, instruction, remaining=3600 - 0.45 * 2160
    )
    self.assertTrue(asyncio.run(agent2.check_worker_nudges(0)))
    message2 = agent2.messages[-1]["content"]
    self.assertEqual(
        message2, serve.NUDGE_CHECKPOINT_TEMPLATE.format(minutes=20)
    )
    self.assertEqual(calls, [])
    self.assertIn(
        "worker: nudge preflight unavailable: preflight disabled"
        " (DISABLE_PREFLIGHT=1)",
        session2.logs,
    )


class ManifestTests(unittest.TestCase):
  """Plan normalization and the instruction-path fallback."""

  def test_plan_deliverables_normalized(self) -> None:
    plan = {
        "deliverables": [
            {"path": "files/model.ifc", "format": "IFC",
             "required_terms": ["IFCWALL"], "required_content": ["a wall"]},
            {"path": "/app/files/", "format": "directory"},
            {"path": "/filesystem/out/output/submission.zip", "format": "zip",
             "zip_members": ["solution.py"]},
            {"path": "out", "format": "folder"},
            {"path": "/app/files/memo.docx", "format": "docx"},
        ],
        "approach": "compute then write",
    }
    entries = serve.plan_deliverables(plan, "/app")
    by_path = {entry["path"]: entry for entry in entries}
    self.assertEqual(by_path["/app/files/model.ifc"]["kind"], "file")
    self.assertEqual(by_path["/app/files/model.ifc"]["required_terms"],
                     ["IFCWALL"])
    self.assertEqual(by_path["/app/files"]["kind"], "dir")
    self.assertEqual(
        by_path["/filesystem/out/output/submission.zip"]["kind"], "file"
    )
    self.assertEqual(
        by_path["/filesystem/out/output/submission.zip"]["zip_members"],
        ["solution.py"],
    )
    self.assertEqual(by_path["/app/out"]["kind"], "dir")
    self.assertEqual(by_path["/app/files/memo.docx"]["kind"], "file")

  def test_instruction_fallback_paths(self) -> None:
    instruction = (
        "Write the memo to `/app/files/memo.md` and `/filesystem/foo/output/"
        "submission.zip`. Use `/app/data/loads.csv` as input and `/app/files/"
        "` as the deliverable directory; also leave `/app/output/` and "
        "`/app/tools/.apps_data/` populated. Ignore `/usr/bin/python3` and "
        "`/app/notes/scratch.txt` in this sentence."
    )
    instruction_paths, deliverables = serve.instruction_manifest_paths(
        instruction, "/app"
    )
    paths = [entry["path"] for entry in deliverables]
    kinds = {entry["path"]: entry["kind"] for entry in deliverables}
    self.assertIn("/app/files/memo.md", paths)
    self.assertIn("/filesystem/foo/output/submission.zip", paths)
    self.assertIn("/app/files", paths)
    self.assertIn("/app/output", paths)
    self.assertIn("/app/tools/.apps_data", paths)
    self.assertNotIn("/app/data/loads.csv", paths)
    self.assertNotIn("/usr/bin/python3", paths)
    self.assertEqual(kinds["/app/files"], "dir")
    self.assertEqual(kinds["/filesystem/foo/output/submission.zip"], "file")
    self.assertIn("/app/data/loads.csv", instruction_paths)
    self.assertIn("/app/notes/scratch.txt", instruction_paths)
    self.assertNotIn("/usr/bin/python3", instruction_paths)

  def test_build_manifest_prefers_plan_over_fallback(self) -> None:
    session = FakeSession(
        workdir="/app",
        instruction="Write `/app/files/memo.md` and `/app/data/input.csv`.",
    )
    plan = {"deliverables": [{"path": "/app/other/report.pdf",
                              "format": "pdf"}]}
    manifest = serve.build_manifest(session, plan, 123.0)
    self.assertEqual(manifest["workdir"], "/app")
    self.assertEqual(manifest["task_started"], 123.0)
    self.assertEqual(
        [entry["path"] for entry in manifest["deliverables"]],
        ["/app/other/report.pdf"],
    )
    self.assertIn("/app/files/memo.md", manifest["instruction_paths"])
    self.assertIn("/app/data/input.csv", manifest["instruction_paths"])
    self.assertEqual(
        set(manifest), {"workdir", "task_started", "deliverables",
                        "instruction_paths"}
    )

  def test_build_manifest_falls_back_without_plan(self) -> None:
    session = FakeSession(
        workdir="/app",
        instruction="Save `/app/files/memo.md`, then zip into "
        "`/filesystem/foo/output/submission.zip`.",
    )
    manifest = serve.build_manifest(session, None, 42.0)
    paths = [entry["path"] for entry in manifest["deliverables"]]
    self.assertEqual(
        paths, ["/app/files/memo.md",
                "/filesystem/foo/output/submission.zip"]
    )

  def test_flatten_nested_archive_members_onto_archive(self) -> None:
    task_path = "/filesystem/batch__example_task/output/submission.zip"
    wrong = "/filesystem/output/submission.zip"
    plan = {
        "deliverables": [
            {"path": wrong, "format": "zip",
             "required_content": ["lateral_schedule.xlsx"],
             "verification": "unzip -l"},
            {"path": wrong + "/lateral_schedule.xlsx", "format": "xlsx"},
            {"path": wrong + "/diaphragm_plan.dxf", "format": "dxf"},
        ],
        "approach": "zip the outputs",
    }
    instruction = f"Put the archive at `{task_path}`."
    session = FakeSession(workdir="/app", instruction=instruction)
    notes: list[dict] = []
    manifest = serve.build_manifest(session, plan, 7.0, notes=notes)
    deliverables = manifest["deliverables"]
    self.assertEqual(len(deliverables), 1)
    archive = deliverables[0]
    self.assertEqual(archive["path"], task_path)
    self.assertEqual(archive["kind"], "file")
    self.assertEqual(archive["format"], "zip")
    self.assertEqual(
        archive["zip_members"], ["lateral_schedule.xlsx", "diaphragm_plan.dxf"]
    )
    # Plan provenance fields survive reconciliation + flattening.
    self.assertEqual(archive["required_content"], ["lateral_schedule.xlsx"])
    self.assertEqual(archive["verification"], "unzip -l")
    # No nested member is emitted as a standalone deliverable.
    self.assertNotIn(wrong, [entry["path"] for entry in deliverables])
    # Notes: reconciled first, then the two flattened members.
    self.assertEqual([note["kind"] for note in notes],
                     ["reconciled", "flattened", "flattened"])
    self.assertEqual(notes[0]["old"], wrong)
    self.assertEqual(notes[0]["new"], task_path)
    self.assertEqual(
        serve.format_plan_note(notes[0]),
        f"reconciled {wrong} -> {task_path} (instruction path)",
    )
    self.assertTrue(notes[1]["attached"])
    self.assertEqual(
        serve.format_plan_note(notes[1]),
        f"flattened nested path {wrong}/lateral_schedule.xlsx -> member of"
        f" {task_path}",
    )
    self.assertEqual(notes[2]["path"], wrong + "/diaphragm_plan.dxf")

  def test_flatten_without_archive_deliverable(self) -> None:
    plan = {"deliverables": [
        {"path": "/filesystem/output/submission.zip/member.xlsx"},
    ]}
    # No instruction paths: the nested entry has no archive deliverable and is
    # skipped with a log-ready note.
    entries, notes = serve.normalize_plan_deliverables(plan, "/app", [])
    self.assertEqual(entries, [])
    self.assertEqual(len(notes), 1)
    self.assertFalse(notes[0]["attached"])
    self.assertEqual(
        notes[0]["archive"], "/filesystem/output/submission.zip"
    )
    self.assertIn(
        "flattened nested path /filesystem/output/submission.zip/member.xlsx"
        " -> member of /filesystem/output/submission.zip",
        serve.format_plan_note(notes[0]),
    )
    self.assertIn("archive is not a deliverable", serve.format_plan_note(notes[0]))
    self.assertIn(
        "archive is not in the plan",
        serve.format_record_plan_note(notes[0]),
    )
    # When the instruction names the archive path, the archive is added from
    # the task statement and the member is attached to it.
    task_path = "/filesystem/batch__example_task/output/submission.zip"
    session = FakeSession(
        workdir="/app", instruction=f"Write `{task_path}`."
    )
    got: list[dict] = []
    manifest = serve.build_manifest(session, plan, 7.0, notes=got)
    self.assertEqual([e["path"] for e in manifest["deliverables"]],
                     [task_path])
    self.assertEqual(manifest["deliverables"][0]["zip_members"],
                     ["member.xlsx"])
    self.assertEqual([n["kind"] for n in got],
                     ["flattened", "added_instruction_path"])
    self.assertTrue(got[0]["attached"])
    self.assertEqual(got[0]["archive"], task_path)
    self.assertEqual(got[1]["path"], task_path)
    self.assertIn(
        f"added instruction path {task_path}",
        serve.format_plan_note(got[1]),
    )

  def test_reconcile_wrong_dir_matching_basename(self) -> None:
    task_path = "/filesystem/batch__example_task/output/submission.zip"
    wrong = "/filesystem/output/submission.zip"
    plan = {"deliverables": [{
        "path": wrong, "format": "zip",
        "required_content": ["member.xlsx"],
        "verification": "python3 -c ...",
        "zip_members": ["member.xlsx"],
    }]}
    session = FakeSession(
        workdir="/app", instruction=f"Deliver the zip to `{task_path}`."
    )
    notes: list[dict] = []
    manifest = serve.build_manifest(session, plan, 7.0, notes=notes)
    entry = manifest["deliverables"][0]
    self.assertEqual(manifest["deliverables"][0]["path"], task_path)
    self.assertEqual(entry["format"], "zip")
    self.assertEqual(entry["required_content"], ["member.xlsx"])
    self.assertEqual(entry["verification"], "python3 -c ...")
    self.assertEqual(entry["zip_members"], ["member.xlsx"])
    self.assertEqual(len(notes), 1)
    self.assertEqual(notes[0],
                     {"kind": "reconciled", "old": wrong, "new": task_path})
    self.assertIn(task_path, manifest["instruction_paths"])
    # The task-statement path is checked as a deliverable, not only as an
    # instruction path.
    self.assertEqual([e["path"] for e in manifest["deliverables"]],
                     [task_path])

  def test_reconcile_prefers_existing_parent_then_deepest(self) -> None:
    tmp = tempfile.mkdtemp(prefix="ple-manifest-")
    try:
      work = os.path.join(tmp, "app")
      os.makedirs(work)
      shallow = os.path.join(work, "out", "submission.zip")
      deep = os.path.join(work, "deep", "task", "output", "submission.zip")
      wrong = os.path.join(work, "wrong", "submission.zip")
      instruction = f"Write `{shallow}` or `{deep}`."
      plan = {"deliverables": [{"path": wrong, "format": "zip"}]}
      session = FakeSession(workdir=work, instruction=instruction)
      # Only the shallow candidate's parent exists -> it wins.
      os.makedirs(os.path.dirname(shallow))
      manifest = serve.build_manifest(session, plan, 1.0)
      self.assertEqual([e["path"] for e in manifest["deliverables"]],
                       [shallow])
      # Both parents exist -> the deeper task folder wins.
      os.makedirs(os.path.dirname(deep))
      manifest = serve.build_manifest(session, plan, 1.0)
      self.assertEqual([e["path"] for e in manifest["deliverables"]],
                       [deep])
      # Neither parent exists -> the deeper task folder still wins.
      shutil.rmtree(os.path.dirname(shallow))
      shutil.rmtree(os.path.join(work, "deep"))
      manifest = serve.build_manifest(session, plan, 1.0)
      self.assertEqual([e["path"] for e in manifest["deliverables"]],
                       [deep])
    finally:
      shutil.rmtree(tmp, ignore_errors=True)

  def test_reconcile_no_match_or_already_correct(self) -> None:
    session = FakeSession(
        workdir="/app",
        instruction="Write `/app/files/memo.md` and `/app/data/loads.csv`.",
    )
    # Basename does not match any instruction path -> unchanged, no notes.
    plan = {"deliverables": [{"path": "/app/other/report.pdf",
                              "format": "pdf"}]}
    notes: list[dict] = []
    manifest = serve.build_manifest(session, plan, 1.0, notes=notes)
    self.assertEqual([e["path"] for e in manifest["deliverables"]],
                     ["/app/other/report.pdf"])
    self.assertEqual(notes, [])
    # Basename matches only a reference-like instruction path -> unchanged.
    plan = {"deliverables": [{"path": "/app/other/loads.csv",
                              "format": "csv"}]}
    notes = []
    manifest = serve.build_manifest(session, plan, 1.0, notes=notes)
    self.assertEqual([e["path"] for e in manifest["deliverables"]],
                     ["/app/other/loads.csv"])
    self.assertEqual(notes, [])
    # Already at the instruction path -> unchanged, no note.
    plan = {"deliverables": [{"path": "/app/files/memo.md",
                              "format": "md"}]}
    notes = []
    manifest = serve.build_manifest(session, plan, 1.0, notes=notes)
    self.assertEqual([e["path"] for e in manifest["deliverables"]],
                     ["/app/files/memo.md"])
    self.assertEqual(notes, [])
    self.assertIsNone(serve.choose_instruction_path("/app/x", []))

  def test_instruction_fallback_folds_archive_members(self) -> None:
    archive = "/filesystem/batch__example_task/output/submission.zip"
    instruction = (
        f"Put the archive at `{archive}`; it must contain"
        f" `{archive}/lateral_schedule.xlsx` and"
        f" `{archive}/diaphragm_plan.dxf`."
    )
    paths, deliverables = serve.instruction_manifest_paths(
        instruction, "/app"
    )
    self.assertEqual(paths, [archive])
    self.assertEqual(deliverables, [{
        "path": archive,
        "kind": "file",
        "zip_members": ["lateral_schedule.xlsx", "diaphragm_plan.dxf"],
    }])
    # Archive named only through a nested member path: the archive path is
    # still what must exist, with the remainder as a member expectation.
    paths, deliverables = serve.instruction_manifest_paths(
        "Write `/filesystem/task/output/submission.zip/solution.py`.",
        "/app",
    )
    self.assertEqual(paths, ["/filesystem/task/output/submission.zip"])
    self.assertEqual(deliverables, [{
        "path": "/filesystem/task/output/submission.zip",
        "kind": "file",
        "zip_members": ["solution.py"],
    }])

  def test_record_plan_feedback_reconciles_and_flattens(self) -> None:
    task_path = "/filesystem/batch__example_task/output/submission.zip"
    wrong = "/filesystem/output/submission.zip"
    agent = serve.Agent(
        FakeSession(
            workdir="/app",
            instruction=f"Deliver the archive to `{task_path}`.",
        ),
        role="worker",
    )
    result = asyncio.run(agent.run_tool("record_plan", {
        "deliverables": [
            {"path": wrong, "format": "zip"},
            {"path": wrong + "/lateral_schedule.xlsx", "format": "xlsx"},
        ],
    }))
    self.assertTrue(result.startswith(
        f"plan recorded; note: reconciled deliverable {wrong} to {task_path}"
    ), result)
    self.assertIn(
        f"; note: flattened nested path {wrong}/lateral_schedule.xlsx ->"
        f" member of {task_path}",
        result,
    )
    # The worker's recorded plan is kept raw; normalization runs on manifest
    # build (and on the tool feedback above).
    self.assertEqual(agent.plan["deliverables"][0]["path"], wrong)
    # Existing behavior with no matching instruction path: plain answer.
    plain = serve.Agent(
        FakeSession(
            workdir="/app",
            instruction="Write `/app/files/memo.md`.",
        ),
        role="worker",
    )
    self.assertEqual(
        asyncio.run(plain.run_tool("record_plan", {
            "deliverables": [{"path": "/app/other/report.pdf"}],
        })),
        "plan recorded",
    )
    # Already correct path: no note.
    correct = serve.Agent(
        FakeSession(
            workdir="/app",
            instruction=f"Deliver `{task_path}`.",
        ),
        role="worker",
    )
    self.assertEqual(
        asyncio.run(correct.run_tool("record_plan", {
            "deliverables": [{"path": task_path, "format": "zip"}],
        })),
        "plan recorded",
    )

  def test_plan_and_verifier_prompts_exact_paths(self) -> None:
    worker_prompt = serve.Agent(
        FakeSession(4000), role="worker"
    ).system_prompt("")
    self.assertIn(
        "Copy deliverable paths EXACTLY from the task statement (including the"
        " task folder)",
        worker_prompt,
    )
    self.assertIn(
        "a zip's members are not separate deliverable paths — record the"
        " archive path and list members under zip_members.",
        worker_prompt,
    )
    verifier_prompt = serve.Agent(
        FakeSession(4000), role="verifier"
    ).system_prompt("")
    self.assertIn(
        "If a plan path and the task statement disagree, treat the task"
        " statement's path as authoritative.",
        verifier_prompt,
    )


class VerifierParsingTests(unittest.TestCase):
  """parse_verifier_reply / merge_gaps behavior."""

  def test_pass_forms(self) -> None:
    for reply in (
        "PASS",
        "PASS\n\nAll requirements were verified with bash.",
        "**PASS**",
        "pass.",
        "Verdict: PASS",
    ):
      self.assertEqual(serve.parse_verifier_reply(reply), [], reply)

  def test_empty_reply_is_no_gaps(self) -> None:
    self.assertEqual(serve.parse_verifier_reply(""), [])
    self.assertEqual(serve.parse_verifier_reply("   \n "), [])

  def test_numbered_gap_list(self) -> None:
    reply = (
        "1. requirement: memo must cite the 2024 code edition\n"
        "   evidence: /app/files/memo.md:12 cites 2021\n"
        "   fix: update the citation to 2024\n"
        "2. requirement: workbook must include a totals row\n"
        "   evidence: bash `python3 -c ...` shows 3 rows and no total\n"
        "   fix: add a Total row and verify the sum"
    )
    gaps = serve.parse_verifier_reply(reply)
    self.assertEqual(len(gaps), 2)
    self.assertIn("2024 code edition", gaps[0]["requirement"])
    self.assertIn("memo.md:12", gaps[0]["evidence"])
    self.assertIn("update the citation", gaps[0]["fix"])
    self.assertIn("totals row", gaps[1]["requirement"])
    self.assertIn("Total row", gaps[1]["fix"])
    self.assertTrue(all(gap["source"] == "verifier" for gap in gaps))

  def test_pass_with_gap_list_is_gaps(self) -> None:
    gaps = serve.parse_verifier_reply(
        "PASS\n1. Missing the required appendix."
    )
    self.assertEqual(len(gaps), 1)
    self.assertIn("appendix", gaps[0]["requirement"])

  def test_negated_pass_is_a_gap(self) -> None:
    gaps = serve.parse_verifier_reply(
        "I cannot mark this PASS: the model file has no IFCWALL entity."
    )
    self.assertEqual(len(gaps), 1)
    self.assertIn("cannot mark this PASS", gaps[0]["requirement"])

  def test_fixed_gap_recap_with_pass_is_pass(self) -> None:
    # roof-deck-design host run (budget 1800): verifier round 2 listed the
    # fixed preflight gap as a numbered item and then said PASS. That recap
    # must not become an open gap (it previously triggered a repair round and
    # a final re-verify).
    reply = (
        "Gaps\n"
        "1. **[FIXED] G-01 / G-02 — deliverable exists at required path"
        " (preflight pass)**\n"
        "   - Requirement: `output/submission.zip` must exist as a regular"
        " file at the required path; zip must contain the 4 required root"
        " members.\n"
        "   - Evidence: `ls -la` shows `submission.zip` (25,938 bytes);"
        " `unzip -l` confirmed root members.\n"
        "   - Fix: none needed.\n"
        "\n"
        "No contradicting evidence observed in sampled checks.\n"
        "\n"
        "PASS"
    )
    self.assertEqual(serve.parse_verifier_reply(reply), [])
    # The recap item itself is dropped, not turned into an unstructured gap.
    self.assertIsNone(serve.gap_from_item(
        "**[FIXED] G-01 / G-02 — deliverable exists at required path"
        " (preflight pass)**\n- Requirement: x"
    ))

  def test_fixed_marker_variants_are_not_gaps(self) -> None:
    items = [
        "1. [FIXED] G-01 — deliverable exists\n   - Requirement: x",
        "1. **[RESOLVED] G-01 — deliverable exists**\n   - Requirement: x",
        "1. [RESOLVED] G-01 — deliverable exists\n   - Requirement: x",
        "1. FIXED: G-01 — deliverable exists\n   - Requirement: x",
        "1. (fixed) G-01 — deliverable exists\n   - Requirement: x",
        "1. **FIXED** G-01 — deliverable exists\n   - Requirement: x",
        "1. **G-01 / G-02 [FIXED] — deliverable exists**\n   - Requirement: x",
        "1. G-01 — deliverable exists\n   - Status: fixed\n   - Requirement: x",
        "1. G-01 [FIXED]: deliverable exists\n   - Requirement: x",
    ]
    for item in items:
      self.assertEqual(
          serve.parse_verifier_reply(item + "\n\nPASS"), [], item
      )
      self.assertTrue(
          serve.is_fixed_verifier_item(item.split(". ", 1)[1]), item
      )
    # An open item is not mistaken for a fixed one.
    self.assertFalse(serve.is_fixed_verifier_item(
        "G-01 — deliverable exists\n   - Requirement: x"
    ))
    self.assertFalse(serve.is_fixed_verifier_item(
        "Fixed supports are missing from the model"
    ))

  def test_fixed_all_items_without_clean_pass_is_not_silently_pass(self) -> None:
    # No PASS at all: the reply is not a clean pass, so it stays a gap for
    # the worker/verifier to resolve rather than being dropped.
    reply = "1. [FIXED] G-01 — deliverable exists\n   - Requirement: x"
    self.assertEqual(len(serve.parse_verifier_reply(reply)), 1)
    # Negated PASS with only fixed items remains a gap too.
    progress = "I cannot mark this PASS: 1. [FIXED] G-01 — waiting on report"
    self.assertEqual(len(serve.parse_verifier_reply(progress)), 1)

  def test_mixed_fixed_and_open_gaps_returns_only_open(self) -> None:
    reply = (
        "Gaps\n"
        "1. **[FIXED] G-01 / G-02 — deliverable exists (preflight pass)**\n"
        "   - Requirement: submission.zip exists\n"
        "   - Evidence: ls shows it\n"
        "   - Fix: none needed\n"
        "2. requirement: deck_design.xlsx is missing the Uplift row\n"
        "   evidence: openpyxl shows no Uplift row in the Zones sheet\n"
        "   fix: add the Uplift row and recompute\n"
        "\n"
        "PASS"
    )
    gaps = serve.parse_verifier_reply(reply)
    self.assertEqual(len(gaps), 1)
    self.assertIn("Uplift row", gaps[0]["requirement"])
    self.assertNotIn("submission.zip", gaps[0]["requirement"])
    # A fixed item after the open gap is dropped too.
    reply2 = (
        "1. requirement: roof_deck_plan.dxf lacks member labels\n"
        "   evidence: dxf text dump has no member ids\n"
        "   fix: add member labels\n"
        "2. **[FIXED] G-02 — zip members present**\n"
        "   - Requirement: four root members\n"
        "   - Evidence: unzip -l\n"
    )
    gaps2 = serve.parse_verifier_reply(reply2)
    self.assertEqual(len(gaps2), 1)
    self.assertIn("member labels", gaps2[0]["requirement"])

  def test_json_fixed_gaps_are_skipped(self) -> None:
    reply = json.dumps({
        "verdict": "GAPS",
        "gaps": [
            {"requirement": "G-01 deliverable exists", "status": "fixed",
             "evidence": "ls shows submission.zip"},
            {"requirement": "G-02 zip members", "state": "resolved",
             "evidence": "unzip -l shows 4 members"},
            {"requirement": "G-03 fixed flag", "fixed": True,
             "evidence": "checked"},
            {"requirement": "deck_design.xlsx missing Uplift row",
             "status": "open",
             "evidence": "openpyxl shows no Uplift row", "fix": "add it"},
        ],
    })
    gaps = serve.parse_verifier_reply(reply)
    self.assertEqual(len(gaps), 1)
    self.assertIn("Uplift row", gaps[0]["requirement"])
    # All gaps fixed -> no open gaps, even with a stale GAPS verdict.
    all_fixed = json.dumps({
        "verdict": "GAPS",
        "gaps": [
            {"requirement": "G-01", "status": "fixed"},
            {"requirement": "G-02", "state": "resolved"},
            {"requirement": "G-03", "status": "closed"},
            {"requirement": "G-04", "fixed": True},
        ],
    })
    self.assertEqual(serve.parse_verifier_reply(all_fixed), [])
    # All gaps fixed, but an unverified check still surfaces as an open gap.
    mixed_checks = json.dumps({
        "verdict": "GAPS",
        "gaps": [{"requirement": "G-01", "status": "fixed",
                  "evidence": "ls shows it"}],
        "checks": [
            {"requirement": "uplift load case", "status": "unverified",
             "evidence": "could not recompute"},
        ],
    })
    gaps = serve.parse_verifier_reply(mixed_checks)
    self.assertEqual(len(gaps), 1)
    self.assertIn("uplift load case", gaps[0]["requirement"])
    # Fixed entries are skipped by gap_from_json; open entries still parse.
    self.assertIsNone(serve.gap_from_json(
        {"requirement": "G-01", "status": "fixed"}
    ))
    self.assertIsNone(serve.gap_from_json(
        {"requirement": "G-01", "fixed": True}
    ))
    self.assertIsNotNone(serve.gap_from_json(
        {"requirement": "G-01", "status": "open", "fixed": False}
    ))
    # Existing JSON PASS behavior is unchanged.
    self.assertEqual(
        serve.parse_verifier_reply(
            '{"verdict": "PASS", "checks": [], "gaps": []}'
        ),
        [],
    )

  def test_verifier_prompt_says_only_unresolved_gaps(self) -> None:
    prompt = serve.Agent(FakeSession(4000), role="verifier").system_prompt("")
    self.assertIn(
        "List only unresolved gaps; never list fixed items as gaps — if"
        " everything holds, reply exactly PASS.",
        prompt,
    )
    session = FakeSession(workdir="/app", instruction="Write /app/files/m.md.")
    manifest = serve.build_manifest(session, None, 1.0)
    recheck = serve.build_verifier_prompt(
        session, None, "fixed it", None, manifest,
        previous_gaps=[{
            "id": "G-01", "source": "verifier", "severity": "hard",
            "requirement": "x", "evidence": "y", "fix": "z", "raw": "",
        }],
        final=True,
    )
    self.assertIn("never list fixed items as gaps", recheck)
    self.assertIn("do not list fixed items as gaps", recheck)

  def test_unstructured_gap(self) -> None:
    gaps = serve.parse_verifier_reply(
        "The numbers do not add up; the memo says 12 but the sheet says 13."
    )
    self.assertEqual(len(gaps), 1)
    self.assertIn("12 but the sheet says 13", gaps[0]["raw"])

  def test_json_pass(self) -> None:
    self.assertEqual(
        serve.parse_verifier_reply(
            '{"verdict": "PASS", "checks": [], "gaps": []}'
        ),
        [],
    )

  def test_json_gaps(self) -> None:
    reply = json.dumps({
        "verdict": "GAPS",
        "gaps": [{
            "requirement": "zip must contain solution.py",
            "evidence": "unzip -l: only README.md",
            "fix": "add solution.py at the archive root",
        }],
    })
    gaps = serve.parse_verifier_reply(reply)
    self.assertEqual(len(gaps), 1)
    self.assertEqual(gaps[0]["requirement"], "zip must contain solution.py")
    self.assertIn("unzip -l", gaps[0]["evidence"])
    self.assertIn("solution.py", gaps[0]["fix"])

  def test_json_unverified_checks_without_pass_verdict(self) -> None:
    reply = json.dumps({
        "verdict": "GAPS",
        "checks": [
            {"requirement": "units are kN", "status": "pass",
             "evidence": "memo line 3"},
            {"requirement": "load combination checked", "status": "unverified",
             "evidence": "could not reproduce"},
        ],
        "gaps": [],
    })
    gaps = serve.parse_verifier_reply(reply)
    self.assertEqual(len(gaps), 1)
    self.assertEqual(gaps[0]["requirement"], "load combination checked")
    self.assertIn("could not reproduce", gaps[0]["evidence"])

  def test_json_pass_with_unverified_checks_is_pass(self) -> None:
    reply = json.dumps({
        "verdict": "PASS",
        "checks": [{"requirement": "x", "status": "unverified",
                    "evidence": "y"}],
    })
    self.assertEqual(serve.parse_verifier_reply(reply), [])

  def test_merge_and_dedupe(self) -> None:
    preflight = [{
        "source": "preflight", "severity": "hard",
        "requirement": "preflight exists check at /app/model.ifc must pass",
        "evidence": "preflight exists at /app/model.ifc: file does not exist",
        "fix": "create it", "path": "/app/model.ifc", "raw": "",
    }]
    verifier = [
        {
            "source": "verifier", "severity": "hard",
            "requirement": "model.ifc is missing the project entity",
            "evidence": "bash: grep IFCPROJECT -> exit 1",
            "fix": "add IFCPROJECT", "path": "", "raw": "",
        },
        {
            "source": "verifier", "severity": "hard",
            "requirement": "model.ifc is missing the project entity",
            "evidence": "bash: grep IFCPROJECT -> exit 1",
            "fix": "add IFCPROJECT", "path": "", "raw": "",
        },
    ]
    merged = serve.merge_gaps(preflight, verifier)
    self.assertEqual(len(merged), 2)
    self.assertEqual([gap["id"] for gap in merged], ["G-01", "G-02"])
    self.assertEqual(merged[0]["source"], "preflight")
    self.assertEqual(merged[1]["source"], "verifier")

  def test_repair_prompt_contains_gap_fields_and_instruction(self) -> None:
    gaps = serve.merge_gaps([{
        "source": "preflight", "severity": "hard",
        "requirement": "preflight format check at /app/out.zip must pass",
        "evidence": "preflight format at /app/out.zip: not a valid zip",
        "fix": "rebuild the zip", "path": "/app/out.zip", "raw": "",
    }], [])
    prompt = serve.repair_prompt(gaps, 1)
    self.assertTrue(prompt.startswith(
        "First priority: make every missing deliverable exist at its exact"
        " path (use the state, scripts and calculations already in /tmp or"
        " elsewhere); do not redo analysis before the files exist.\n\n"
        "A reviewer checked your files and found these gaps"
    ), prompt[:300])
    self.assertLess(prompt.index("First priority"), prompt.index("[G-01]"))
    self.assertIn("A reviewer checked your files and found these gaps", prompt)
    self.assertIn("[G-01]", prompt)
    self.assertIn("evidence:", prompt)
    self.assertIn("fix:", prompt)
    self.assertIn("Fix every gap", prompt)
    self.assertIn("do not argue", prompt)
    self.assertIn("reply with your updated summary", prompt)

  def test_verifier_prompt_sections(self) -> None:
    session = FakeSession(
        workdir="/app",
        instruction="Write /app/files/memo.md explaining the result.",
    )
    manifest = serve.build_manifest(session, None, 1.0)
    preflight = {
        "ok": True,
        "checks": [{"path": "/app/files/memo.md", "check": "format",
                    "status": "pass", "detail": "md: non-empty"}],
        "deliverables": [{"path": "/app/files/memo.md", "size": 12,
                          "format": "md", "sha256": "abc123"}],
    }
    prompt = serve.build_verifier_prompt(
        session, None, "Wrote the memo.", preflight, manifest
    )
    for section in ("## Task", "## Plan", "## The engineer's summary",
                    "## Deterministic preflight report",
                    "## Deliverables to check"):
      self.assertIn(section, prompt)
    self.assertIn("none", prompt)
    self.assertIn("/app/files/memo.md", prompt)
    self.assertIn("Wrote the memo.", prompt)


class FinalMessageTests(unittest.TestCase):
  """Final-message composition and the verification note."""

  def _budget(self, elapsed: float = 100.0) -> FixedBudget:
    return FixedBudget(3600, 3600 - elapsed, elapsed=elapsed)

  def test_summary_plus_verification_note(self) -> None:
    rounds = [
        {"round": 1, "verifier": "gaps: 2", "repair": "done"},
        {"round": 2, "verifier": "PASS", "repair": None},
    ]
    note = serve.verification_note(
        {"ok": True, "checks": [
            {"path": "x", "check": "format", "status": "pass"},
            {"path": "y", "check": "format", "status": "warn"},
        ]},
        rounds,
        None,
        [],
        [],
        self._budget(),
    )
    self.assertIn("preflight: 1 pass, 0 fail, 1 warn", note)
    self.assertIn("round 1: verifier gaps: 2 -> repair done", note)
    self.assertIn("round 2: verifier PASS", note)
    self.assertIn("time 100/3600s", note)

  def test_unresolved_gaps_and_unverified_after_repair(self) -> None:
    merged = serve.merge_gaps([{
        "source": "preflight", "severity": "hard",
        "requirement": "preflight exists check at /app/x.md must pass",
        "evidence": "missing", "fix": "create it", "path": "/app/x.md",
        "raw": "",
    }], [])
    note = serve.verification_note(
        {"ok": False, "checks": [
            {"path": "/app/x.md", "check": "exists", "status": "fail"},
        ]},
        [{"round": 1, "verifier": "skipped (not enough time)",
          "repair": "skipped (not enough time)"}],
        None,
        merged,
        [],
        self._budget(),
    )
    self.assertIn("unresolved:", note)
    self.assertIn("G-01", note)
    self.assertIn("1 fail", note)
    note2 = serve.verification_note(
        {"ok": True, "checks": []},
        [{"round": 2, "verifier": "skipped (not enough time)",
          "repair": "done"}],
        None,
        [],
        merged,
        self._budget(),
    )
    self.assertIn("not re-verified after the final repair: 1 gap(s)", note2)

  def test_compose_final_appends_note_and_fits_limit(self) -> None:
    manifest = {"workdir": "/app", "task_started": 1.0,
                "deliverables": [], "instruction_paths": []}
    final = serve.compose_final(
        summary="Done: wrote the memo.",
        plan=None,
        manifest=manifest,
        preflight={"ok": True, "checks": [], "deliverables": []},
        rounds=[{"round": 1, "verifier": "PASS", "repair": None}],
        final_verify=None,
        unresolved=[],
        unverified_gaps=[],
        budget=self._budget(),
    )
    self.assertTrue(final.startswith("Done: wrote the memo."))
    self.assertIn("[verification]", final)

  def test_compose_final_empty_summary_falls_back_to_plan_and_deliverables(self) -> None:
    manifest = {
        "workdir": "/app", "task_started": 1.0,
        "deliverables": [{"path": "/app/files/memo.md", "kind": "file"}],
        "instruction_paths": [],
    }
    preflight = {
        "ok": True,
        "checks": [],
        "deliverables": [{"path": "/app/files/memo.md", "size": 42,
                          "format": "md", "sha256": "x"}],
    }
    final = serve.compose_final(
        summary="",
        plan={"approach": "Computed loads and wrote the memo."},
        manifest=manifest,
        preflight=preflight,
        rounds=[],
        final_verify=None,
        unresolved=[],
        unverified_gaps=[],
        budget=self._budget(),
    )
    self.assertIn("Computed loads and wrote the memo.", final)
    self.assertIn("/app/files/memo.md", final)
    self.assertIn("[verification]", final)

  def test_compose_final_never_exceeds_one_mib(self) -> None:
    manifest = {"workdir": "/app", "task_started": 1.0,
                "deliverables": [], "instruction_paths": []}
    huge = "x" * (serve.MAX_FINAL_CHARS + 5000)
    final = serve.compose_final(
        summary=huge,
        plan=None,
        manifest=manifest,
        preflight={"ok": True, "checks": [], "deliverables": []},
        rounds=[],
        final_verify=None,
        unresolved=[],
        unverified_gaps=[],
        budget=self._budget(),
    )
    self.assertLessEqual(len(final), serve.MAX_FINAL_CHARS)
    self.assertNotIn("[verification]", final)


if __name__ == "__main__":
  unittest.main(verbosity=2)
