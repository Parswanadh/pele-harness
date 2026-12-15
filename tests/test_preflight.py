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

"""Tests for preflight.py (stdlib only).

Run from the harness directory:

    python3 tests/test_preflight.py

Every fixture is created in a temporary directory; the tests run the real
script via a subprocess, exactly as the harness runs it in the task container
(`python3 /tmp/ple_preflight.py /tmp/ple_manifest.json`).  Corrupt inputs must
FAIL: each bad-format fixture asserts a `fail` check and `ok is False`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "preflight.py")
PYTHON = sys.executable

MI = 1024 * 1024


def write(path: str, data: str | bytes) -> str:
  """Writes a fixture file, creating parent directories."""
  os.makedirs(os.path.dirname(path), exist_ok=True)
  mode = "wb" if isinstance(data, bytes) else "w"
  with open(path, mode) as handle:
    handle.write(data)
  return path


def make_zip(path: str, members: dict[str, str | bytes]) -> str:
  """Writes a zip archive with the given members."""
  os.makedirs(os.path.dirname(path), exist_ok=True)
  with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
    for name, content in members.items():
      archive.writestr(name, content)
  return path


def docx(path: str, body_text: str = "Hello requirement world") -> str:
  """Writes a minimal valid .docx."""
  return make_zip(path, {
      "[Content_Types].xml": "<Types/>",
      "word/document.xml": (
          "<w:document><w:body><w:p><w:r><w:t>"
          + body_text
          + "</w:t></w:r></w:p></w:body></w:document>"
      ),
  })


def xlsx(path: str, text: str = "Widget 42") -> str:
  """Writes a minimal valid .xlsx."""
  return make_zip(path, {
      "[Content_Types].xml": "<Types/>",
      "xl/workbook.xml": "<workbook><sheets><sheet name=\"S1\"/></sheets></workbook>",
      "xl/sharedStrings.xml": (
          "<sst><si><t>" + text + "</t></si></sst>"
      ),
      "xl/worksheets/sheet1.xml": (
          "<worksheet><sheetData><row><c><v>1</v></c></row></sheetData>"
          "</worksheet>"
      ),
  })


def pptx(path: str, text: str = "Slide title") -> str:
  """Writes a minimal valid .pptx."""
  return make_zip(path, {
      "[Content_Types].xml": "<Types/>",
      "ppt/presentation.xml": "<presentation/>",
      "ppt/slides/slide1.xml": (
          "<p:sld><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>"
          + text
          + "</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
      ),
  })


def pdf(path: str, header: bytes = b"%PDF-1.4", eof: bytes = b"\n%%EOF\n") -> str:
  """Writes a minimal PDF-like fixture."""
  return write(path, header + b"\n1 0 obj\n<< /Type /Catalog >>\nendobj\n" + eof)


def ifc(path: str, header: bool = True, end: bool = True,
        project: bool = True, extra: str = "") -> str:
  """Writes a minimal IFC fixture."""
  lines = []
  if header:
    lines.append("ISO-10303-21;")
  lines.append("HEADER; FILE_DESCRIPTION((''),'2;1'); ENDSEC;")
  lines.append("DATA;")
  if project:
    lines.append("#1=IFCPROJECT('0001',$,'Test',$,$,$,$,$,$);")
  if extra:
    lines.append(extra)
  lines.append("ENDSEC;")
  if end:
    lines.append("END-ISO-10303-21;")
  return write(path, "\n".join(lines) + "\n")


class PreflightTestCase(unittest.TestCase):
  """Base class: one temporary workdir and manifest per test."""

  def setUp(self) -> None:
    self.tmp = tempfile.mkdtemp(prefix="ple-preflight-")
    self.work = os.path.join(self.tmp, "app")
    os.makedirs(self.work)
    self.manifest_path = os.path.join(self.tmp, "manifest.json")
    self.started = time.time() - 5
    self.counter = 0

  def tearDown(self) -> None:
    shutil.rmtree(self.tmp, ignore_errors=True)

  # -- helpers ---------------------------------------------------------

  def p(self, *parts: str) -> str:
    """Returns a path under the temporary workdir (creating parents)."""
    path = os.path.join(self.work, *parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path

  def run_preflight(
      self,
      deliverables: list[dict],
      instruction_paths: list[str] | None = None,
      *,
      task_started: float | None = None,
      raw: str | None = None,
      manifest_path: str | None = None,
  ):
    """Runs preflight.py and returns (returncode, parsed_json, proc)."""
    path = manifest_path or self.manifest_path
    if raw is not None:
      write(path, raw)
    else:
      manifest = {
          "workdir": self.work,
          "task_started": self.started if task_started is None else task_started,
          "deliverables": deliverables,
          "instruction_paths": list(instruction_paths or []),
      }
      write(path, json.dumps(manifest))
    proc = subprocess.run(
        [PYTHON, SCRIPT, path], capture_output=True, text=True, timeout=180
    )
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    payload = json.loads(lines[-1]) if lines else None
    return proc.returncode, payload, proc

  def status(self, payload: dict, path: str, check: str) -> str:
    """Returns the status of the (path, check) row, failing if absent."""
    rows = [
        row for row in payload["checks"]
        if row["path"] == path and row["check"] == check
    ]
    self.assertTrue(rows, f"no {check!r} check for {path!r}: {payload['checks']}")
    return rows[0]["status"]

  def deliverable_status(self, payload: dict, path: str, check: str) -> str:
    """Same as status() but for a deliverable path under workdir."""
    return self.status(payload, os.path.normpath(path), check)

  def checks(self, payload: dict, path: str) -> dict[str, str]:
    """Returns {check: status} for one path."""
    return {
        row["check"]: row["status"] for row in payload["checks"]
        if row["path"] == os.path.normpath(path)
    }

  def ok(self, payload: dict) -> bool:
    """Asserts the payload has a bool `ok` and returns it."""
    self.assertIsInstance(payload, dict)
    self.assertIn("ok", payload)
    self.assertIn("checks", payload)
    self.assertIn("deliverables", payload)
    return payload["ok"]


class ZipTests(PreflightTestCase):
  """Zip deliverable validation."""

  def test_valid_zip_passes(self) -> None:
    path = make_zip(self.p("out.zip"), {"a.txt": "hello", "dir/b.txt": "x"})
    code, result, _ = self.run_preflight(
        [{"path": path, "kind": "file", "format": "zip"}]
    )
    self.assertEqual(code, 0)
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")
    entry = result["deliverables"][0]
    self.assertEqual(entry["format"], "zip")
    self.assertGreater(entry["size"], 0)
    self.assertEqual(len(entry["sha256"]), 64)

  def test_corrupt_zip_garbage_fails(self) -> None:
    path = write(self.p("out.zip"), b"this is definitely not a zip archive")
    code, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertEqual(code, 0)
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_truncated_zip_fails(self) -> None:
    good = make_zip(self.p("good.zip"), {"a.txt": "hello" * 100})
    with open(good, "rb") as handle:
      data = handle.read()
    path = write(self.p("out.zip"), data[:-12])
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_zip_absolute_member_fails(self) -> None:
    path = make_zip(self.p("out.zip"), {"/etc/passwd": "x", "a.txt": "y"})
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_zip_parent_traversal_member_fails(self) -> None:
    path = make_zip(self.p("out.zip"), {"../evil.txt": "x", "a.txt": "y"})
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_zip_case_collision_fails(self) -> None:
    path = make_zip(self.p("out.zip"), {"A.txt": "one", "a.txt": "two"})
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_empty_zip_fails(self) -> None:
    path = self.p("out.zip")
    with zipfile.ZipFile(path, "w"):
      pass
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_zip_expected_members(self) -> None:
    path = make_zip(self.p("out.zip"), {"out/solution.py": "print(1)\n"})
    _, good, _ = self.run_preflight([{
        "path": path, "kind": "file", "format": "zip",
        "zip_members": ["solution.py"],
    }])
    self.assertTrue(self.ok(good))
    self.assertEqual(self.deliverable_status(good, path, "zip_members"), "pass")
    _, bad, _ = self.run_preflight([{
        "path": path, "kind": "file", "format": "zip",
        "zip_members": ["solution.py", "missing.txt"],
    }])
    self.assertFalse(self.ok(bad))
    self.assertEqual(self.deliverable_status(bad, path, "zip_members"), "fail")

  def test_zip_required_terms_warns_not_fails(self) -> None:
    path = make_zip(self.p("out.zip"), {"a.txt": "hello"})
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "format": "zip",
        "required_terms": ["anything"],
    }])
    self.assertTrue(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, path, "required_terms"), "warn"
    )

  def test_zip_extension_wins_over_declared_format(self) -> None:
    path = write(self.p("out.zip"), b"not a zip")
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "format": "pdf",
    }])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")


class ArchiveMemberTests(PreflightTestCase):
  """Nested archive-member paths are folded into their archive, never checked
  as standalone files (including unflattened manifests)."""

  def test_nested_plan_member_folded_into_parent_zip(self) -> None:
    archive = make_zip(self.p("out", "submission.zip"), {
        "lateral_schedule.xlsx": b"xlsx",
        "diaphragm_plan.dxf": b"dxf",
    })
    member = archive + "/lateral_schedule.xlsx"
    code, result, _ = self.run_preflight([
        {"path": archive, "kind": "file", "format": "zip"},
        {"path": member, "kind": "file"},
        {"path": archive + "/diaphragm_plan.dxf", "kind": "file"},
    ])
    self.assertEqual(code, 0)
    self.assertTrue(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, archive, "zip_members"), "pass"
    )
    # Never a standalone file check for a nested member path.
    self.assertEqual(self.checks(result, member), {})
    self.assertEqual(
        [row for row in result["checks"] if row["path"] == member], []
    )
    self.assertFalse(any(row["status"] == "fail" for row in result["checks"]))
    self.assertEqual(len(result["deliverables"]), 1)

  def test_nested_plan_member_missing_fails_on_parent_zip(self) -> None:
    archive = make_zip(self.p("out", "submission.zip"), {"a.txt": "x"})
    missing = archive + "/missing.xlsx"
    code, result, _ = self.run_preflight([
        {"path": archive, "kind": "file", "format": "zip"},
        {"path": missing, "kind": "file"},
    ])
    self.assertEqual(code, 0)
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, archive, "zip_members"), "fail"
    )
    self.assertEqual(self.checks(result, missing), {})
    fails = [row for row in result["checks"] if row["status"] == "fail"]
    self.assertTrue(fails)
    self.assertTrue(
        all(row["path"] == archive for row in fails),
        [row["path"] for row in fails],
    )

  def test_nested_plan_member_without_archive_is_warn_only(self) -> None:
    archive = make_zip(self.p("out", "submission.zip"), {"a.txt": "x"})
    member = archive + "/a.txt"
    # Archive not in the manifest: nested path is skipped with a warn, not
    # failed as a standalone file. task_started=0 avoids the workdir scan.
    code, result, _ = self.run_preflight(
        [{"path": member, "kind": "file"}], task_started=0.0
    )
    self.assertEqual(code, 0)
    self.assertTrue(self.ok(result))
    self.assertEqual(
        self.checks(result, member).get("nested_archive_path"), "warn"
    )
    self.assertNotIn("exists", self.checks(result, member))
    self.assertFalse(any(row["status"] == "fail" for row in result["checks"]))
    # Same when neither the nested path nor the archive exists.
    gone = archive + "/gone.xlsx"
    code, result, _ = self.run_preflight(
        [{"path": gone, "kind": "file"}], task_started=0.0
    )
    self.assertEqual(code, 0)
    self.assertTrue(self.ok(result))
    self.assertNotIn("exists", self.checks(result, gone))

  def test_nested_instruction_path_checks_parent_member(self) -> None:
    archive = make_zip(self.p("out", "submission.zip"), {"solution.py": "x"})
    member = archive + "/solution.py"
    # Archive is a deliverable; the nested instruction path becomes a member
    # expectation on it (no instruction_path row for the member path).
    code, result, _ = self.run_preflight(
        [{"path": archive, "kind": "file", "format": "zip"}],
        instruction_paths=[member],
    )
    self.assertEqual(code, 0)
    self.assertTrue(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, archive, "zip_members"), "pass"
    )
    self.assertNotIn(member, [row["path"] for row in result["checks"]])
    # Missing member: parent zip fails zip_members; no instruction_path
    # failure on the nested path.
    code, result, _ = self.run_preflight(
        [{"path": archive, "kind": "file", "format": "zip"}],
        instruction_paths=[archive + "/missing.py"],
    )
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, archive, "zip_members"), "fail"
    )
    self.assertNotIn(
        archive + "/missing.py", [row["path"] for row in result["checks"]]
    )
    self.assertFalse(
        any(row["check"] == "instruction_path" for row in result["checks"])
    )

  def test_nested_instruction_path_without_archive_deliverable(self) -> None:
    archive = make_zip(self.p("out", "submission.zip"), {"a.txt": "x"})
    # Archive exists but is not a deliverable: the instruction archive path
    # exists -> no failure, and no standalone check on the nested member path.
    code, result, _ = self.run_preflight(
        [], instruction_paths=[archive + "/a.txt"]
    )
    self.assertEqual(code, 0)
    self.assertTrue(self.ok(result))
    self.assertNotIn(
        archive + "/a.txt", [row["path"] for row in result["checks"]]
    )
    # Archive missing: the archive path is reported as a missing
    # deliverable-like instruction path, not the nested member path.
    missing = os.path.join(self.work, "out", "absent.zip")
    code, result, _ = self.run_preflight(
        [], instruction_paths=[missing + "/a.txt"]
    )
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.checks(result, missing).get("instruction_path"), "fail"
    )
    self.assertNotIn(
        missing + "/a.txt", [row["path"] for row in result["checks"]]
    )

  def test_office_zip_members_checked(self) -> None:
    doc = docx(self.p("out", "report.docx"), "Hello requirement world")
    code, result, _ = self.run_preflight([{
        "path": doc, "kind": "file", "format": "docx",
        "zip_members": ["word/document.xml"],
    }])
    self.assertEqual(code, 0)
    self.assertTrue(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, doc, "zip_members"), "pass"
    )
    code, result, _ = self.run_preflight([{
        "path": doc, "kind": "file", "format": "docx",
        "zip_members": ["word/missing.xml"],
    }])
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, doc, "zip_members"), "fail"
    )
    # A nested path under a docx folds into a member expectation too.
    member = doc + "/word/document.xml"
    code, result, _ = self.run_preflight([
        {"path": doc, "kind": "file", "format": "docx"},
        {"path": member, "kind": "file"},
    ])
    self.assertTrue(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, doc, "zip_members"), "pass"
    )
    self.assertEqual(self.checks(result, member), {})


class OfficeTests(PreflightTestCase):
  """docx / xlsx / pptx validation."""

  def test_valid_docx_passes(self) -> None:
    path = docx(self.p("memo.docx"), "Hello requirement world")
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "format": "docx",
        "required_terms": ["Hello", "WORLD"],
    }])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")
    self.assertEqual(
        self.deliverable_status(result, path, "required_terms"), "pass"
    )

  def test_docx_missing_required_term_fails(self) -> None:
    path = docx(self.p("memo.docx"), "Nothing relevant here")
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "format": "docx",
        "required_terms": ["deadline"],
    }])
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, path, "required_terms"), "fail"
    )

  def test_docx_missing_document_part_fails(self) -> None:
    path = make_zip(self.p("bad.docx"), {"[Content_Types].xml": "<Types/>"})
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_docx_garbage_fails(self) -> None:
    path = write(self.p("bad.docx"), b"not a zip at all")
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_valid_xlsx_passes(self) -> None:
    path = xlsx(self.p("book.xlsx"), "Widget 42")
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "format": "xlsx",
        "required_terms": ["Widget"],
    }])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")
    self.assertEqual(
        self.deliverable_status(result, path, "required_terms"), "pass"
    )

  def test_xlsx_without_sheet_fails(self) -> None:
    path = make_zip(self.p("book.xlsx"), {
        "[Content_Types].xml": "<Types/>",
        "xl/workbook.xml": "<workbook/>",
    })
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_valid_pptx_passes(self) -> None:
    path = pptx(self.p("deck.pptx"), "Slide title")
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "format": "pptx",
        "required_terms": ["Slide title"],
    }])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")

  def test_pptx_missing_presentation_part_fails(self) -> None:
    path = make_zip(self.p("deck.pptx"), {"[Content_Types].xml": "<Types/>"})
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_office_required_terms_on_corrupt_file_warn(self) -> None:
    path = write(self.p("bad.docx"), b"garbage")
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "required_terms": ["x"],
    }])
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, path, "required_terms"), "warn"
    )


class PdfIfcTests(PreflightTestCase):
  """PDF and IFC validation."""

  def test_valid_pdf_passes(self) -> None:
    path = pdf(self.p("report.pdf"))
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")

  def test_pdf_missing_eof_fails(self) -> None:
    path = pdf(self.p("report.pdf"), eof=b"\nno end marker here\n")
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_pdf_missing_header_fails(self) -> None:
    path = write(self.p("report.pdf"), b"just text\n%%EOF\n")
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_valid_ifc_passes(self) -> None:
    path = ifc(self.p("model.ifc"), extra="#2=IFCWALL('w',$,$,$,$,$,$,$);")
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "format": "ifc",
        "required_terms": ["IFCWALL"],
    }])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")
    self.assertEqual(
        self.deliverable_status(result, path, "required_terms"), "pass"
    )

  def test_ifc_missing_end_fails(self) -> None:
    path = ifc(self.p("model.ifc"), end=False)
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_ifc_missing_header_fails(self) -> None:
    path = ifc(self.p("model.ifc"), header=False)
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_ifc_missing_project_is_warn(self) -> None:
    path = ifc(self.p("model.ifc"), project=False)
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")
    self.assertEqual(self.deliverable_status(result, path, "content"), "warn")

  def test_ifc_missing_required_term_fails(self) -> None:
    path = ifc(self.p("model.ifc"))
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "required_terms": ["IFCSLAB"],
    }])
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, path, "required_terms"), "fail"
    )

  def test_pdf_required_terms_warn(self) -> None:
    path = pdf(self.p("report.pdf"))
    _, result, _ = self.run_preflight([{
        "path": path, "kind": "file", "required_terms": ["x"],
    }])
    self.assertTrue(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, path, "required_terms"), "warn"
    )


class TextFormatTests(PreflightTestCase):
  """py / json / csv / md / txt / xml / yaml / unknown formats."""

  def test_python_valid(self) -> None:
    path = write(self.p("solution.py"), "def solve(x):\n    return x + 1\n")
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")

  def test_python_syntax_error_fails(self) -> None:
    path = write(self.p("solution.py"), "def solve(x:\n    return x\n")
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_python_is_not_executed(self) -> None:
    marker = self.p("should_not_exist.txt")
    path = write(
        self.p("solution.py"),
        f"open({marker!r}, 'w').write('ran')\n",
    )
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertFalse(os.path.exists(marker))

  def test_json_valid_and_invalid(self) -> None:
    good = write(self.p("data.json"), '{"answer": 42}\n')
    _, result, _ = self.run_preflight([{"path": good, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, good, "format"), "pass")
    bad = write(self.p("bad.json"), '{"answer": 42,,,}\n')
    _, result, _ = self.run_preflight([{"path": bad, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, bad, "format"), "fail")

  def test_csv_valid_and_blank(self) -> None:
    good = write(self.p("table.csv"), "name,value\na,1\nb,2\n")
    _, result, _ = self.run_preflight([{"path": good, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, good, "format"), "pass")
    blank = write(self.p("blank.csv"), "\n\n")
    _, result, _ = self.run_preflight([{"path": blank, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, blank, "format"), "fail")

  def test_markdown_placeholder_warns(self) -> None:
    path = write(self.p("memo.md"), "# Memo\n\nTODO: fill in the analysis.\n")
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")
    self.assertEqual(
        self.deliverable_status(result, path, "placeholders"), "warn"
    )

  def test_markdown_clean_passes(self) -> None:
    path = write(self.p("memo.md"), "# Memo\n\nAll numbers verified.\n")
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")
    self.assertNotIn("placeholders", self.checks(result, path))

  def test_required_terms_md(self) -> None:
    path = write(self.p("memo.md"), "# Memo\n\nThe load is 120 kN.\n")
    _, good, _ = self.run_preflight([{
        "path": path, "kind": "file", "required_terms": ["120 kN"],
    }])
    self.assertTrue(self.ok(good))
    self.assertEqual(
        self.deliverable_status(good, path, "required_terms"), "pass"
    )
    _, bad, _ = self.run_preflight([{
        "path": path, "kind": "file", "required_terms": ["250 kN"],
    }])
    self.assertFalse(self.ok(bad))
    self.assertEqual(
        self.deliverable_status(bad, path, "required_terms"), "fail"
    )

  def test_other_text_formats(self) -> None:
    for name, content in (
        ("notes.txt", "plain notes\n"),
        ("page.html", "<html><body><p>Hello</p></body></html>\n"),
        ("data.xml", "<root><item>1</item></root>\n"),
        ("config.yaml", "key: value\n"),
    ):
      path = write(self.p(name), content)
      _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
      self.assertTrue(self.ok(result), name)
      self.assertEqual(
          self.deliverable_status(result, path, "format"), "pass", name
      )

  def test_unknown_format_records_magic(self) -> None:
    data = b"\x01\x02\x03\x04BINARY-PAYLOAD"
    path = write(self.p("blob.dat"), data)
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")
    entry = result["deliverables"][0]
    self.assertEqual(entry["magic"], data[:16].hex())
    self.assertEqual(entry["format"], "dat")


class ExistenceAndSizeTests(PreflightTestCase):
  """Missing files, symlinks, size limits."""

  def test_missing_file_fails(self) -> None:
    path = self.p("missing.csv")
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "exists"), "fail")
    self.assertEqual(result["deliverables"], [])

  def test_symlink_deliverable_fails(self) -> None:
    real = write(self.p("real.txt"), "HELLO\n")
    link = self.p("link.txt")
    os.symlink(real, link)
    _, result, _ = self.run_preflight([{"path": link, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, link, "exists"), "fail")

  def test_file_where_directory_expected_fails(self) -> None:
    path = write(self.p("files"), "not a directory\n")
    _, result, _ = self.run_preflight([{"path": path, "kind": "dir"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "exists"), "fail")

  def test_directory_where_file_expected_fails(self) -> None:
    path = self.p("files")
    os.makedirs(path)
    write(os.path.join(path, "a.txt"), "x")
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "exists"), "fail")

  def test_ninety_mib_warns(self) -> None:
    path = self.p("big.dat")
    with open(path, "wb") as handle:
      handle.truncate(90 * MI)
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "size"), "warn")
    entry = result["deliverables"][0]
    self.assertEqual(entry["size"], 90 * MI)
    self.assertIsNotNone(entry["sha256"])

  def test_over_ninety_five_mib_fails(self) -> None:
    path = self.p("huge.dat")
    with open(path, "wb") as handle:
      handle.truncate(96 * MI)
    _, result, _ = self.run_preflight([{"path": path, "kind": "file"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "size"), "fail")
    entry = result["deliverables"][0]
    self.assertIsNone(entry["sha256"])
    self.assertEqual(entry["size"], 96 * MI)


class DirectoryTests(PreflightTestCase):
  """Directory deliverables."""

  def test_dir_with_new_file_passes(self) -> None:
    root = self.p("files")
    os.makedirs(root)
    write(os.path.join(root, "memo.md"), "# Memo\n")
    _, result, _ = self.run_preflight([{"path": root, "kind": "dir"}])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.deliverable_status(result, root, "exists"), "pass")
    self.assertEqual(
        self.deliverable_status(result, root, "fresh_files"), "pass"
    )
    entry = result["deliverables"][0]
    self.assertEqual(entry["kind"], "dir")
    self.assertEqual(entry["format"], "dir")
    self.assertIn("memo.md", entry["files"])

  def test_dir_with_only_old_files_fails(self) -> None:
    root = self.p("files")
    os.makedirs(root)
    old = write(os.path.join(root, "old.txt"), "old\n")
    os.utime(old, (self.started - 100, self.started - 100))
    _, result, _ = self.run_preflight([{"path": root, "kind": "dir"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, root, "fresh_files"), "fail"
    )

  def test_empty_dir_fails(self) -> None:
    root = self.p("files")
    os.makedirs(root)
    _, result, _ = self.run_preflight([{"path": root, "kind": "dir"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, root, "fresh_files"), "fail"
    )

  def test_missing_dir_fails(self) -> None:
    root = self.p("files")
    _, result, _ = self.run_preflight([{"path": root, "kind": "dir"}])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, root, "exists"), "fail")

  def test_nested_new_file_counts(self) -> None:
    root = self.p("files")
    os.makedirs(os.path.join(root, "sub", "deep"))
    write(os.path.join(root, "sub", "deep", "report.md"), "# Report\n")
    _, result, _ = self.run_preflight([{"path": root, "kind": "dir"}])
    self.assertTrue(self.ok(result))
    self.assertIn("sub/deep/report.md", result["deliverables"][0]["files"])

  def test_task_started_gates_freshness(self) -> None:
    root = self.p("files")
    os.makedirs(root)
    write(os.path.join(root, "a.txt"), "a\n")
    future = time.time() + 1000
    _, result, _ = self.run_preflight(
        [{"path": root, "kind": "dir"}], task_started=future
    )
    self.assertFalse(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, root, "fresh_files"), "fail"
    )


class InstructionPathTests(PreflightTestCase):
  """instruction_paths reporting: conservative warn vs fail."""

  def _valid_deliverable(self) -> str:
    path = write(self.p("out.md"), "done\n")
    return path

  def test_reference_like_missing_path_warns(self) -> None:
    good = self._valid_deliverable()
    missing = os.path.join(self.work, "data", "input.csv")
    _, result, _ = self.run_preflight(
        [{"path": good, "kind": "file"}], instruction_paths=[missing]
    )
    self.assertTrue(self.ok(result))
    self.assertEqual(self.status(result, missing, "instruction_path"), "warn")

  def test_deliverable_like_missing_path_fails(self) -> None:
    good = self._valid_deliverable()
    missing = os.path.join(self.work, "report.md")
    _, result, _ = self.run_preflight(
        [{"path": good, "kind": "file"}], instruction_paths=[missing]
    )
    self.assertFalse(self.ok(result))
    self.assertEqual(self.status(result, missing, "instruction_path"), "fail")

  def test_outside_workdir_missing_path_warns(self) -> None:
    good = self._valid_deliverable()
    missing = "/tmp/some-notes.txt"
    _, result, _ = self.run_preflight(
        [{"path": good, "kind": "file"}], instruction_paths=[missing]
    )
    self.assertTrue(self.ok(result))
    self.assertEqual(self.status(result, missing, "instruction_path"), "warn")

  def test_existing_instruction_path_is_silent(self) -> None:
    good = self._valid_deliverable()
    existing = write(self.p("data", "input.csv"), "a,b\n1,2\n")
    _, result, _ = self.run_preflight(
        [{"path": good, "kind": "file"}], instruction_paths=[existing]
    )
    self.assertTrue(self.ok(result))
    self.assertEqual(self.checks(result, existing), {})

  def test_planned_deliverable_fails_once(self) -> None:
    missing = os.path.join(self.work, "model.ifc")
    _, result, _ = self.run_preflight(
        [{"path": missing, "kind": "file"}], instruction_paths=[missing]
    )
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, missing, "exists"), "fail")
    self.assertNotIn("instruction_path", self.checks(result, missing))

  def test_known_directory_root_missing_fails(self) -> None:
    good = self._valid_deliverable()
    _, result, _ = self.run_preflight(
        [{"path": good, "kind": "file"}],
        instruction_paths=["/app/files/"],
    )
    self.assertFalse(self.ok(result))
    self.assertEqual(self.status(result, "/app/files", "instruction_path"),
                     "fail")


class WorkdirScanFallbackTests(PreflightTestCase):
  """Fallback scan for manifest-less tasks (no plan, no instruction paths)."""

  def test_new_file_is_checked_when_manifest_is_empty(self) -> None:
    path = write(self.p("hello.txt"), "HELLO\n")
    _, result, _ = self.run_preflight([], instruction_paths=[])
    self.assertTrue(self.ok(result))
    self.assertEqual(self.status(result, self.work, "workdir_scan"), "pass")
    self.assertEqual(self.deliverable_status(result, path, "exists"), "pass")
    self.assertEqual(self.deliverable_status(result, path, "format"), "pass")
    self.assertEqual(
        result["deliverables"][0]["path"], os.path.normpath(path)
    )

  def test_new_corrupt_zip_is_caught_by_scan(self) -> None:
    path = write(self.p("out.zip"), b"not a zip at all")
    _, result, _ = self.run_preflight([], instruction_paths=[])
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, path, "format"), "fail")

  def test_no_new_files_means_no_checks(self) -> None:
    old = write(self.p("old.txt"), "old\n")
    os.utime(old, (self.started - 100, self.started - 100))
    _, result, _ = self.run_preflight([], instruction_paths=[])
    self.assertTrue(self.ok(result))
    self.assertEqual(result["checks"], [])
    self.assertEqual(result["deliverables"], [])

  def test_hidden_and_skip_dirs_are_ignored(self) -> None:
    write(self.p(".hidden", "x.md"), "# Hidden\n")
    write(self.p(".git", "config"), "[core]\n")
    write(self.p("__pycache__", "x.pyc"), "junk")
    _, result, _ = self.run_preflight([], instruction_paths=[])
    self.assertTrue(self.ok(result))
    self.assertEqual(result["checks"], [])

  def test_scan_not_triggered_when_plan_has_deliverables(self) -> None:
    missing = os.path.join(self.work, "missing.txt")
    scratch = write(self.p("scratch.zip"), b"not a zip")
    _, result, _ = self.run_preflight(
        [{"path": missing, "kind": "file"}], instruction_paths=[]
    )
    self.assertFalse(self.ok(result))
    self.assertEqual(self.deliverable_status(result, missing, "exists"), "fail")
    self.assertEqual(self.checks(result, scratch), {})

  def test_scan_not_triggered_when_instruction_paths_present(self) -> None:
    scratch = write(self.p("scratch.zip"), b"not a zip")
    _, result, _ = self.run_preflight(
        [], instruction_paths=[os.path.join(self.work, "data", "input.csv")]
    )
    self.assertTrue(self.ok(result))
    self.assertEqual(self.checks(result, scratch), {})


class ManifestAndSafetyTests(PreflightTestCase):
  """Manifest errors, ok aggregation, non-mutation."""

  def test_missing_manifest_exits_2_with_json(self) -> None:
    missing = os.path.join(self.tmp, "nope.json")
    proc = subprocess.run(
        [PYTHON, SCRIPT, missing], capture_output=True, text=True, timeout=60
    )
    self.assertEqual(proc.returncode, 2)
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    self.assertFalse(payload["ok"])
    self.assertIn("error", payload)

  def test_invalid_manifest_json_exits_2(self) -> None:
    code, result, _ = self.run_preflight([], raw="{not json")
    self.assertEqual(code, 2)
    self.assertFalse(result["ok"])
    self.assertIn("error", result)

  def test_non_object_manifest_exits_2(self) -> None:
    code, result, _ = self.run_preflight([], raw="[1, 2, 3]")
    self.assertEqual(code, 2)
    self.assertFalse(result["ok"])
    self.assertIn("error", result)

  def test_no_arguments_exits_2(self) -> None:
    proc = subprocess.run(
        [PYTHON, SCRIPT], capture_output=True, text=True, timeout=60
    )
    self.assertEqual(proc.returncode, 2)
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    self.assertFalse(payload["ok"])
    self.assertIn("error", payload)

  def test_ok_aggregation(self) -> None:
    good = write(self.p("good.md"), "done\n")
    warn = write(self.p("warn.md"), "TODO: later\n")
    bad = write(self.p("bad.json"), "{oops")
    _, result, _ = self.run_preflight([
        {"path": good, "kind": "file"},
        {"path": warn, "kind": "file"},
    ])
    self.assertTrue(self.ok(result))
    _, result, _ = self.run_preflight([
        {"path": good, "kind": "file"},
        {"path": bad, "kind": "file"},
    ])
    self.assertFalse(self.ok(result))

  def test_never_modifies_deliverables(self) -> None:
    zip_path = make_zip(self.p("out.zip"), {"a.txt": "hello"})
    md_path = write(self.p("memo.md"), "# Memo\n")
    before = {}
    for path in (zip_path, md_path):
      with open(path, "rb") as handle:
        before[path] = (
            hashlib.sha256(handle.read()).hexdigest(),
            os.stat(path).st_mtime_ns,
        )
    self.run_preflight([
        {"path": zip_path, "kind": "file"},
        {"path": md_path, "kind": "file"},
    ])
    for path, (digest, mtime) in before.items():
      with open(path, "rb") as handle:
        self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), digest)
      self.assertEqual(os.stat(path).st_mtime_ns, mtime)

  def test_relative_deliverable_paths_resolve_against_workdir(self) -> None:
    path = write(self.p("files", "memo.md"), "# Memo\n")
    _, result, _ = self.run_preflight([
        {"path": "files/memo.md", "kind": "file"},
    ])
    self.assertTrue(self.ok(result))
    self.assertEqual(
        self.deliverable_status(result, path, "format"), "pass"
    )
    self.assertEqual(result["deliverables"][0]["path"], path)

  def test_deliverable_entries_carry_required_fields(self) -> None:
    md = write(self.p("memo.md"), "# Memo\n")
    zip_path = make_zip(self.p("out.zip"), {"a.txt": "x"})
    _, result, _ = self.run_preflight([
        {"path": md, "kind": "file"},
        {"path": zip_path, "kind": "file"},
    ])
    self.assertEqual(len(result["deliverables"]), 2)
    for entry in result["deliverables"]:
      for key in ("path", "size", "format", "sha256"):
        self.assertIn(key, entry)


if __name__ == "__main__":
  unittest.main(verbosity=2)
