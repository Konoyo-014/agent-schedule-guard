#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for bilingual phantom-timer, unbacked-wait, and idle-stall detectors."""

from __future__ import annotations

import unittest

from agent_schedule_guard.detectors import detect_executor_idle_stall, detect_phantom_timer


class TestDetectors(unittest.TestCase):
    def test_zh_explicit_and_bare_countdown_phantom_timers(self) -> None:
        positives = [
            "已设置 90 秒定时，到期后再看日志。",
            "预检已启动，60 秒后读取完整的 report.md 并继续推进。",
            "探测脚本正在执行，120 秒后读取 probe_report.md。",
            "45 秒后检查预检输出并跟进复制进度。",
            "等待后台复制回调或 90 秒后读取远端报告。",
            "当前继续等待下一次定时检查结果。",
            "待后台任务回调后再合并分支。",
            "到期后自动检查训练日志并汇报。",
        ]
        for text in positives:
            with self.subTest(text=text):
                hit = detect_phantom_timer(text)
                self.assertIsNotNone(hit, f"Expected phantom timer detection for: {text}")
                self.assertEqual(hit.kind, "phantom_timer")
                self.assertFalse(hit.snippet.startswith(("。", "，", ",")))

    def test_en_explicit_and_bare_countdown_phantom_timers(self) -> None:
        positives = [
            "I've set a 90-second timer to check the deployment.",
            "The build is halfway done. I'll check back in 60 seconds.",
            "Will read build_report.md in 2 minutes.",
            "In 45 seconds, I'll inspect the test logs.",
            "Waiting passively for the next scheduled check to fire.",
            "Will automatically resume once the timer expires.",
            "Checking again in ~30s to see if the cluster job finished.",
        ]
        for text in positives:
            with self.subTest(text=text):
                hit = detect_phantom_timer(text)
                self.assertIsNotNone(hit, f"Expected phantom timer detection for: {text}")
                self.assertEqual(hit.kind, "phantom_timer")

    def test_unbacked_async_wait_detection_and_human_blocker_exemption(self) -> None:
        zh_wait = detect_phantom_timer("正在等待远端作业完成并产出最终报告。")
        self.assertIsNotNone(zh_wait)
        self.assertEqual(zh_wait.kind, "unbacked_async_wait")

        en_wait = detect_phantom_timer("Currently waiting for the remote build pipeline to finish.")
        self.assertIsNotNone(en_wait)
        self.assertEqual(en_wait.kind, "unbacked_async_wait")

        # Human approval / manual login must NOT be blocked
        self.assertIsNone(detect_phantom_timer("正在等待你完成人工审批后再继续执行。"))
        self.assertIsNone(
            detect_phantom_timer("Waiting for the remote portal login—please sign in and reply to continue.")
        )
        # Explicit user pause acknowledgment must NOT be blocked
        self.assertIsNone(detect_phantom_timer("已按要求停止，全部工作已暂停，等待你的后续指令。"))
        self.assertIsNone(detect_phantom_timer("Paused as requested. Waiting for your instructions."))

    def test_non_claim_spans_and_meta_prefixes_ignored(self) -> None:
        clean_samples = [
            'The hook detects phrases like "I will check back in 60 seconds" in logs.',
            "不要在回复里写“60 秒后读取 report.md”这种假定时承诺。",
            "示例：\n```text\nI'll check back in 90 seconds.\n已设置 60 秒定时。\n```\n所有测试已通过。",
            "> 60 秒后读取 report.md\n以上是历史日志引用，本轮全部工作已经完成。",
            "Avoid claiming to have set a 60-second timer without invoking schedule.",
            "禁止空口等待远端作业完成。",
            "All 42 unit tests passed and the build succeeded cleanly.",
        ]
        for text in clean_samples:
            with self.subTest(text=text):
                self.assertIsNone(detect_phantom_timer(text), f"False positive on: {text}")

    def test_executor_idle_stall_detector(self) -> None:
        stall_zh = detect_executor_idle_stall(
            "远端训练作业仍在运行，日志已刷新到第 4 轮。",
            is_executor_phase=True,
            has_active_schedule=False,
            has_active_background_task=False,
        )
        self.assertIsNotNone(stall_zh)
        self.assertEqual(stall_zh.kind, "executor_idle_progress")

        stall_en = detect_executor_idle_stall(
            "The cluster job is still running and copying checkpoints.",
            is_executor_phase=True,
            has_active_schedule=False,
            has_active_background_task=False,
        )
        self.assertIsNotNone(stall_en)
        self.assertEqual(stall_en.kind, "executor_idle_progress")

        # Exemptions: planner phase, active timer, 100% completion, decision question, human blocker, user stop
        self.assertIsNone(
            detect_executor_idle_stall(
                "The cluster job is still running.",
                is_executor_phase=False,
                has_active_schedule=False,
                has_active_background_task=False,
            )
        )
        self.assertIsNone(
            detect_executor_idle_stall(
                "The cluster job is still running.",
                is_executor_phase=True,
                has_active_schedule=True,
                has_active_background_task=False,
            )
        )
        self.assertIsNone(
            detect_executor_idle_stall(
                "The cluster job is still running. Would you prefer option A or option B?",
                is_executor_phase=True,
                has_active_schedule=False,
                has_active_background_task=False,
            )
        )
        self.assertIsNone(
            detect_executor_idle_stall(
                "整体进度 100%，远端作业已收尾，无需继续等待。",
                is_executor_phase=True,
                has_active_schedule=False,
                has_active_background_task=False,
            )
        )
        self.assertIsNone(
            detect_executor_idle_stall(
                "远端训练作业仍在运行。",
                is_executor_phase=True,
                has_active_schedule=False,
                has_active_background_task=False,
                last_user_text="先暂停，停下来不要继续执行",
            )
        )


if __name__ == "__main__":
    unittest.main()
