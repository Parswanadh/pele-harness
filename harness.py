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

"""Public orchestration module for the PELE plan-work-verify harness.

Stage 1 of the competition expects a `harness.py` at the repository root next
to `serve.py`. In this entry the orchestration and the protocol entry point are
kept together in `serve.py` (the command named by `submission.yaml`'s `serve:`
is `serve.py`, and `taskbridge.run(solve)` there is the entry). This module
re-exports the harness's public surface so that `harness.py` exists as the
documented orchestration module and can also be run directly:

    import harness
    harness.solve          # the async entry passed to taskbridge.run(...)

    python harness.py      # equivalent to python serve.py (needs $PORT etc.)

What lives where:

* `serve.py` (implementation, the `serve:` target)
  - `solve(session)` / `run_task(session, task_started)`: plan -> execute ->
    preflight -> verify -> repair -> re-verify -> final message
  - `Agent`: worker/verifier conversation loop, streaming, retries, compaction,
    MCP discovery and role filtering; per-role `model`/`effort`
  - `Budget` and the phase thresholds; `role_model`
  - preflight bridge, gap merging/parsing, verifier prompt and final message
* `preflight.py`: standalone, stdlib-only checker copied into the task
  container as `/tmp/ple_preflight.py` and run as a subprocess.
* `taskbridge.py`: the serve protocol (copied verbatim from the samples).

See README.md for the design, environment variables, and local vs final config.
"""

from __future__ import annotations

import taskbridge

# Re-exported public surface (imported from serve.py in the same directory).
from serve import (  # noqa: F401  pylint: disable=unused-import
    ABLATION,
    Agent,
    Budget,
    ablation_summary,
    build_manifest,
    compose_final,
    merge_gaps,
    parse_ablation,
    parse_verifier_reply,
    preflight_gaps,
    role_model,
    run_preflight,
    run_task,
    solve,
)

__all__ = [
    "ABLATION",
    "Agent",
    "Budget",
    "ablation_summary",
    "build_manifest",
    "compose_final",
    "merge_gaps",
    "parse_ablation",
    "parse_verifier_reply",
    "preflight_gaps",
    "role_model",
    "run_preflight",
    "run_task",
    "solve",
]


if __name__ == "__main__":
  taskbridge.run(solve)
