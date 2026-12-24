#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for multi-MB reverse transcript scan, cancelled timers, Plan-mode phase, and Stop hook."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from agent_schedule_guard.config import GuardConfig
from agent_schedule_guard.stop_hook import evaluate_stop
from agent_schedule_guard.transcript import (
    find_latest_user_input,
    inspect_antigravity_transcript,
    inspect_claude_code_transcript,
)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class TestTranscriptAndStopHook(unittest.TestCase):
    def test_large_transcript_reverse_scan_beyond_256kb(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = root / "transcript.jsonl"
            filler = "x" * 16000
            rows = [
                {"step": 100, "type": "USER_INPUT", "content": "Monitor remote training until done"},
                {
                    "step": 101,
                    "type": "SYSTEM_MESSAGE",
                    "content": "Plan mode is off: this turn runs on the execution model.",
                },
            ]
            # Add >400 KB of tool steps so USER_INPUT and Plan-mode transition sit well outside 256 KB tail.
            for idx in range(28):
                rows.append({"step": 102 + idx, "type": "RUN_COMMAND", "status": "DONE", "result": filler})
            rows.append(
                {
                    "step": 200,
                    "type": "PLANNER_RESPONSE",
                    "content": "60 秒后读取完整的 training_report.md 并核查进度。",
                }
            )
            _write_jsonl(tr, rows)
            self.assertGreater(tr.stat().st_size, 400_000)

            turn_key, user_text = find_latest_user_input(tr, harness="antigravity")
            self.assertEqual(turn_key, "100")
            self.assertIn("Monitor remote training", user_text)

            insp = inspect_antigravity_transcript(tr)
            self.assertEqual(insp.user_turn_key, "100")
            self.assertTrue(insp.is_executor_phase)
            self.assertFalse(insp.has_active_schedule)

            cfg = GuardConfig.from_env(state_dir=root / "state")
            out = evaluate_stop(
                {
                    "conversationId": "conv-large",
                    "transcriptPath": str(tr),
                    "fullyIdle": True,
                    "continuationActive": True,
                    "executionNum": 1,
                    "terminationReason": "NO_TOOL_CALL",
                },
                harness="antigravity",
                config=cfg,
            )
            self.assertEqual(out.get("decision"), "continue")
            self.assertIn("60 秒后读取", out.get("reason", ""))

    def test_cancelled_schedule_in_same_turn_not_counted_as_active(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = root / "transcript.jsonl"
            _write_jsonl(
                tr,
                [
                    {"step": 10, "type": "USER_INPUT", "content": "Keep watching CI"},
                    {
                        "step": 11,
                        "type": "SCHEDULE",
                        "tool": "schedule",
                        "status": "RUNNING",
                        "result": "Tool is running as a background task with task id: task-11",
                    },
                    {
                        "step": 12,
                        "type": "MANAGE_TASK",
                        "tool": "manage_task",
                        "status": "DONE",
                        "args": {"Action": "kill", "TaskId": "task-11"},
                        "result": 'Task "task-11" cancelled.',
                    },
                    {
                        "step": 13,
                        "type": "PLANNER_RESPONSE",
                        "content": "I'll check the CI logs again in 90 seconds.",
                    },
                ],
            )
            insp = inspect_antigravity_transcript(tr)
            self.assertFalse(insp.has_active_schedule)

            cfg = GuardConfig.from_env(state_dir=root / "state")
            out = evaluate_stop(
                {
                    "conversationId": "conv-cancel",
                    "transcriptPath": str(tr),
                    "fullyIdle": True,
                    "terminationReason": "NO_TOOL_CALL",
                },
                harness="antigravity",
                config=cfg,
            )
            self.assertEqual(out.get("decision"), "continue")

    def test_live_schedule_allows_turn_to_wait(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = root / "transcript.jsonl"
            _write_jsonl(
                tr,
                [
                    {"step": 10, "type": "USER_INPUT", "content": "Watch the build"},
                    {
                        "step": 11,
                        "type": "SCHEDULE",
                        "tool": "schedule",
                        "status": "RUNNING",
                        "result": "Tool is running as a background task with task id: task-11",
                    },
                    {
                        "step": 12,
                        "type": "PLANNER_RESPONSE",
                        "content": "I've set a 90-second timer and will check back in 90 seconds.",
                    },
                ],
            )
            cfg = GuardConfig.from_env(state_dir=root / "state")
            out = evaluate_stop(
                {
                    "conversationId": "conv-live",
                    "transcriptPath": str(tr),
                    "fullyIdle": True,
                    "terminationReason": "NO_TOOL_CALL",
                },
                harness="antigravity",
                config=cfg,
            )
            self.assertEqual(out, {})

    def test_consumed_previous_timer_does_not_mask_new_wakeup_epoch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = root / "transcript.jsonl"
            _write_jsonl(
                tr,
                [
                    {"step": 10, "type": "USER_INPUT", "content": "Poll job"},
                    {
                        "step": 11,
                        "type": "SCHEDULE",
                        "tool": "schedule",
                        "status": "DONE",
                        "result": "Tool is running as a background task with task id: task-11",
                    },
                    {
                        "step": 12,
                        "type": "SYSTEM_MESSAGE",
                        "content": "[Message] timestamp=2026-12-24T12:00:00Z sender=conv/task-11 Check status",
                    },
                    {
                        "step": 13,
                        "type": "PLANNER_RESPONSE",
                        "content": "120 秒后读取 probe_report.md。",
                    },
                ],
            )
            insp = inspect_antigravity_transcript(tr)
            self.assertFalse(insp.has_active_schedule)
            self.assertEqual(insp.epoch_key, "12")

            cfg = GuardConfig.from_env(state_dir=root / "state")
            out = evaluate_stop(
                {
                    "conversationId": "conv-epoch",
                    "transcriptPath": str(tr),
                    "fullyIdle": True,
                    "terminationReason": "NO_TOOL_CALL",
                },
                harness="antigravity",
                config=cfg,
            )
            self.assertEqual(out.get("decision"), "continue")

    def test_plan_mode_latest_transition_and_epoch_circuit_breaker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = root / "transcript.jsonl"
            _write_jsonl(
                tr,
                [
                    {"step": 1, "type": "USER_INPUT", "content": "Execute plan"},
                    {
                        "step": 2,
                        "type": "SYSTEM_MESSAGE",
                        "content": "Plan mode is off: this turn runs on the execution model.",
                    },
                    {
                        "step": 3,
                        "type": "SYSTEM_MESSAGE",
                        "content": "Plan mode is on: this turn runs on the planning model.",
                    },
                    {"step": 4, "type": "PLANNER_RESPONSE", "content": "The cluster job is still running."},
                ],
            )
            # Latest transition is Plan mode ON -> NOT executor phase -> no idle-progress block.
            insp = inspect_antigravity_transcript(tr)
            self.assertFalse(insp.is_executor_phase)

            cfg = GuardConfig.from_env(state_dir=root / "state")
            self.assertEqual(
                evaluate_stop(
                    {"conversationId": "c-plan", "transcriptPath": str(tr), "fullyIdle": True},
                    harness="antigravity",
                    config=cfg,
                ),
                {},
            )

            # Now test circuit breaker: max 2 blocks per epoch.
            _write_jsonl(
                tr,
                [
                    {"step": 1, "type": "USER_INPUT", "content": "Run"},
                    {"step": 2, "type": "PLANNER_RESPONSE", "content": "Will check back in 60 seconds."},
                ],
            )
            payload = {"conversationId": "c-cb", "transcriptPath": str(tr), "fullyIdle": True}
            self.assertEqual(evaluate_stop(payload, harness="antigravity", config=cfg).get("decision"), "continue")
            self.assertEqual(evaluate_stop(payload, harness="antigravity", config=cfg).get("decision"), "continue")
            # Third block in the same epoch must open the circuit and allow stop.
            self.assertEqual(evaluate_stop(payload, harness="antigravity", config=cfg), {})

    def test_claude_code_stop_hook_and_errored_wakeup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = root / "cc_transcript.jsonl"
            _write_jsonl(
                tr,
                [
                    {"type": "user", "uuid": "u-1", "message": {"role": "user", "content": "Poll the CI build"}},
                    {
                        "type": "assistant",
                        "message": {
                            "role": "assistant",
                            "content": [
                                {
                                    "type": "tool_use",
                                    "id": "toolu_01",
                                    "name": "ScheduleWakeup",
                                    "input": {"delaySeconds": 60},
                                }
                            ],
                        },
                    },
                    {
                        "type": "user",
                        "uuid": "u-toolres",
                        "message": {
                            "role": "user",
                            "content": [
                                {
                                    "type": "tool_result",
                                    "tool_use_id": "toolu_01",
                                    "is_error": True,
                                    "content": "InputValidationError: missing prompt",
                                }
                            ],
                        },
                    },
                    {
                        "type": "assistant",
                        "message": {
                            "role": "assistant",
                            "content": [{"type": "text", "text": "I'll check back in 60 seconds."}],
                        },
                    },
                ],
            )
            insp = inspect_claude_code_transcript(tr)
            self.assertEqual(insp.user_turn_key, "u-1")  # tool_result did NOT overwrite human turn key
            self.assertFalse(insp.has_active_schedule)  # failed tool_result invalidated ScheduleWakeup

            cfg = GuardConfig.from_env(state_dir=root / "state")
            out = evaluate_stop(
                {
                    "session_id": "cc-sess-1",
                    "transcript_path": str(tr),
                    "last_assistant_message": "I'll check back in 60 seconds.",
                    "stop_hook_active": False,
                },
                harness="claude-code",
                config=cfg,
            )
            self.assertEqual(out.get("decision"), "block")
            self.assertIn("ScheduleWakeup", out.get("reason", ""))


if __name__ == "__main__":
    unittest.main()
