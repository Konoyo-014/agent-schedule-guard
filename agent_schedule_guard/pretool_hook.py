#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Multi-harness PreToolUse hook engine for schedule / ScheduleWakeup / CronCreate."""

from __future__ import annotations

import json
import sys

from .config import GuardConfig
from .detectors import detect_text_language
from .schedule_validator import validate_schedule_args
from .state import StateStore

WATCHED_TOOLS = {"schedule", "ScheduleWakeup", "schedule_wakeup", "CronCreate", "cron_create"}


def _infer_pretool_harness(payload: dict, requested: str) -> str:
    if requested in ("antigravity", "claude-code", "codex"):
        return requested
    if "toolCall" in payload or "conversationId" in payload:
        return "antigravity"
    if "tool_name" in payload or "tool_input" in payload:
        return "claude-code"
    return "codex"


def _extract_tool_call(payload: dict) -> tuple[str, object]:
    tool_call = payload.get("toolCall") or payload.get("tool_call")
    if isinstance(tool_call, dict):
        return str(tool_call.get("name") or ""), tool_call.get("args")
    return str(payload.get("tool_name") or ""), payload.get("tool_input")


def evaluate_pretool(
    payload: dict,
    *,
    harness: str = "auto",
    config: GuardConfig | None = None,
) -> dict:
    cfg = config or GuardConfig.from_env()
    resolved_harness = _infer_pretool_harness(payload, harness)
    tool_name, tool_args = _extract_tool_call(payload)

    if tool_name not in WATCHED_TOOLS:
        return {"decision": "allow"} if resolved_harness == "antigravity" else {}

    hint_text = str(payload.get("lastUserInput") or "")
    if isinstance(tool_args, dict):
        hint_text += "\n" + str(tool_args.get("Prompt") or tool_args.get("prompt") or "")
    lang = detect_text_language(hint_text, preferred=cfg.lang)

    if not isinstance(tool_args, dict):
        reason = (
            f"{tool_name} 参数必须为 JSON 对象。"
            if lang == "zh"
            else f"{tool_name} arguments must be a JSON object."
        )
        return _deny_response(resolved_harness, reason)

    res = validate_schedule_args(tool_name, tool_args, lang=lang)
    if not res.ok:
        return _deny_response(resolved_harness, res.reason)
    return {"decision": "allow"} if resolved_harness == "antigravity" else {}


def _deny_response(harness: str, reason: str) -> dict:
    if harness == "antigravity":
        return {"decision": "deny", "reason": reason}
    if harness == "claude-code":
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    return {"decision": "block", "reason": reason}


def run_pretool_hook_stdio(
    *,
    harness: str = "auto",
    lang: str | None = None,
    state_dir: str | None = None,
) -> int:
    cfg = GuardConfig.from_env(lang=lang, state_dir=state_dir)
    store = StateStore(cfg)
    raw = sys.stdin.read()
    if not raw.strip():
        print(json.dumps({"decision": "allow"} if harness == "antigravity" else {}))
        return 0
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            print("{}")
            return 0
        out = evaluate_pretool(payload, harness=harness, config=cfg)
        print(json.dumps(out, ensure_ascii=False))
    except Exception as exc:
        store.log_error(f"pretool_hook exception: {exc}")
        print(json.dumps({"decision": "allow"} if harness == "antigravity" else {}))
    return 0
