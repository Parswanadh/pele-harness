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

"""Deterministic deliverable preflight for the PELE harness.

This file is a standalone, stdlib-only script that also ships next to
`serve.py`.  The harness copies it into the task container as
`/tmp/ple_preflight.py` and runs:

    python3 /tmp/ple_preflight.py /tmp/ple_manifest.json

Manifest JSON:

    {
      "workdir": "/app",
      "task_started": 1797280000.0,
      "deliverables": [
        {"path": "/app/files/model.ifc", "kind": "file", "format": "ifc",
         "required_terms": ["IFCWALL"], "zip_members": ["solution.py"]}
      ],
      "instruction_paths": ["/app/files/model.ifc", "/app/data/loads.csv"]
    }

Checks performed (generic, no task ids or answers):

* every deliverable exists as a regular file (not a symlink) or real directory;
* files are non-empty, warn at >= 90 MiB and fail above 95 MiB;
* format validation by file extension: zip, docx, xlsx, pptx, pdf, ifc, py,
  json, csv, and text-like md/txt/html/xml/yaml; unknown formats must be
  non-empty and their first 16 bytes (hex) are recorded for the verifier;
* zip archives: non-empty, CRC/integrity test, relative member paths only
  (no absolute paths, no `..`, no backslashes), no duplicate or
  case-colliding member names, optional expected members;
* docx/xlsx/pptx: valid zip plus the required OOXML parts; optional
  `required_terms` are searched in extracted XML text; optional `zip_members`
  are checked as archive members like for zip;
* archive-member paths (e.g. `out/submission.zip/member.xlsx`) are never
  checked as standalone files: when the archive is a checked deliverable the
  member is folded into its `zip_members`, otherwise the nested path is
  skipped with a warning (never a failure). Instruction paths are folded the
  same way;
* placeholder markers (TODO/TBD/FIXME/[insert/lorem ipsum) in text files are
  reported as warnings;
* directories must exist and contain at least one regular file newer than
  `task_started`; up to 20 files are listed;
* paths named in the task that are missing are reported as failures when they
  are deliverable-like under the workdir (or a known deliverable directory),
  and as warnings when they look like inputs/reference paths or live outside
  the workdir.  Paths that are planned deliverables fail through the
  deliverable checks;
* fallback: when the manifest has no deliverables and no instruction paths (no
  plan was recorded and the task names no paths), regular files created under
  the workdir since `task_started` are checked as file deliverables.  No new
  files means no checks (a no-op task must not fail).

Output: exactly one JSON object on the last stdout line:

    {"ok": bool,
     "checks": [{"path": str, "check": str, "status": "pass|fail|warn",
                 "detail": str}],
     "deliverables": [{"path": str, "size": int, "format": str,
                       "sha256": str|null, ...}]}

The script never imports third-party packages, never executes a deliverable,
and never modifies a file.  Exit status is 0 after a normal check run (even
when `ok` is false) and 2 for a missing/unreadable manifest, with a JSON
error object on stdout.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import os
import posixpath
import re
import stat
import sys
import zipfile

# Artifact limits (docs/artifacts.md: 95 MiB per file): warn before the limit.
MAX_FILE_BYTES = 95 * 1024 * 1024
WARN_FILE_BYTES = 90 * 1024 * 1024
# Files above the limit are already failing; skip hashing them.
HASH_LIMIT_BYTES = MAX_FILE_BYTES
DETAIL_CHARS = 2000

# Deliverable extensions used to classify paths named in the task.
DELIVERABLE_EXTS = frozenset({
    ".ifc", ".zip", ".docx", ".xlsx", ".pptx", ".pdf", ".py", ".json",
    ".csv", ".md", ".txt", ".html", ".htm", ".xml", ".yaml", ".yml",
    ".step", ".stp", ".stl", ".obj", ".dxf", ".dwg", ".sql", ".js", ".ts",
    ".c", ".cpp", ".h", ".sh", ".png", ".jpg", ".jpeg", ".svg", ".ipynb",
})
# Known deliverable directory roots (trailing slash in the task text, stored
# here without one).
DIRECTORY_ROOTS = (
    "/app/files",
    "/filesystem",
    "/app/output",
    "/app/tools/.apps_data",
)
# Archive/office extensions whose path may be followed by member segments in
# a manifest or task statement (e.g. `out/submission.zip/member.xlsx`). Such a
# nested path is a member of the archive, never a standalone deliverable.
ARCHIVE_MEMBER_EXTS = frozenset({".zip", ".docx", ".xlsx", ".pptx"})
# Reference/input/spec-like path fragments: a missing path under one of these
# is reported as a warning, never a hard failure.
REFERENCE_MARKERS = (
    "/input/", "/inputs/", "/reference/", "/references/", "/spec/",
    "/specs/", "/fixture/", "/fixtures/", "/assets/", "/vendor/",
    "/templates/", "/data/", "/tmp/",
)

TEXT_FORMATS = frozenset({"md", "txt", "html", "xml", "yaml", "csv", "json",
                          "py"})
PLACEHOLDER_FORMATS = frozenset({"md", "txt", "html", "xml", "yaml"})
OFFICE_FORMATS = frozenset({"docx", "xlsx", "pptx"})
FORMAT_ALIASES = {"markdown": "md", "text": "txt", "htm": "html",
                  "yml": "yaml"}
PLACEHOLDER_RE = re.compile(
    r"\bTODO\b|\bTBD\b|\bFIXME\b|\[insert|lorem ipsum", re.I
)
OFFICE_REQUIRED = {
    "docx": ("[Content_Types].xml", "word/document.xml"),
    "xlsx": ("[Content_Types].xml", "xl/workbook.xml"),
    "pptx": ("[Content_Types].xml", "ppt/presentation.xml"),
}
OFFICE_TEXT_PATTERNS = {
    "docx": re.compile(
        r"^word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml$"
    ),
    "xlsx": re.compile(
        r"^xl/(sharedStrings|workbook)\.xml$|^xl/worksheets/[^/]+\.xml$"
    ),
    "pptx": re.compile(
        r"^ppt/(slides/slide\d+|notesSlides/notesSlide\d+)\.xml$"
    ),
}
OFFICE_TEXT_LIMIT = 8 * 1024 * 1024
MAX_SCAN_FILES = 5000
MAX_LISTED_FILES = 20
# Fallback workdir scan (only when the manifest has no deliverables and no
# paths named in the task): find files created/modified during the session so
# simple tasks still get deterministic coverage. Hidden and tool/cache
# directories are skipped; no new files means no checks (a no-op task must not
# fail).
SCAN_MAX_FILES = 2000
SCAN_MAX_NEW = 25
SCAN_SKIP_DIRS = frozenset({
    ".git", "__pycache__", "node_modules", ".venv", "venv", ".cache",
    ".config", ".local", ".npm", ".mypy_cache", ".pytest_cache", "tmp",
    "proc", "sys", "dev",
})


class ManifestError(Exception):
  """Raised when the manifest cannot be read or is not a JSON object."""


def clip(text: object, limit: int = DETAIL_CHARS) -> str:
  """Truncates `text` to at most `limit` characters."""
  text = str(text)
  if len(text) <= limit:
    return text
  return text[: limit - 3] + "..."


def make_check(path: str, name: str, status: str, detail: str) -> dict:
  """Builds one check row."""
  return {"path": path, "check": name, "status": status,
          "detail": clip(detail)}


def split_archive_member(path: str) -> tuple[str, str] | None:
  """Splits `<archive>/<member>` when an ancestor segment is an archive.

  Args:
    path: POSIX path, absolute or relative.

  Returns:
    `(archive_path, member_path)` for the first path segment (other than the
    last) whose extension is in `ARCHIVE_MEMBER_EXTS`, else None. The member
    may itself contain slashes. `/x/out.zip` alone is not nested.
  """
  if not path:
    return None
  normalized = os.path.normpath(path)
  leading = "/" if normalized.startswith("/") else ""
  parts = [part for part in normalized.split("/") if part]
  for index in range(len(parts) - 1):
    if os.path.splitext(parts[index])[1].lower() in ARCHIVE_MEMBER_EXTS:
      archive = leading + "/".join(parts[: index + 1])
      member = "/".join(parts[index + 1:])
      if archive and member:
        return archive, member
  return None


def is_dir_entry(entry: dict) -> bool:
  """Returns whether a manifest deliverable entries describes a directory."""
  kind = str(entry.get("kind") or "").strip().lower()
  if kind == "dir":
    return True
  if kind == "file":
    return False
  fmt = str(entry.get("format") or "").strip().lower().lstrip(".")
  raw = str(entry.get("path") or "").strip()
  return (
      raw.endswith("/")
      or fmt in ("dir", "directory", "folder")
      or fmt.startswith("dir")
  )


def normalize_format(entry: dict, path: str) -> str:
  """Chooses the validation format from the extension, then the plan format."""
  ext = os.path.splitext(path)[1].lower().lstrip(".")
  declared = str(entry.get("format") or "").strip().lower().lstrip(".")
  fmt = ext or declared
  return FORMAT_ALIASES.get(fmt, fmt) or "unknown"


def sha256_file(path: str, size: int) -> str | None:
  """Returns the SHA-256 hex digest, or None for files over the hash limit."""
  if size > HASH_LIMIT_BYTES:
    return None
  digest = hashlib.sha256()
  try:
    with open(path, "rb") as handle:
      for chunk in iter(lambda: handle.read(1 << 20), b""):
        digest.update(chunk)
  except OSError:
    return None
  return digest.hexdigest()


def magic_hex(path: str, count: int = 16) -> str:
  """Returns the first `count` bytes of a file as lowercase hex."""
  try:
    with open(path, "rb") as handle:
      return handle.read(count).hex()
  except OSError:
    return ""


def read_text(path: str) -> str:
  """Reads a file as text, replacing undecodable bytes."""
  with open(path, "rb") as handle:
    return handle.read().decode("utf-8", "replace")


def required_terms(entry: dict) -> list[str]:
  """Returns the non-empty required terms from a deliverable entry."""
  raw = entry.get("required_terms")
  if not isinstance(raw, list):
    return []
  terms = []
  for item in raw:
    if isinstance(item, (str, int, float)) and str(item).strip():
      terms.append(str(item))
  return terms


def check_required_terms(
    text: str, entry: dict, truncated: bool = False
) -> list[tuple[str, str, str]]:
  """Checks required terms in extracted text (case-insensitive)."""
  terms = required_terms(entry)
  if not terms:
    return []
  lowered = text.lower()
  missing = [term for term in terms if term.lower() not in lowered]
  if not missing:
    return [("required_terms", "pass",
             f"all {len(terms)} required term(s) present")]
  shown = ", ".join(repr(term) for term in missing[:10])
  if len(missing) > 10:
    shown += ", ..."
  if truncated:
    return [("required_terms", "warn",
             f"could not find required term(s) {shown} in the extracted"
             " text; extraction was capped, so inspect the full file")]
  return [("required_terms", "fail",
           f"missing required term(s): {shown}")]


def stream_missing_terms(path: str, terms: list[str]) -> list[str]:
  """Streams a text file and returns the terms not found (case-insensitive)."""
  pending = {term: True for term in terms}
  overlap_len = max((len(term) for term in terms), default=1) + 64
  tail = ""
  try:
    with open(path, "rb") as handle:
      while True:
        raw = handle.read(1 << 20)
        if not raw:
          break
        text = (tail + raw.decode("utf-8", "replace")).lower()
        for term in terms:
          if pending[term] and term.lower() in text:
            pending[term] = False
        if not any(pending.values()):
          break
        tail = text[-overlap_len:]
  except OSError:
    return list(terms)
  return [term for term, still in pending.items() if still]


# ---------------------------------------------------------------------------
# Archive / format validators
# ---------------------------------------------------------------------------


def zip_structure(path: str) -> tuple[list[str], list[str]]:
  """Checks zip integrity and member-name safety.

  Returns:
    (issues, all_member_names); issues is empty when the archive is sound.
  """
  issues: list[str] = []
  names: list[str] = []
  try:
    archive = zipfile.ZipFile(path, "r")
  except (zipfile.BadZipFile, OSError, ValueError, EOFError) as exc:
    return [f"not a valid zip archive ({type(exc).__name__}: {exc})"], []
  try:
    infos = archive.infolist()
    names = [info.filename for info in infos]
    if not names:
      issues.append("archive is empty (no members)")
    bad_paths = []
    for name in names:
      normalized = name.replace("\\", "/")
      parts = normalized.split("/")
      if (
          name.startswith("/")
          or normalized.startswith("/")
          or re.match(r"^[A-Za-z]:", normalized)
          or ".." in parts
          or "\\" in name
      ):
        bad_paths.append(name)
    if bad_paths:
      shown = ", ".join(repr(item) for item in bad_paths[:6])
      if len(bad_paths) > 6:
        shown += ", ..."
      issues.append(
          "member paths must be relative and stay inside the archive:"
          f" {shown}"
      )
    seen = set()
    duplicates = []
    lowered: dict[str, str] = {}
    collisions = []
    for name in names:
      if name in seen:
        duplicates.append(name)
      seen.add(name)
      key = name.lower()
      if key in lowered and lowered[key] != name:
        collisions.append(f"{lowered[key]} / {name}")
      else:
        lowered.setdefault(key, name)
    if duplicates:
      issues.append("duplicate member names: "
                    + ", ".join(repr(item) for item in duplicates[:6]))
    if collisions:
      issues.append("case-colliding member names: "
                    + ", ".join(collisions[:4]))
    try:
      bad_member = archive.testzip()
    except Exception as exc:  # pylint: disable=broad-except
      issues.append(f"integrity test failed ({type(exc).__name__}: {exc})")
    else:
      if bad_member is not None:
        issues.append(f"CRC/integrity failure in member {bad_member!r}")
    return issues, names
  finally:
    archive.close()


def member_present(expected: str, names: list[str]) -> bool:
  """Returns whether an expected zip member is present in `names`."""
  clean = expected.replace("\\", "/").strip()
  while clean.startswith("./"):
    clean = clean[2:]
  clean = clean.lstrip("/")
  has_dir = "/" in clean
  for name in names:
    normalized = name.replace("\\", "/")
    if normalized == clean or normalized.endswith("/" + clean):
      return True
    if not has_dir and posixpath.basename(normalized) == clean:
      return True
  return False


def validate_zip(path: str, entry: dict) -> tuple[list[tuple[str, str, str]], dict]:
  """Validates a .zip deliverable."""
  checks: list[tuple[str, str, str]] = []
  issues, names = zip_structure(path)
  if issues:
    checks.append(("format", "fail", "zip: " + "; ".join(issues)))
  else:
    checks.append(("format", "pass",
                   f"zip: {len(names)} member(s), integrity ok"))
  expected = entry.get("zip_members")
  if isinstance(expected, list):
    wanted = [str(item) for item in expected if str(item).strip()]
    if wanted:
      if issues:
        checks.append(("zip_members", "warn",
                       "cannot check expected members: the archive is"
                       " invalid"))
      else:
        missing = [m for m in wanted if not member_present(m, names)]
        if missing:
          shown = ", ".join(missing[:12])
          if len(missing) > 12:
            shown += ", ..."
          checks.append(("zip_members", "fail",
                         f"missing expected member(s): {shown}"))
        else:
          checks.append(("zip_members", "pass",
                         f"all {len(wanted)} expected member(s) present"))
  if required_terms(entry):
    checks.append(("required_terms", "warn",
                   "required_terms inside a zip cannot be checked"
                   " mechanically; the verifier must inspect the members"))
  return checks, {}


def office_text(path: str, fmt: str, names: list[str]) -> tuple[str, bool]:
  """Extracts text from office XML parts without third-party libraries."""
  pattern = OFFICE_TEXT_PATTERNS[fmt]
  pieces: list[str] = []
  total = 0
  truncated = False
  try:
    with zipfile.ZipFile(path, "r") as archive:
      for name in names:
        if not pattern.match(name):
          continue
        try:
          info = archive.getinfo(name)
          if info.file_size > OFFICE_TEXT_LIMIT:
            truncated = True
            continue
          raw = archive.read(name)
        except Exception:  # pylint: disable=broad-except
          continue
        xml = raw.decode("utf-8", "replace")
        text = html.unescape(re.sub(r"<[^>]+>", " ", xml))
        pieces.append(text)
        total += len(text)
        if total >= OFFICE_TEXT_LIMIT:
          truncated = True
          break
  except Exception:  # pylint: disable=broad-except
    return "", True
  return "\n".join(pieces), truncated


def validate_office(
    path: str, fmt: str, entry: dict
) -> tuple[list[tuple[str, str, str]], dict]:
  """Validates a .docx/.xlsx/.pptx deliverable."""
  checks: list[tuple[str, str, str]] = []
  issues, names = zip_structure(path)
  name_set = set(names)
  missing_parts = [
      part for part in OFFICE_REQUIRED[fmt] if part not in name_set
  ]
  if fmt == "xlsx" and not any(
      re.match(r"^xl/worksheets/[^/]+\.xml$", name) for name in names
  ):
    missing_parts.append("xl/worksheets/sheet*.xml (at least one sheet)")
  if issues or missing_parts:
    details = list(issues)
    if missing_parts:
      details.append("missing required part(s): " + ", ".join(missing_parts))
    checks.append(("format", "fail", f"{fmt}: " + "; ".join(details)))
    if required_terms(entry):
      checks.append(("required_terms", "warn",
                     f"required_terms not checked: not a valid {fmt}"))
    return checks, {}
  parts = ", ".join(OFFICE_REQUIRED[fmt])
  checks.append(("format", "pass",
                 f"{fmt}: valid zip with required parts ({parts})"))
  if required_terms(entry):
    text, truncated = office_text(path, fmt, names)
    if not text.strip() and not truncated:
      checks.append(("content", "warn",
                     f"{fmt}: no text could be extracted; check the"
                     " document has content"))
    checks += check_required_terms(text, entry, truncated=truncated)
  expected = entry.get("zip_members")
  if isinstance(expected, list):
    wanted = [str(item) for item in expected if str(item).strip()]
    if wanted:
      missing = [m for m in wanted if not member_present(m, names)]
      if missing:
        shown = ", ".join(missing[:12])
        if len(missing) > 12:
          shown += ", ..."
        checks.append(("zip_members", "fail",
                       f"missing expected member(s): {shown}"))
      else:
        checks.append(("zip_members", "pass",
                       f"all {len(wanted)} expected member(s) present"))
  return checks, {}


def validate_pdf(
    path: str, entry: dict
) -> tuple[list[tuple[str, str, str]], dict]:
  """Validates a .pdf deliverable: header and EOF marker."""
  checks: list[tuple[str, str, str]] = []
  size = os.path.getsize(path)
  try:
    with open(path, "rb") as handle:
      head = handle.read(8)
      handle.seek(max(0, size - 1024))
      tail = handle.read(1024)
  except OSError as exc:
    return [("format", "fail", f"pdf: cannot read file: {exc}")], {}
  issues = []
  if not head.startswith(b"%PDF-"):
    issues.append(f"missing %PDF- header (starts with {head[:8]!r})")
  if b"%%EOF" not in tail:
    issues.append("%%EOF marker not found in the last 1 KiB")
  if issues:
    checks.append(("format", "fail", "pdf: " + "; ".join(issues)))
  else:
    checks.append(("format", "pass",
                   "pdf: %PDF- header and %%EOF marker present"))
  if required_terms(entry):
    checks.append(("required_terms", "warn",
                   "required_terms cannot be checked mechanically in a PDF;"
                   " the verifier must inspect the content"))
  return checks, {}


def validate_ifc(
    path: str, entry: dict
) -> tuple[list[tuple[str, str, str]], dict]:
  """Validates a .ifc deliverable (ISO-10303-21 STEP file)."""
  checks: list[tuple[str, str, str]] = []
  try:
    with open(path, "rb") as handle:
      raw_head = handle.read(4096)
      head = raw_head.lstrip()
      has_end = b"END-ISO-10303-21;" in raw_head
      has_project = b"IFCPROJECT" in raw_head
      overlap = raw_head[-64:]
      while not (has_end and has_project):
        chunk = handle.read(1 << 20)
        if not chunk:
          break
        window = overlap + chunk
        if b"END-ISO-10303-21;" in window:
          has_end = True
        if b"IFCPROJECT" in window:
          has_project = True
        overlap = window[-64:]
  except OSError as exc:
    return [("format", "fail", f"ifc: cannot read file: {exc}")], {}
  issues = []
  if not head.startswith(b"ISO-10303-21;"):
    issues.append(
        f"does not start with 'ISO-10303-21;' (starts with {head[:40]!r})"
    )
  if not has_end:
    issues.append("missing 'END-ISO-10303-21;' trailer")
  if issues:
    checks.append(("format", "fail", "ifc: " + "; ".join(issues)))
  else:
    checks.append(("format", "pass",
                   "ifc: ISO-10303-21 header and END-ISO-10303-21 trailer"
                   " present"))
  if not has_project:
    checks.append(("content", "warn",
                   "IFC has no IFCPROJECT entity; check the model is not"
                   " empty"))
  terms = required_terms(entry)
  if terms:
    missing = stream_missing_terms(path, terms)
    if missing:
      shown = ", ".join(repr(term) for term in missing[:10])
      checks.append(("required_terms", "fail",
                     f"missing required term(s): {shown}"))
    else:
      checks.append(("required_terms", "pass",
                     f"all {len(terms)} required term(s) present"))
  return checks, {}


def validate_python(
    path: str, entry: dict
) -> tuple[list[tuple[str, str, str]], dict]:
  """Validates a .py deliverable by compiling it in memory (never running it)."""
  checks: list[tuple[str, str, str]] = []
  text = read_text(path)
  try:
    compile(text, path, "exec")
  except (SyntaxError, ValueError) as exc:
    checks.append(("format", "fail",
                   f"python does not compile: {type(exc).__name__}: {exc}"))
  else:
    checks.append(("format", "pass",
                   "python compiles (syntax checked in memory, not executed)"))
  checks += check_required_terms(text, entry)
  return checks, {}


def validate_json(
    path: str, entry: dict
) -> tuple[list[tuple[str, str, str]], dict]:
  """Validates a .json deliverable."""
  text = read_text(path)
  try:
    data = json.loads(text)
  except ValueError as exc:
    return [("format", "fail", f"invalid JSON: {exc}")], {}
  kind = type(data).__name__
  checks = [("format", "pass", f"valid JSON ({kind})")]
  checks += check_required_terms(text, entry)
  return checks, {}


def validate_csv(
    path: str, entry: dict
) -> tuple[list[tuple[str, str, str]], dict]:
  """Validates a .csv deliverable: parseable and at least one non-empty row."""
  text = read_text(path)
  rows = 0
  capped = False
  try:
    for row in csv.reader(io.StringIO(text)):
      if any(str(cell).strip() for cell in row):
        rows += 1
        if rows >= 100000:
          capped = True
          break
  except csv.Error as exc:
    return [("format", "fail", f"CSV parse error: {exc}")], {}
  if rows == 0:
    return [("format", "fail", "CSV has no non-empty rows")], {}
  count = f"{rows}+" if capped else str(rows)
  checks = [("format", "pass", f"CSV parses ({count} non-empty row(s))")]
  checks += check_required_terms(text, entry)
  return checks, {}


def validate_text(
    path: str, fmt: str, entry: dict
) -> tuple[list[tuple[str, str, str]], dict]:
  """Validates markdown/text/html/xml/yaml: non-empty, placeholder warnings."""
  text = read_text(path)
  if not text.strip():
    return [("format", "fail",
             f"{fmt} file has no non-whitespace content")], {}
  checks: list[tuple[str, str, str]] = [
      ("format", "pass", f"{fmt}: non-empty text ({len(text)} chars)")
  ]
  markers = sorted({match.group(0) for match in PLACEHOLDER_RE.finditer(text)})
  if markers:
    shown = ", ".join(repr(marker) for marker in markers[:6])
    checks.append(("placeholders", "warn",
                   f"unresolved placeholder marker(s) {shown}; confirm this"
                   " is intended or replace them"))
  checks += check_required_terms(text, entry)
  return checks, {}


def validate_format(
    path: str, fmt: str, entry: dict
) -> tuple[list[tuple[str, str, str]], dict]:
  """Dispatches format validation by normalized format name."""
  if fmt == "zip":
    return validate_zip(path, entry)
  if fmt in OFFICE_FORMATS:
    return validate_office(path, fmt, entry)
  if fmt == "pdf":
    return validate_pdf(path, entry)
  if fmt == "ifc":
    return validate_ifc(path, entry)
  if fmt == "py":
    return validate_python(path, entry)
  if fmt == "json":
    return validate_json(path, entry)
  if fmt == "csv":
    return validate_csv(path, entry)
  if fmt in PLACEHOLDER_FORMATS:
    return validate_text(path, fmt, entry)
  magic = magic_hex(path)
  checks: list[tuple[str, str, str]] = [(
      "format", "pass",
      f"unrecognized format {fmt!r}; non-empty, first 16 bytes (hex)"
      f" {magic or '(unreadable)'}; a verifier must inspect the content",
  )]
  if required_terms(entry):
    checks.append(("required_terms", "warn",
                   "required_terms cannot be checked mechanically for an"
                   " unknown format; the verifier must inspect it"))
  return checks, {"magic": magic}


# ---------------------------------------------------------------------------
# Deliverable checks
# ---------------------------------------------------------------------------


def check_file(path: str, entry: dict) -> tuple[list[dict], dict | None]:
  """Checks one file deliverable; returns (checks, deliverable_info)."""
  checks: list[dict] = []
  fmt = normalize_format(entry, path)
  try:
    info = os.lstat(path)
  except FileNotFoundError:
    checks.append(make_check(path, "exists", "fail", "file does not exist"))
    return checks, None
  except OSError as exc:
    checks.append(make_check(path, "exists", "fail",
                             f"cannot stat file: {exc}"))
    return checks, None
  if stat.S_ISLNK(info.st_mode):
    checks.append(make_check(
        path, "exists", "fail",
        "is a symlink; graders receive only regular files (write the real"
        " file at this path)",
    ))
    return checks, None
  if not stat.S_ISREG(info.st_mode):
    kind = "directory" if stat.S_ISDIR(info.st_mode) else "special file"
    checks.append(make_check(path, "exists", "fail",
                             f"is a {kind}, expected a regular file"))
    return checks, None
  size = info.st_size
  checks.append(make_check(path, "exists", "pass", "regular file"))
  if size == 0:
    checks.append(make_check(path, "size", "fail",
                             "file is empty (0 bytes)"))
  elif size > MAX_FILE_BYTES:
    checks.append(make_check(
        path, "size", "fail",
        f"{size} bytes is over the 95 MiB per-file artifact limit"
        f" ({MAX_FILE_BYTES} bytes)",
    ))
  elif size >= WARN_FILE_BYTES:
    checks.append(make_check(
        path, "size", "warn",
        f"{size} bytes is at or over 90 MiB; the per-file artifact limit"
        " is 95 MiB",
    ))
  else:
    checks.append(make_check(path, "size", "pass", f"{size} bytes"))
  sha = sha256_file(path, size)
  out: dict = {"path": path, "size": size, "format": fmt, "sha256": sha}
  if size > MAX_FILE_BYTES:
    checks.append(make_check(
        path, "format", "warn",
        "format validation skipped for a file over 95 MiB; the size check"
        " already fails",
    ))
    return checks, out
  try:
    extra, extra_info = validate_format(path, fmt, entry)
  except Exception as exc:  # pylint: disable=broad-except
    extra = [("format", "warn",
              f"checker error while validating {fmt}:"
              f" {type(exc).__name__}: {exc}")]
    extra_info = {}
  for name, status, detail in extra:
    checks.append(make_check(path, name, status, detail))
  if extra_info.get("magic") is not None:
    out["magic"] = extra_info["magic"]
  return checks, out


def check_dir(
    path: str, task_started: float
) -> tuple[list[dict], dict | None]:
  """Checks one directory deliverable; returns (checks, deliverable_info)."""
  checks: list[dict] = []
  try:
    info = os.lstat(path)
  except FileNotFoundError:
    checks.append(make_check(path, "exists", "fail",
                             "directory does not exist"))
    return checks, None
  except OSError as exc:
    checks.append(make_check(path, "exists", "fail",
                             f"cannot stat directory: {exc}"))
    return checks, None
  if stat.S_ISLNK(info.st_mode):
    checks.append(make_check(
        path, "exists", "fail",
        "is a symlink; graders receive only regular directories (create the"
        " real directory)",
    ))
    return checks, None
  if not stat.S_ISDIR(info.st_mode):
    checks.append(make_check(path, "exists", "fail",
                             "is a file, expected a directory"))
    return checks, None
  total_files = 0
  total_size = 0
  newer: list[str] = []
  newer_count = 0
  sample: list[str] = []
  truncated = False
  for root, dirs, names in os.walk(path, followlinks=False):
    dirs[:] = sorted(
        name for name in dirs if not os.path.islink(os.path.join(root, name))
    )
    for name in sorted(names):
      full = os.path.join(root, name)
      try:
        child = os.lstat(full)
      except OSError:
        continue
      if not stat.S_ISREG(child.st_mode):
        continue
      total_files += 1
      total_size += child.st_size
      rel = os.path.relpath(full, path)
      if len(sample) < MAX_LISTED_FILES:
        sample.append(rel)
      if child.st_mtime >= task_started:
        newer_count += 1
        if len(newer) < MAX_LISTED_FILES:
          newer.append(rel)
      if total_files >= MAX_SCAN_FILES:
        truncated = True
        break
    if truncated:
      break
  exists_detail = f"directory (scanned {total_files} regular file(s)"
  if truncated:
    exists_detail += f", scan capped at {MAX_SCAN_FILES}"
  exists_detail += ")"
  checks.append(make_check(path, "exists", "pass", exists_detail))
  if newer_count:
    detail = f"{newer_count} regular file(s) newer than the task start"
    if newer:
      detail += "; e.g. " + ", ".join(newer[:8])
      if newer_count > len(newer):
        detail += f" (+{newer_count - len(newer)} more)"
    checks.append(make_check(path, "fresh_files", "pass", detail))
  else:
    detail = (
        f"no regular file newer than the task start"
        f" (task_started={task_started:.0f})"
    )
    if sample:
      detail += "; existing files: " + ", ".join(sample[:8])
    else:
      detail += "; the directory is empty"
    checks.append(make_check(path, "fresh_files", "fail", detail))
  out: dict = {
      "path": path,
      "kind": "dir",
      "size": total_size,
      "format": "dir",
      "sha256": None,
      "files": newer[:MAX_LISTED_FILES] if newer else sample[:MAX_LISTED_FILES],
  }
  return checks, out


# ---------------------------------------------------------------------------
# Instruction-path classification
# ---------------------------------------------------------------------------


def reference_like(path: str, workdir: str) -> bool:
  """Returns whether `path` sits under a reference/input/spec-like directory.

  For paths inside the workdir the markers are matched against the workdir-
  relative path, so a workdir that itself lives under e.g. `/tmp` or `/data`
  does not turn every deliverable into a reference path.
  """
  normalized = path.rstrip("/") or "/"
  root = (workdir or "/").rstrip("/") or "/"
  lowered = normalized.lower()
  if root != "/" and (normalized == root or normalized.startswith(root + "/")):
    rel = "/" + normalized[len(root):].lstrip("/")
    lowered = rel.lower()
  return any(marker in lowered for marker in REFERENCE_MARKERS)


def missing_instruction_is_hard(path: str, workdir: str) -> bool:
  """Returns whether a missing instruction path should fail (vs warn).

  Conservative rule: only a deliverable-like path under the workdir that is
  not under a reference/spec-like path, or a known deliverable directory root,
  is a hard failure.  Everything else (inputs, reference files, paths outside
  the workdir) is only a warning; planned deliverables fail via their own
  checks.
  """
  normalized = path.rstrip("/") or "/"
  if split_archive_member(normalized) is not None:
    return False
  root = (workdir or "/").rstrip("/") or "/"
  if normalized in DIRECTORY_ROOTS:
    return True
  if not (normalized == root or normalized.startswith(root + "/")):
    return False
  if reference_like(normalized, workdir):
    return False
  return os.path.splitext(normalized)[1].lower() in DELIVERABLE_EXTS


def scan_workdir_new_files(
    workdir: str, task_started: float
) -> tuple[list[str], int, bool]:
  """Finds regular files under `workdir` newer than `task_started`.

  Used only as a fallback when the manifest lists no deliverables and no
  instruction paths. Hidden/skip directories are not walked, symlinks and
  non-regular files are ignored, and the walk is capped.

  Args:
    workdir: Task working directory.
    task_started: Epoch seconds when the task started.

  Returns:
    (new_file_paths, scanned_count, truncated). New paths are absolute and
    capped at SCAN_MAX_NEW; scanned_count is the number of regular files
    examined (capped at SCAN_MAX_FILES).
  """
  if not workdir or not os.path.isdir(workdir):
    return [], 0, False
  root = os.path.normpath(workdir)
  scanned = 0
  truncated = False
  new_files: list[tuple[float, str]] = []
  for current, dirs, names in os.walk(root, followlinks=False):
    dirs[:] = sorted(
        name for name in dirs
        if not name.startswith(".")
        and name not in SCAN_SKIP_DIRS
        and not os.path.islink(os.path.join(current, name))
    )
    for name in sorted(names):
      if name.startswith("."):
        continue
      full = os.path.join(current, name)
      try:
        info = os.lstat(full)
      except OSError:
        continue
      if not stat.S_ISREG(info.st_mode):
        continue
      scanned += 1
      if info.st_mtime >= task_started:
        new_files.append((info.st_mtime, full))
      if scanned >= SCAN_MAX_FILES:
        truncated = True
        break
    if truncated:
      break
  new_files.sort(key=lambda item: (item[0], item[1]))
  return [path for _, path in new_files[:SCAN_MAX_NEW]], scanned, truncated


def check_instruction_paths(
    raw_paths: object, deliverable_paths: set[str], workdir: str
) -> list[dict]:
  """Reports missing paths named in the task that are not planned deliverables."""
  checks: list[dict] = []
  if not isinstance(raw_paths, list):
    return checks
  seen = set()
  for raw in raw_paths:
    if not isinstance(raw, str) or not raw.strip():
      continue
    path = raw.strip()
    if not os.path.isabs(path):
      path = os.path.join(workdir, path)
    path = os.path.normpath(path)
    if path in seen or path in deliverable_paths:
      continue
    seen.add(path)
    if os.path.lexists(path):
      continue
    if missing_instruction_is_hard(path, workdir):
      checks.append(make_check(
          path, "instruction_path", "fail",
          "path is named in the task but does not exist; it is a"
          " deliverable-like path under the workdir (create it, or correct"
          " the plan if it is not a deliverable)",
      ))
    else:
      checks.append(make_check(
          path, "instruction_path", "warn",
          "path is named in the task but does not exist; it looks like an"
          " input, reference or out-of-workdir path, so it is not treated"
          " as a hard failure (verify with the task)",
      ))
  return checks


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def load_manifest(argv: list[str]) -> dict:
  """Loads and validates the manifest file."""
  if len(argv) < 2:
    raise ManifestError("usage: preflight.py MANIFEST.json")
  path = argv[1]
  try:
    with open(path, "r", encoding="utf-8") as handle:
      data = json.load(handle)
  except FileNotFoundError:
    raise ManifestError(f"manifest not found: {path}") from None
  except (OSError, ValueError) as exc:
    raise ManifestError(f"cannot read manifest {path}: {exc}") from None
  if not isinstance(data, dict):
    raise ManifestError("manifest must be a JSON object")
  return data


def _merge_zip_members(target: dict, values: object) -> None:
  """Adds unique zip/office member expectations to a manifest entry."""
  if not isinstance(values, list):
    return
  have = target.get("zip_members")
  if not isinstance(have, list):
    have = []
    target["zip_members"] = have
  for item in values:
    member = str(item)
    if member.strip() and member not in have:
      have.append(member)


def run(manifest: dict) -> dict:
  """Checks all deliverables and instruction paths in `manifest`.

  Archive-member paths (e.g. `out/submission.zip/member.xlsx`) are folded
  into their archive before checking: when the archive is a checked file
  deliverable, the member becomes a `zip_members` expectation on that archive
  (validated by the zip/office validators), and it is never emitted as a
  standalone `exists` file check. When the archive is not a manifest
  deliverable, the nested path is skipped with a warning, never a failure.
  Instruction paths are folded the same way; a missing archive path is still
  reported by the conservative instruction-path rule.
  """
  workdir = str(manifest.get("workdir") or os.getcwd())
  try:
    task_started = float(manifest.get("task_started"))
  except (TypeError, ValueError):
    task_started = 0.0
  raw_deliverables = manifest.get("deliverables")
  deliverables = raw_deliverables if isinstance(raw_deliverables, list) else []
  raw_instruction_paths = manifest.get("instruction_paths")
  instruction_paths = (
      raw_instruction_paths if isinstance(raw_instruction_paths, list) else []
  )
  checks: list[dict] = []
  deliverable_output: list[dict] = []
  deliverable_paths: set[str] = set()
  # Normalize deliverable entries and split nested archive-member paths out.
  entries: list[dict] = []
  by_path: dict[str, dict] = {}
  nested_deliverables: list[tuple[str, str, str]] = []
  for raw_entry in deliverables:
    if not isinstance(raw_entry, dict):
      continue
    raw = str(raw_entry.get("path") or "").strip()
    if not raw:
      continue
    path = raw if os.path.isabs(raw) else os.path.join(workdir, raw)
    path = os.path.normpath(path)
    split = split_archive_member(path)
    if split is not None:
      archive, member = split
      nested_deliverables.append((path, archive, member))
      continue
    entry = dict(raw_entry)
    entry["path"] = path
    if isinstance(entry.get("zip_members"), list):
      entry["zip_members"] = list(entry["zip_members"])
    existing = by_path.get(path)
    if existing is not None:
      _merge_zip_members(existing, entry.get("zip_members"))
      continue
    entries.append(entry)
    by_path[path] = entry
  # Fold nested members onto the archive deliverable when it is checked as a
  # file; otherwise remember them for a non-failing warning.
  pending_nested: list[tuple[str, str, str]] = []
  for path, archive, member in nested_deliverables:
    parent = by_path.get(archive)
    if parent is not None and not is_dir_entry(parent):
      _merge_zip_members(parent, [member])
    else:
      pending_nested.append((path, archive, member))
  # Fold nested instruction paths into their archive too: attach them to a
  # checked archive as expected members; otherwise check the archive path
  # itself (a missing deliverable-like archive is still reported below).
  folded_instruction_paths: list[str] = []
  for raw in instruction_paths:
    if not isinstance(raw, str) or not raw.strip():
      continue
    path = raw.strip()
    if not os.path.isabs(path):
      path = os.path.join(workdir, path)
    path = os.path.normpath(path)
    split = split_archive_member(path)
    if split is not None:
      archive, member = split
      parent = by_path.get(archive)
      if parent is not None and not is_dir_entry(parent):
        _merge_zip_members(parent, [member])
        continue
      path = archive
    if path not in folded_instruction_paths:
      folded_instruction_paths.append(path)
  for entry in entries:
    path = entry["path"]
    if path in deliverable_paths:
      continue
    deliverable_paths.add(path)
    if is_dir_entry(entry):
      found, info = check_dir(path, task_started)
    else:
      found, info = check_file(path, entry)
    checks.extend(found)
    if info is not None:
      deliverable_output.append(info)
  # A nested plan path whose archive is not checked must not fail on its own:
  # skip the standalone file check and point at the archive/member form.
  for path, archive, member in pending_nested:
    checks.append(make_check(
        path, "nested_archive_path", "warn",
        f"path is a member of archive {archive}, which is not a manifest"
        " deliverable; skipped as a standalone file check (record the archive"
        " path as the deliverable and list the member under zip_members)",
    ))
  # Conservative fallback for manifest-less tasks (no plan, no paths named in
  # the task): check files created under the workdir during this session. No
  # new files means no checks, so a no-op task ("do not create files") is not
  # turned into a failure; a simple "write hello.txt" task still gets
  # deterministic exists/size/format checks.
  has_instruction_paths = any(
      isinstance(item, str) and item.strip()
      for item in folded_instruction_paths
  )
  if (
      not deliverable_paths
      and not has_instruction_paths
      and task_started > 0
  ):
    scanned, scanned_count, scan_truncated = scan_workdir_new_files(
        workdir, task_started
    )
    if scanned:
      rel_list = ", ".join(
          os.path.relpath(path, workdir) for path in scanned[:10]
      )
      if len(scanned) > 10:
        rel_list += ", ..."
      detail = (
          f"no plan/instruction deliverables; scanned {scanned_count} regular"
          f" file(s) under {workdir}, {len(scanned)} new since the task"
          f" start: {rel_list}"
      )
      if scan_truncated:
        detail += f" (scan capped at {SCAN_MAX_FILES})"
      checks.append(make_check(workdir, "workdir_scan", "pass", detail))
      for path in scanned:
        if path in deliverable_paths:
          continue
        deliverable_paths.add(path)
        found, info = check_file(path, {"path": path, "kind": "file"})
        checks.extend(found)
        if info is not None:
          deliverable_output.append(info)
  checks.extend(
      check_instruction_paths(
          folded_instruction_paths, deliverable_paths, workdir
      )
  )
  ok = not any(row["status"] == "fail" for row in checks)
  return {"ok": ok, "checks": checks, "deliverables": deliverable_output}


def emit(payload: dict, code: int) -> None:
  """Writes one JSON object to stdout and exits with `code`."""
  sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
  sys.stdout.flush()
  raise SystemExit(code)


def main(argv: list[str]) -> None:
  """Runs the checker and prints the result JSON."""
  try:
    manifest = load_manifest(argv)
  except ManifestError as exc:
    emit({"ok": False, "error": str(exc), "checks": [], "deliverables": []}, 2)
  try:
    result = run(manifest)
  except Exception as exc:  # pylint: disable=broad-except
    emit(
        {
            "ok": False,
            "error": f"preflight crashed: {type(exc).__name__}: {exc}",
            "checks": [],
            "deliverables": [],
        },
        2,
    )
  emit(result, 0)


if __name__ == "__main__":
  main(sys.argv)
