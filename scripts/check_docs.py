#!/usr/bin/env python3
"""Documentation drift-guard for the Regency Healthcare repo.

Cheap, zero-false-positive checks that keep the docs honest as the repo
grows. Run via `make docs-check` or in CI. Exits non-zero on any finding.

Checks
------
A. Broken relative links — every Markdown `](./x)` / `](../x)` target
   (file or directory) must exist. Handles route-group parens like
   `app/(public)/CLAUDE.md` via balanced-paren parsing.
B. Case traps — links to `Architecture.md` (should be `ARCHITECTURE.md`)
   or lowercase `claude.md` (the root file is `CLAUDE.md`). These resolve
   fine on macOS but 404 on case-sensitive Linux/CI.
C. Stale monolith anchors — `Architecture §NN` / `Architecture.md §NN`
   references into the long-since-split monolithic doc.
D. Root `CLAUDE.md` exists with correct case (so Claude Code auto-loads it).

Why a custom script and not a linter: it encodes repo-specific invariants
(the case traps + the monolith-anchor pattern) that generic tools miss.
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "node_modules", ".next", "__pycache__", "venv", ".venv"}

findings: list[str] = []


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
        # strip optional title:  ](path "Title")
        target = target.split(' "', 1)[0].strip()
        yield target


def rel(path: str) -> str:
    return os.path.relpath(path, ROOT)


def main() -> int:
    # Check D — root memory file case
    if not os.path.exists(os.path.join(ROOT, "CLAUDE.md")):
        findings.append("D: root CLAUDE.md missing (Claude Code won't auto-load rules)")
    if os.path.exists(os.path.join(ROOT, "claude.md")) and not os.path.islink(
        os.path.join(ROOT, "claude.md")
    ):
        findings.append("D: lowercase root claude.md present — should be CLAUDE.md")

    monolith = re.compile(r"Architecture(\.md)? §\d")

    for f in md_files():
        text = open(f, encoding="utf-8").read()
        base = os.path.dirname(f)

        # Check C — stale monolith anchors
        for m in monolith.finditer(text):
            line = text[: m.start()].count("\n") + 1
            findings.append(f"C: {rel(f)}:{line}: stale monolith ref '{m.group(0)}'")

        for target in iter_links(text):
            if not target.startswith((".", "/")):
                continue  # external / anchor-only / bare
            link = target.split("#", 1)[0]
            if not link:
                continue
            # Check B — case traps
            bn = os.path.basename(link.rstrip("/"))
            if bn == "Architecture.md":
                findings.append(f"B: {rel(f)}: links to 'Architecture.md' (use ARCHITECTURE.md)")
            if bn == "claude.md":
                findings.append(f"B: {rel(f)}: links to 'claude.md' (use CLAUDE.md)")
            # Check A — broken relative link
            resolved = os.path.normpath(os.path.join(base, link))
            if not os.path.exists(resolved):
                findings.append(f"A: {rel(f)}: broken link -> {target}")

    if findings:
        print("Documentation drift-guard FAILED:\n")
        for x in findings:
            print("  " + x)
        print(f"\n{len(findings)} issue(s). See scripts/check_docs.py for the rules.")
        return 1
    print("Documentation drift-guard passed: links, case, and anchors are clean.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
