#!/usr/bin/env python3
"""Documentation drift-guard for the Regency Healthcare repo.

Cheap, (near) zero-false-positive checks that keep the docs honest as the
repo grows. Run via `make docs-check` or in CI. Exits non-zero on any
finding.

Checks
------
A. Broken relative links — every Markdown `](./x)` / `](../x)` target
   (file or directory) must exist. Handles route-group parens like
   `app/(public)/CLAUDE.md` via balanced-paren parsing.
B. Case traps (links) — links to `Architecture.md` (should be
   `ARCHITECTURE.md`) or lowercase `claude.md` (root file is `CLAUDE.md`).
C. Stale monolith anchors — `Architecture §NN` / `Architecture.md §NN`
   into the long-since-split monolithic doc.
D. Root `CLAUDE.md` exists with correct case (so Claude Code auto-loads it).
E. Lowercase `` `claude.md` `` literals in prose (root file is `CLAUDE.md`).
F. Section-existence — a `path.md §N` / `path.md §M19` reference must
   resolve to a top-level section that actually exists in the target file.
   Catches refs into a doc's *old* numbering (e.g. `§26`, `§19.2`, `§M14`).
G. Non-ASCII in a link target — a look-alike char (e.g. Cyrillic `а`,
   U+0430) in an anchor slug silently breaks the jump.

Why a custom script and not a linter: it encodes repo-specific invariants
(case traps, the split-monolith section drift) that generic tools miss.
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "node_modules", ".next", "__pycache__", "venv", ".venv"}
SELF = os.path.abspath(__file__)

findings: list[str] = []

# A doc is "historical" if its drift is a record of the past, not a live
# pointer — exempt from the prose-level checks (E/F) but NOT from link checks.
HISTORICAL = {os.path.join(ROOT, "docs", "changelog.md")}

_HEADER = re.compile(r"^#{1,6}\s+\**(M?\d+(?:\.\d+)*)", re.MULTILINE)
_section_cache: dict[str, set[str]] = {}


def md_files() -> list[str]:
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f.endswith(".md"):
                out.append(os.path.join(base, f))
    return sorted(out)


def iter_links(text: str):
    """Yield link targets, handling nested parens in the target."""
    i = 0
    while True:
        j = text.find("](", i)
        if j == -1:
            return
        k = j + 2
        depth = 1
        while k < len(text) and depth:
            if text[k] == "(":
                depth += 1
            elif text[k] == ")":
                depth -= 1
            if depth == 0:
                break
            k += 1
        target = text[j + 2 : k]
        i = k + 1
        yield target.split(' "', 1)[0].strip()


def section_tops(path: str) -> set[str] | None:
    """Top-level section identifiers declared as headers in a file."""
    if path in _section_cache:
        return _section_cache[path]
    if not os.path.isfile(path):
        return None
    tops: set[str] = set()
    for m in _HEADER.finditer(open(path, encoding="utf-8").read()):
        tops.add(m.group(1).split(".")[0])
    _section_cache[path] = tops
    return tops


def resolve(ref_path: str, base: str) -> str | None:
    """Resolve a doc path tried relative-to-file then relative-to-root."""
    for cand in (os.path.normpath(os.path.join(base, ref_path)),
                 os.path.normpath(os.path.join(ROOT, ref_path))):
        if os.path.isfile(cand):
            return cand
    return None


def rel(path: str) -> str:
    return os.path.relpath(path, ROOT)


# `path.md` optionally closed by a backtick, then a § section token.
_SECREF = re.compile(r"([\w./()\-]+\.md)`?\s*§\s*(M?\d[\w.]*)")


def main() -> int:
    # Check D — root memory file case
    if not os.path.exists(os.path.join(ROOT, "CLAUDE.md")):
        findings.append("D: root CLAUDE.md missing (Claude Code won't auto-load rules)")
    if os.path.exists(os.path.join(ROOT, "claude.md")) and not os.path.islink(
        os.path.join(ROOT, "claude.md")
    ):
        findings.append("D: lowercase root claude.md present — should be CLAUDE.md")

    monolith = re.compile(r"Architecture(\.md)? §\d")
    claude_lc = re.compile(r"`claude\.md`")

    for f in md_files():
        if os.path.abspath(f) == SELF:
            continue
        text = open(f, encoding="utf-8").read()
        base = os.path.dirname(f)
        historical = os.path.abspath(f) in HISTORICAL

        # Check C — stale monolith anchors
        for m in monolith.finditer(text):
            line = text[: m.start()].count("\n") + 1
            findings.append(f"C: {rel(f)}:{line}: stale monolith ref '{m.group(0)}'")

        # Check E — lowercase `claude.md` literal
        if not historical:
            for m in claude_lc.finditer(text):
                line = text[: m.start()].count("\n") + 1
                findings.append(f"E: {rel(f)}:{line}: lowercase `claude.md` (use CLAUDE.md)")

        # Check F — section-existence
        if not historical:
            for m in _SECREF.finditer(text):
                ref_path, sec = m.group(1), m.group(2)
                target = resolve(ref_path, base)
                if target is None or os.path.abspath(target) == os.path.abspath(f):
                    continue  # unresolved (A handles) or self-ref
                tops = section_tops(target)
                if tops is None:
                    continue
                top = sec.split(".")[0]
                if top not in tops:
                    line = text[: m.start()].count("\n") + 1
                    findings.append(
                        f"F: {rel(f)}:{line}: '{ref_path} §{sec}' — no section "
                        f"'{top}' in {rel(target)}"
                    )

        for target in iter_links(text):
            # Check G — non-ASCII in a link target (e.g. a Cyrillic look-alike
            # in an anchor slug) silently breaks the jump.
            if target.startswith((".", "/", "#")) and any(ord(c) > 127 for c in target):
                bad = ", ".join(f"U+{ord(c):04X}" for c in target if ord(c) > 127)
                findings.append(f"G: {rel(f)}: non-ASCII in link target '{target}' [{bad}]")
            if not target.startswith((".", "/")):
                continue
            link = target.split("#", 1)[0]
            if not link:
                continue
            bn = os.path.basename(link.rstrip("/"))
            if bn == "Architecture.md":
                findings.append(f"B: {rel(f)}: links to 'Architecture.md' (use ARCHITECTURE.md)")
            if bn == "claude.md":
                findings.append(f"B: {rel(f)}: links to 'claude.md' (use CLAUDE.md)")
            resolved = os.path.normpath(os.path.join(base, link))
            if not os.path.exists(resolved):
                findings.append(f"A: {rel(f)}: broken link -> {target}")

    if findings:
        print("Documentation drift-guard FAILED:\n")
        for x in sorted(findings):
            print("  " + x)
        print(f"\n{len(findings)} issue(s). See scripts/check_docs.py for the rules.")
        return 1
    print("Documentation drift-guard passed: links, case, anchors, sections clean.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
