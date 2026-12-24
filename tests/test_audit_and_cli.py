#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end tests for CLI audit, check-text, and multi-harness install/uninstall/status."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agent_schedule_guard.audit import audit_transcript
from agent_schedule_guard.installer import get_install_status, install_guard, uninstall_guard

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestAuditAndInstaller(unittest.TestCase):
    def test_audit_antigravity_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tr = Path(tmp) / "transcript.jsonl"
            rows = [
                {"step": 1, "type": "USER_INPUT", "timestamp": "2026-12-24T10:00:00Z", "content": "Run job"},
                {
                    "step": 2,
                    "type": "SYSTEM_MESSAGE",
                    "timestamp": "2026-12-24T10:00:01Z",
                    "content": "Plan mode is off: this turn runs on the execution model.",
                },
                {
                    "step": 3,
                    "type": "PLANNER_RESPONSE",
                    "timestamp": "2026-12-24T10:01:00Z",
                    "content": "60 秒后读取完整的 report.md。",
                },
                {"step": 4, "type": "USER_INPUT", "timestamp": "2026-12-24T10:19:00Z", "content": "Why did you stop?"},
                {
                    "step": 5,
                    "type": "SCHEDULE",
                    "tool": "schedule",
                    "status": "RUNNING",
                    "timestamp": "2026-12-24T10:19:05Z",
                    "result": "Tool is running as a background task with task id: task-5",
                },
                {
                    "step": 6,
                    "type": "PLANNER_RESPONSE",
                    "timestamp": "2026-12-24T10:19:06Z",
                    "content": "已设置 90 秒定时，到期后自动检查。",
                },
            ]
            with tr.open("w", encoding="utf-8") as fh:
                for row in rows:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")

            report = audit_transcript(tr)
            self.assertEqual(report["format"], "antigravity")
            self.assertEqual(report["finding_count"], 1)
            finding = report["findings"][0]
            self.assertEqual(finding["step"], 3)
            self.assertEqual(finding["kind"], "phantom_timer")
            self.assertEqual(finding["gap_seconds"], 1080.0)
            self.assertEqual(finding["next_event_type"], "USER_INPUT")

    def test_audit_claude_code_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tr = Path(tmp) / "cc.jsonl"
            rows = [
                {
                    "type": "user",
                    "timestamp": "2026-12-24T11:00:00Z",
                    "message": {"role": "user", "content": "Watch CI"},
                },
                {
                    "type": "assistant",
                    "timestamp": "2026-12-24T11:00:10Z",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "Will read ci_output.log in 2 minutes."}],
                    },
                },
                {
                    "type": "user",
                    "timestamp": "2026-12-24T11:15:10Z",
                    "message": {"role": "user", "content": "Hello?"},
                },
            ]
            with tr.open("w", encoding="utf-8") as fh:
                for row in rows:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")

            report = audit_transcript(tr)
            self.assertEqual(report["format"], "claude-code")
            self.assertEqual(report["finding_count"], 1)
            self.assertEqual(report["findings"][0]["gap_seconds"], 900.0)

    def test_cli_check_text_and_audit(self) -> None:
        p1 = subprocess.run(
            [sys.executable, "-m", "agent_schedule_guard", "check-text", "--text", "I'll check back in 60 seconds."],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(p1.returncode, 1)
        data1 = json.loads(p1.stdout)
        self.assertTrue(data1["flagged"])
        self.assertEqual(data1["kind"], "phantom_timer")

        p2 = subprocess.run(
            [sys.executable, "-m", "agent_schedule_guard", "check-text", "--text", "All unit tests passed."],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(p2.returncode, 0)
        self.assertFalse(json.loads(p2.stdout)["flagged"])

    def test_install_uninstall_preserves_unrelated_hooks_all_harnesses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_ws = Path(tmp) / "project"
            fake_ws.mkdir(parents=True)

            # Seed unrelated user hooks in all three configs
            agy_hooks = fake_home / ".gemini" / "config" / "hooks.json"
            agy_hooks.parent.mkdir(parents=True)
            agy_hooks.write_text(json.dumps({"my-custom-hook": {"Stop": []}}), encoding="utf-8")

            cc_settings = fake_home / ".claude" / "settings.json"
            cc_settings.parent.mkdir(parents=True)
            cc_settings.write_text(
                json.dumps({"theme": "dark", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}}),
                encoding="utf-8",
            )

            codex_hooks = fake_home / ".codex" / "hooks.json"
            codex_hooks.parent.mkdir(parents=True)
            codex_hooks.write_text(
                json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo codex"}]}]}}),
                encoding="utf-8",
            )

            # 1. Antigravity plugin + global + workspace
            install_guard(harness="antigravity", mode="plugin", home_dir=fake_home)
            install_guard(harness="antigravity", mode="global", home_dir=fake_home)
            install_guard(harness="antigravity", mode="workspace", target=fake_ws, home_dir=fake_home)
            # 2. Claude Code global (twice to verify idempotency)
            install_guard(harness="claude-code", mode="global", home_dir=fake_home)
            install_guard(harness="claude-code", mode="global", home_dir=fake_home)
            # 3. Codex global
            install_guard(harness="codex", mode="global", home_dir=fake_home)

            st = get_install_status(home_dir=fake_home, target=fake_ws)
            self.assertTrue(st["antigravity_plugin"])
            self.assertTrue(st["antigravity_global"])
            self.assertTrue(st["workspace_antigravity"])
            self.assertTrue(st["claude_code_global"])
            self.assertTrue(st["codex_global"])

            # Verify Claude Code did not duplicate entries and kept existing hook
            cc_after = json.loads(cc_settings.read_text(encoding="utf-8"))
            self.assertEqual(cc_after["theme"], "dark")
            self.assertEqual(len(cc_after["hooks"]["Stop"]), 2)

            # Uninstall all and verify unrelated configs survive cleanly
            uninstall_guard(harness="antigravity", mode="plugin", home_dir=fake_home)
            uninstall_guard(harness="antigravity", mode="global", home_dir=fake_home)
            uninstall_guard(harness="antigravity", mode="workspace", target=fake_ws, home_dir=fake_home)
            uninstall_guard(harness="claude-code", mode="global", home_dir=fake_home)
            uninstall_guard(harness="codex", mode="global", home_dir=fake_home)

            self.assertEqual(json.loads(agy_hooks.read_text(encoding="utf-8")), {"my-custom-hook": {"Stop": []}})
            cc_cleaned = json.loads(cc_settings.read_text(encoding="utf-8"))
            self.assertEqual(len(cc_cleaned["hooks"]["Stop"]), 1)
            self.assertNotIn("PreToolUse", cc_cleaned["hooks"])

            codex_cleaned = json.loads(codex_hooks.read_text(encoding="utf-8"))
            self.assertEqual(len(codex_cleaned["hooks"]["Stop"]), 1)

            st_after = get_install_status(home_dir=fake_home, target=fake_ws)
            self.assertFalse(any(st_after.values()))


if __name__ == "__main__":
    unittest.main()
