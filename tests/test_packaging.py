#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Packaging, plugin manifest, Python 3.9 syntax, and UTF-8 line-length checks."""

from __future__ import annotations

import json
from pathlib import Path
import py_compile
import subprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWED_PLUGIN_FIELDS = {
    "name",
    "displayName",
    "version",
    "description",
    "author",
    "homepage",
    "repository",
    "logo",
    "suggestedPrompts",
    "disabled",
}


class TestPackaging(unittest.TestCase):
    def test_plugin_json_and_hooks_json_valid(self) -> None:
        plugin_path = REPO_ROOT / "plugin.json"
        self.assertTrue(plugin_path.is_file())
        manifest = json.loads(plugin_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "agent-schedule-guard")
        unknown = set(manifest.keys()) - ALLOWED_PLUGIN_FIELDS
        self.assertEqual(unknown, set(), f"Unknown top-level plugin.json fields: {unknown}")
        self.assertTrue((REPO_ROOT / manifest["logo"]).is_file())
        self.assertLessEqual(len(manifest.get("suggestedPrompts", [])), 3)

        hooks_path = REPO_ROOT / "hooks.json"
        self.assertTrue(hooks_path.is_file())
        hooks = json.loads(hooks_path.read_text(encoding="utf-8"))
        self.assertIn("asg-stop-guard", hooks)
        self.assertIn("asg-schedule-pretool-guard", hooks)

    def test_all_python_files_compile_and_respect_py39_line_byte_limit(self) -> None:
        for path in sorted(REPO_ROOT.rglob("*.py")):
            rel = path.relative_to(REPO_ROOT)
            if any(part in {".git", "work", "scratch", "__pycache__"} for part in rel.parts):
                continue
            py_compile.compile(str(path), doraise=True)
            raw_bytes = path.read_bytes()
            self.assertIn(b"coding: utf-8", raw_bytes[:200], f"Missing UTF-8 coding cookie in {rel}")
            for lineno, line in enumerate(raw_bytes.splitlines(), start=1):
                self.assertLessEqual(
                    len(line),
                    1024,
                    f"{rel}:{lineno} exceeds 1024 UTF-8 bytes ({len(line)} bytes), which breaks CPython 3.9 tokenizer",
                )

    def test_standalone_hook_entrypoints_run_over_stdio(self) -> None:
        p_stop = subprocess.run(
            [sys.executable, str(REPO_ROOT / "hooks" / "stop_guard.py"), "--harness", "antigravity"],
            input="{}",
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_stop.returncode, 0, p_stop.stderr)
        self.assertEqual(json.loads(p_stop.stdout), {})

        p_pre = subprocess.run(
            [sys.executable, str(REPO_ROOT / "hooks" / "schedule_pretool_guard.py"), "--harness", "antigravity"],
            input=json.dumps(
                {
                    "toolCall": {
                        "name": "schedule",
                        "args": {"DurationSeconds": 60, "Prompt": "Check", "TimerCondition": "task-7"},
                    }
                }
            ),
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_pre.returncode, 0, p_pre.stderr)
        self.assertEqual(json.loads(p_pre.stdout)["decision"], "deny")


if __name__ == "__main__":
    unittest.main()
