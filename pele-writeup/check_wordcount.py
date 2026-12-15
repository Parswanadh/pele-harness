#!/usr/bin/env python3
"""check_wordcount.py — conservative word count for the PELE Stage-1 writeup.

Usage:
  python3 check_wordcount.py writeup.md [--limit 2000] [--target 1850]

The rubric caps the writeup at 2,000 words. Kaggle's counter may treat markdown/table pipes,
link URLs and captions differently from `wc -w`, so this script reports a conservative
"alnum tokens" count (every whitespace token that contains at least one letter or digit, with
markdown emphasis/heading/pipe/quote markers stripped) plus `wc -w`-style whitespace count,
and a per-section breakdown so trimming is easy.

Exit code: 0 if under --limit (prints a warning over --target); 1 if over --limit.
No third-party dependencies. Stdlib only (runs with the default `python3`).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SEPARATOR_ROW = re.compile(r"^\s*\|?[\s:|-]+\|[\s:|-]*$")


def strip_markdown(text: str) -> str:
    """Remove markdown syntax that should not create word tokens."""
    # fenced code blocks: keep their content (conservative; a writeup should have none)
    text = re.sub(r"^```.*?^```\s*$", lambda m: m.group(0), text, flags=re.M | re.S)
    # images -> alt text; links -> visible text (URLs dropped: Kaggle shows them as link targets)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    # bare URLs -> one token each (conservative)
    text = re.sub(r"https?://\S+", "URL", text)
    # HTML tags
    text = re.sub(r"<[^>]+>", " ", text)
    lines = []
    for line in text.splitlines():
        if SEPARATOR_ROW.match(line):
            continue
        line = re.sub(r"^\s{0,3}#{1,6}\s*", "", line)
        line = re.sub(r"^\s{0,3}>\s?", "", line)
        line = line.replace("|", " ")
        line = re.sub(r"[*_`~]+", "", line)
        lines.append(line)
    return "\n".join(lines)


def count_words(text: str) -> list[str]:
    """Whitespace tokens after markdown stripping; keep tokens with at least one alnum char."""
    tokens = []
    for tok in strip_markdown(text).split():
        core = tok.strip(".,;:!?()[]{}\"'“”‘’–—…")
        if core and any(ch.isalnum() for ch in core):
            tokens.append(core)
    return tokens


def sections(text: str) -> list[tuple[str, str]]:
    """Split on level-2 headings; returns [(title, body)] including a preamble part."""
    parts: list[tuple[str, list[str]]] = [("(header/preamble)", [])]
    in_fence = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
        if not in_fence and re.match(r"^##\s+", line):
            parts.append((line.strip("# ").strip(), [line]))
        else:
            parts[-1][1].append(line)
    return [(title, "\n".join(lines)) for title, lines in parts]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Conservative word count for the PELE writeup.")
    ap.add_argument("path", help="writeup markdown file")
    ap.add_argument("--limit", type=int, default=2000, help="hard limit (default 2000)")
    ap.add_argument("--target", type=int, default=1850, help="soft target (default 1850)")
    ap.add_argument("--quiet", action="store_true", help="only totals")
    a = ap.parse_args(argv)
    path = Path(a.path)
    if not path.is_file():
        print(f"error: no such file: {path}", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8")
    tokens = count_words(text)
    n = len(tokens)
    raw = len(text.split())
    # wc -w equivalent (markdown included) for comparison
    wc_tokens = len(text.split())

    print(f"file: {path}")
    print(f"conservative word count (markdown stripped, alnum tokens): {n}")
    print(f"wc -w equivalent (all whitespace tokens):                 {wc_tokens}  (informational)")
    print(f"limit: {a.limit}   target: {a.target}   buffer: {a.limit - n}")
    if not a.quiet:
        print("\nper-section (conservative count):")
        total = 0
        for title, body in sections(text):
            c = len(count_words(body))
            total += c
            if c:
                print(f"  {c:5d}  {title}")
        if total != n:
            print(f"  {n - total:5d}  (difference: tokens split across headings)")
    status = "OK"
    code = 0
    if n > a.limit:
        status = f"OVER LIMIT by {n - a.limit} words — cut before submission"
        code = 1
    elif n > a.target:
        status = f"within hard limit but over target by {n - a.target} — trim to be safe"
    print(f"\nstatus: {status}")
    return code


if __name__ == "__main__":
    sys.exit(main())
