#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Public hygiene check ensuring no local paths, tokens, or secrets are committed."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKIP_PARTS = {".git", "work", "scratch", "__pycache__", ".pytest_cache"}

SECRET_PATTERNS = (
    ("macOS user home path", re.compile(r"/Users/[A-Za-z0-9._-]+/")),
    ("Linux user home path", re.compile(r"/home/[A-Za-z0-9._-]+/")),
    ("GitHub classic/OAuth token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("OpenAI-style API key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("AWS access key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private key header", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)


class TestSanitization(unittest.TestCase):
    def test_no_local_paths_or_secrets_in_tracked_files(self) -> None:
        hits: list[str] = []
        for path in sorted(REPO_ROOT.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(REPO_ROOT)
            if any(part in SKIP_PARTS for part in rel.parts):
                continue
            if rel.as_posix() == "tests/test_sanitization.py":
                continue
            if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".pdf", ".woff", ".ttf"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for label, pattern in SECRET_PATTERNS:
                m = pattern.search(text)
                if m:
                    hits.append(f"{rel.as_posix()}: matched {label} ({m.group(0)!r})")
        self.assertEqual(hits, [], "Sanitization findings:\n" + "\n".join(hits))


if __name__ == "__main__":
    unittest.main()
