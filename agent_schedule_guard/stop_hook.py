#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Multi-harness Stop hook engine for Antigravity, Claude Code, and Codex CLI."""

from __future__ import annotations

import json
from pathlib import Path
import sys

from .config import GuardConfig
from .detectors import (
    Detection,
    detect_executor_idle_stall,
    detect_phantom_timer,
    detect_text_language,
)
from .state import StateStore
from .transcript import inspect_transcript


def infer_harness(payload: dict, requested: str = "auto") -> str:
    if requested in ("antigravity", "claude-code", "codex"):
        return requested
    if "conversationId" in payload or "fullyIdle" in payload or "terminationReason" in payload:
        return "antigravity"
    if "stop_hook_active" in payload or "session_id" in payload:
        return "claude-code"
    return "codex"


def _schedule_tool_hint(harness: str, lang: str) -> str:
    if harness == "claude-code":
        if lang == "zh":
            return (
                '请立即调用 ScheduleWakeup(delaySeconds=..., prompt="...") '
                '或 CronCreate(cron="...", prompt="...") 创建真实的定时唤醒；'
                "或者立刻执行下一步检查，不要在空口承诺等待后直接停止。"
            )
        return (
            'Call ScheduleWakeup(delaySeconds=..., prompt="...") or '
            'CronCreate(cron="...", prompt="...") now to arm a real wakeup, '
            "or run the next check immediately instead of stopping idle."
        )
    if harness == "codex":
        if lang == "zh":
            return "当前没有真实的定时唤醒器在运行。请立刻执行下一步检查，或用真实外部定时/后台任务接续，不要空口等待后直接停止。"
        return (
            "No real wakeup timer is armed. Run the next check immediately or hand off to a real "
            "background/scheduled trigger instead of stopping idle."
        )
    if lang == "zh":
        return (
            '请立即调用 schedule 工具（例如 schedule(DurationSeconds=90, TimerCondition="never", '
            'Prompt="...") 或 5 字段 CronExpression），不要在未创建定时器的情况下空口承诺等待。'
        )
    return (
        'Call the schedule tool right now (e.g. schedule(DurationSeconds=90, '
        'TimerCondition="never", Prompt="...") or a 5-field CronExpression) '
        "before ending your turn, or run the next check immediately."
    )


def format_block_reason(detection: Detection, *, harness: str, lang: str) -> str:
    tool_hint = _schedule_tool_hint(harness, lang)
    if detection.kind == "phantom_timer":
        if lang == "zh":
            return (
                f"检测到本轮未创建有效的定时唤醒器，但回复包含定时等待或倒计时承诺：“{detection.snippet}”。"
                f"直接结束回合会导致会话永久空闲、不会自动唤醒。{tool_hint}"
            )
        return (
            f'Phantom timer detected: your reply promises a timed follow-up or passive wait '
            f'("{detection.snippet}") while no active timer is armed. Ending this turn now will '
            f"leave the session permanently idle. {tool_hint}"
        )
    if detection.kind == "unbacked_async_wait":
        if lang == "zh":
            return (
                f"检测到当前会话已完全空闲且没有活跃定时器，但回复仍在等待远端或后台工作：“{detection.snippet}”。"
                f"直接结束回合不会收到后续回调。{tool_hint}"
            )
        return (
            f'Unbacked async wait detected: the session is fully idle with no active timer or '
            f'background task, yet your reply says "{detection.snippet}". Nothing will wake this '
            f"session once the turn ends. {tool_hint}"
        )
    if lang == "zh":
        return (
            f"执行阶段在没有任何活跃后台任务或定时器的情况下输出进展后停止（“{detection.snippet}”）。"
            f"请继续推进下一步、调用 schedule 设置唤醒，或明确给出完成结论/需要用户拍板的问题。"
        )
    return (
        f'Execution-phase idle stall detected ("{detection.snippet}") with no active background '
        f"task or timer to wake the session. Continue executing, arm a timer, or report a concrete "
        f"completion/blocker."
    )


