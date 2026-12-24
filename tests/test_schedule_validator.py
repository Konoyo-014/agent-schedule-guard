#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for PreToolUse schedule validators across Antigravity and Claude Code."""

from __future__ import annotations

import unittest

from agent_schedule_guard.pretool_hook import evaluate_pretool
from agent_schedule_guard.schedule_validator import validate_cron_expression, validate_schedule_args


class TestScheduleValidator(unittest.TestCase):
    def test_valid_antigravity_one_shot_and_cron(self) -> None:
        r1 = validate_schedule_args(
            "schedule",
            {"DurationSeconds": 90, "TimerCondition": "never", "Prompt": "Check report.md"},
            lang="en",
        )
        self.assertTrue(r1.ok)

        r2 = validate_schedule_args(
            "schedule",
            {
                "DurationSeconds": 120,
                "TimerCondition": "11111111-2222-4333-8444-555555555555/task-42",
                "Prompt": "Check copy status",
            },
            lang="en",
        )
        self.assertTrue(r2.ok)

        r3 = validate_schedule_args(
            "schedule",
            {"CronExpression": "*/15 9-18 * JAN-DEC MON-FRI", "MaxIterations": 24, "Prompt": "Poll job"},
            lang="en",
        )
        self.assertTrue(r3.ok)

    def test_invalid_antigravity_schedule_cases(self) -> None:
        bad_cases = [
            {"DurationSeconds": 60},  # missing Prompt
            {"Prompt": "hi"},  # missing DurationSeconds and CronExpression
            {"Prompt": "hi", "DurationSeconds": 60, "CronExpression": "*/5 * * * *"},  # both
            {"Prompt": "hi", "DurationSeconds": 0},  # non-positive
            {"Prompt": "hi", "DurationSeconds": 90000},  # > 86400
            {"Prompt": "hi", "DurationSeconds": 60, "MaxIterations": 3},  # cron-only field
            {"Prompt": "hi", "DurationSeconds": 60, "TimerCondition": "task-123"},  # bare task id
            {"Prompt": "hi", "DurationSeconds": 60, "TimerCondition": "bad-condition"},
            {"Prompt": "hi", "CronExpression": "CRON_TZ=UTC */5 * * * *"},  # CRON_TZ forbidden
            {"Prompt": "hi", "CronExpression": "* * * *"},  # 4 fields
            {"Prompt": "hi", "CronExpression": "61 * * * *"},  # out of range minute
            {"Prompt": "hi", "CronExpression": "*/5 * * * *", "TimerCondition": "never"},
            {"Prompt": "hi", "CronExpression": "*/5 * * * *", "MaxIterations": 0},
        ]
        for args in bad_cases:
            with self.subTest(args=args):
                res = validate_schedule_args("schedule", args, lang="en")
                self.assertFalse(res.ok, f"Expected failure for {args}")
                self.assertTrue(len(res.reason) > 0)

    def test_claude_code_schedule_wakeup_and_cron_create(self) -> None:
        self.assertTrue(
            validate_schedule_args("ScheduleWakeup", {"delaySeconds": 120, "prompt": "Check CI"}).ok
        )
        self.assertTrue(validate_schedule_args("ScheduleWakeup", {"stop": True}).ok)
        # Missing prompt when stop is not set (Claude Code Issue #88260)
        res_no_prompt = validate_schedule_args("ScheduleWakeup", {"delaySeconds": 120}, lang="en")
        self.assertFalse(res_no_prompt.ok)
        self.assertEqual(res_no_prompt.field, "prompt")

        res_bad_delay = validate_schedule_args("ScheduleWakeup", {"delaySeconds": 0, "prompt": "Check"}, lang="zh")
        self.assertFalse(res_bad_delay.ok)
        self.assertIn("delaySeconds", res_bad_delay.reason)

        self.assertTrue(
            validate_schedule_args("CronCreate", {"cron": "*/10 * * * *", "prompt": "Poll tests"}).ok
        )
        self.assertFalse(
            validate_schedule_args("CronCreate", {"cron": "TZ=UTC */10 * * * *", "prompt": "Poll"}).ok
        )

    def test_cron_edge_cases(self) -> None:
        self.assertTrue(validate_cron_expression("0,30 */2 1-15 * 0,7").ok)
        self.assertFalse(validate_cron_expression("15-5 * * * *").ok)
        self.assertFalse(validate_cron_expression("*/0 * * * *").ok)

    def test_pretool_hook_harness_envelopes(self) -> None:
        agy_deny = evaluate_pretool(
            {
                "conversationId": "c1",
                "toolCall": {
                    "name": "schedule",
                    "args": {"Prompt": "x", "DurationSeconds": 60, "TimerCondition": "task-9"},
                },
            },
            harness="antigravity",
        )
        self.assertEqual(agy_deny.get("decision"), "deny")

        agy_allow = evaluate_pretool(
            {
                "conversationId": "c1",
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "ls"},
                },
            },
            harness="antigravity",
        )
        self.assertEqual(agy_allow, {"decision": "allow"})

        cc_deny = evaluate_pretool(
            {
                "session_id": "s1",
                "tool_name": "ScheduleWakeup",
                "tool_input": {"delaySeconds": 90},
            },
            harness="claude-code",
        )
        self.assertEqual(cc_deny["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