def _block_response(harness: str, reason: str) -> dict:
    if harness == "antigravity":
        return {"decision": "continue", "reason": reason}
    return {"decision": "block", "reason": reason}


def evaluate_stop(
    payload: dict,
    *,
    harness: str = "auto",
    config: GuardConfig | None = None,
) -> dict:
    """Evaluate a Stop hook payload and return the harness-specific JSON response."""
    cfg = config or GuardConfig.from_env()
    resolved_harness = infer_harness(payload, harness)
    store = StateStore(cfg)

    if resolved_harness == "antigravity":
        term = str(payload.get("terminationReason") or "")
        if term and term != "NO_TOOL_CALL":
            return {}
        if not bool(payload.get("fullyIdle", True)):
            return {}
        execution_num = int(payload.get("executionNum") or 0)
        session_id = str(payload.get("conversationId") or "unknown")
        raw_transcript = str(payload.get("transcriptPath") or "")
        fallback_user = str(payload.get("lastUserInput") or "")
        last_msg_override = ""
    else:
        execution_num = 1 if bool(payload.get("stop_hook_active")) else 0
        session_id = str(payload.get("session_id") or payload.get("conversation_id") or "unknown")
        raw_transcript = str(payload.get("transcript_path") or payload.get("transcriptPath") or "")
        fallback_user = str(payload.get("last_user_input") or "")
        last_msg_override = str(
            payload.get("last_assistant_message") or payload.get("message") or ""
        )

    transcript_path = Path(raw_transcript) if raw_transcript else None
    inspection = inspect_transcript(
        resolved_harness,
        transcript_path,
        fallback_user_input=fallback_user,
        last_assistant_message=last_msg_override,
        tail_bytes=cfg.tail_bytes,
        chunk_bytes=cfg.chunk_bytes,
    )

    msg = inspection.last_assistant_message.strip()
    if not msg:
        return {}

    detection: Detection | None = None
    if not inspection.has_active_schedule:
        detection = detect_phantom_timer(
            msg,
            enable_unbacked_async_wait=cfg.enable_unbacked_async_wait
            and not inspection.has_active_background_task,
        )

    if detection is None and cfg.enable_executor_stall:
        detection = detect_executor_idle_stall(
            msg,
            is_executor_phase=inspection.is_executor_phase,
            has_active_schedule=inspection.has_active_schedule,
            has_active_background_task=inspection.has_active_background_task,
            last_user_text=inspection.last_user_text,
            max_chars=cfg.max_executor_stall_chars,
        )

    if detection is None:
        return {}

    allowed, state, epoch_state_key, turn_state_key = store.can_block(
        harness=resolved_harness,
        session_id=session_id,
        user_turn_key=inspection.user_turn_key,
        epoch_key=inspection.epoch_key,
        execution_num=execution_num,
    )
    if not allowed:
        return {}

    saved = store.record_block(state, epoch_state_key, turn_state_key)
    if not saved and bool(payload.get("stop_hook_active")):
        # Fail open if state persistence failed during an active Claude Code retry loop.
        return {}

    lang = detect_text_language(msg + "\n" + inspection.last_user_text, preferred=cfg.lang)
    reason = format_block_reason(detection, harness=resolved_harness, lang=lang)
    return _block_response(resolved_harness, reason)


def run_stop_hook_stdio(
    *,
    harness: str = "auto",
    lang: str | None = None,
    state_dir: str | None = None,
) -> int:
    cfg = GuardConfig.from_env(lang=lang, state_dir=state_dir)
    store = StateStore(cfg)
    raw = sys.stdin.read()
    if not raw.strip():
        print("{}")
        return 0
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            print("{}")
            return 0
        out = evaluate_stop(payload, harness=harness, config=cfg)
        print(json.dumps(out, ensure_ascii=False))
    except Exception as exc:  # fail open so a hook error never breaks the host session
        store.log_error(f"stop_hook exception: {exc}")
        print("{}")
    return 0
