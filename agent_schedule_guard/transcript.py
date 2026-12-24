#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reverse-chunked transcript inspection for Antigravity, Claude Code, and Codex CLI."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re

EXECUTOR_PHASE_RE = re.compile(r"Plan mode is off:\s*this turn runs on the execution model", re.IGNORECASE)
PLANNER_PHASE_RE = re.compile(r"Plan mode is on:\s*this turn runs on the planning model", re.IGNORECASE)
STOP_HOOK_SYS_RE = re.compile(r"Stop hook blocked termination:", re.IGNORECASE)
PRE_HOOK_SYS_RE = re.compile(
    r"The following system message was injected by a PreInvocation hook:",
    re.IGNORECASE,
)
BG_MESSAGE_SYS_RE = re.compile(r"\[Message\]\s+timestamp=", re.IGNORECASE)
TASK_ID_START_RE = re.compile(r"Tool is running as a background task with task id:\s*([^\s\"']+)")
TASK_ID_CANCEL_RE = re.compile(r'Task\s+"([^"]+)"\s+cancelled\.', re.IGNORECASE)
BG_SENDER_TASK_RE = re.compile(r"sender=[^\s/]+/(task-\d+)")
FAILED_STATUSES = {"ERROR", "FAILED", "DENIED", "CANCELED", "CANCELLED"}


@dataclass(frozen=True)
class TurnInspection:
    harness: str
    last_assistant_message: str = ""
    last_user_text: str = ""
    user_turn_key: str = "0"
    epoch_key: str = "0"
    has_active_schedule: bool = False
    has_active_background_task: bool = False
    is_executor_phase: bool = False
    last_step_idx: int | None = None
    last_timestamp: str = ""


def _read_tail_steps(transcript_path: Path, tail_bytes: int) -> list[dict]:
    if not transcript_path.is_file():
        return []
    size = transcript_path.stat().st_size
    if size <= 0:
        return []
    with transcript_path.open("rb") as fh:
        if size > tail_bytes:
            fh.seek(size - tail_bytes)
            fh.readline()
        raw = fh.read().decode("utf-8", errors="replace")
    steps: list[dict] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            steps.append(obj)
    return steps


def _extract_claude_text(content: object) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                txt = str(item.get("text") or "").strip()
                if txt:
                    parts.append(txt)
        return "\n".join(parts).strip()
    return ""


def _is_claude_human_user_record(obj: dict) -> tuple[bool, str]:
    rec_type = str(obj.get("type") or "").lower()
    msg = obj.get("message")
    if rec_type == "user" and isinstance(msg, dict):
        content = msg.get("content")
        if isinstance(content, str) and content.strip():
            return True, content.strip()
        if isinstance(content, list):
            text = _extract_claude_text(content)
            if text:
                return True, text
        return False, ""
    if str(obj.get("role") or "").lower() == "user":
        text = _extract_claude_text(obj.get("content"))
        if text:
            return True, text
    return False, ""


def find_latest_user_input(
    transcript_path: Path,
    *,
    harness: str = "antigravity",
    chunk_bytes: int = 131072,
    fallback_text: str = "",
) -> tuple[str, str]:
    """Locate the latest real user input by scanning backwards in bounded chunks."""
    if not transcript_path.is_file():
        return ("fallback" if fallback_text else "0"), fallback_text
    try:
        size = transcript_path.stat().st_size
        if size <= 0:
            return ("fallback" if fallback_text else "0"), fallback_text
        pos = size
        carry = b""
        with transcript_path.open("rb") as fh:
            while pos > 0:
                read_len = min(chunk_bytes, pos)
                pos -= read_len
                fh.seek(pos)
                buf = fh.read(read_len) + carry
                lines = buf.split(b"\n")
                if pos > 0:
                    carry = lines[0]
                    lines = lines[1:]
                else:
                    carry = b""

                line_end = pos + len(buf)
                for raw_line in reversed(lines):
                    line_start = line_end - len(raw_line)
                    line_end = line_start - 1
                    if not raw_line.strip():
                        continue
                    if harness == "antigravity":
                        if b'"USER_INPUT"' not in raw_line:
                            continue
                        try:
                            obj = json.loads(raw_line.decode("utf-8", errors="replace"))
                        except ValueError:
                            continue
                        if isinstance(obj, dict) and obj.get("type") == "USER_INPUT":
                            key = str(obj.get("step") or obj.get("timestamp") or f"off:{line_start}")
                            text = str(obj.get("content") or fallback_text)
                            return key, text
                    else:
                        if b'"user"' not in raw_line:
                            continue
                        try:
                            obj = json.loads(raw_line.decode("utf-8", errors="replace"))
                        except ValueError:
                            continue
                        if not isinstance(obj, dict):
                            continue
                        is_human, text = _is_claude_human_user_record(obj)
                        if is_human:
                            key = str(
                                obj.get("uuid")
                                or obj.get("timestamp")
                                or obj.get("step")
                                or f"off:{line_start}"
                            )
                            return key, text
    except OSError:
        pass
    return ("fallback" if fallback_text else "0"), fallback_text


def find_latest_plan_phase(transcript_path: Path, *, chunk_bytes: int = 131072) -> bool:
    """Resolve the latest Antigravity Plan mode is off/on marker across multi-MB transcripts."""
    if not transcript_path.is_file():
        return False
    try:
        size = transcript_path.stat().st_size
        if size <= 0:
            return False
        pos = size
        carry = b""
        with transcript_path.open("rb") as fh:
            while pos > 0:
                read_len = min(chunk_bytes, pos)
                pos -= read_len
                fh.seek(pos)
                buf = fh.read(read_len) + carry
                lines = buf.split(b"\n")
                if pos > 0:
                    carry = lines[0]
                    lines = lines[1:]
                else:
                    carry = b""
                for raw_line in reversed(lines):
                    if b"Plan mode is " not in raw_line:
                        continue
                    try:
                        obj = json.loads(raw_line.decode("utf-8", errors="replace"))
                    except ValueError:
                        continue
                    if not isinstance(obj, dict) or obj.get("type") != "SYSTEM_MESSAGE":
                        continue
                    msg = str(obj.get("content") or "")
                    if EXECUTOR_PHASE_RE.search(msg):
                        return True
                    if PLANNER_PHASE_RE.search(msg):
                        return False
    except OSError:
        pass
    return False


def _is_antigravity_schedule_step(step: dict) -> bool:
    stype = str(step.get("type") or "").upper()
    tool = str(step.get("tool") or "").lower()
    return stype == "SCHEDULE" or tool == "schedule"


def _is_antigravity_manage_task_step(step: dict) -> bool:
    stype = str(step.get("type") or "").upper()
    tool = str(step.get("tool") or "").lower()
    return stype == "MANAGE_TASK" or tool == "manage_task"


def _step_succeeded(step: dict) -> bool:
    status = str(step.get("status") or "").upper()
    if status in FAILED_STATUSES:
        return False
    if step.get("error"):
        return False
    return True


def inspect_antigravity_transcript(
    transcript_path: Path | None,
    *,
    fallback_user_input: str = "",
    tail_bytes: int = 262144,
    chunk_bytes: int = 131072,
) -> TurnInspection:
    if transcript_path is None or not transcript_path.is_file():
        return TurnInspection(
            harness="antigravity",
            last_user_text=fallback_user_input,
            user_turn_key="fallback" if fallback_user_input else "0",
            epoch_key="fallback" if fallback_user_input else "0",
        )

    steps = _read_tail_steps(transcript_path, tail_bytes)
    if not steps:
        key, text = find_latest_user_input(
            transcript_path,
            harness="antigravity",
            chunk_bytes=chunk_bytes,
            fallback_text=fallback_user_input,
        )
        return TurnInspection(
            harness="antigravity",
            last_user_text=text,
            user_turn_key=key,
            epoch_key=key,
        )

    last_user_idx = -1
    for i, step in enumerate(steps):
        if step.get("type") == "USER_INPUT":
            last_user_idx = i

    if last_user_idx >= 0:
        user_step = steps[last_user_idx]
        user_turn_key = str(user_step.get("step") or user_step.get("timestamp") or last_user_idx)
        last_user_text = str(user_step.get("content") or fallback_user_input)
        turn_steps = steps[last_user_idx + 1 :]
    else:
        user_turn_key, last_user_text = find_latest_user_input(
            transcript_path,
            harness="antigravity",
            chunk_bytes=chunk_bytes,
            fallback_text=fallback_user_input,
        )
        turn_steps = steps

    # Resolve epoch boundary: most recent USER_INPUT, background [Message], or Plan-mode transition.
    epoch_key = user_turn_key
    for i in range(len(turn_steps) - 1, -1, -1):
        step = turn_steps[i]
        if step.get("type") != "SYSTEM_MESSAGE":
            continue
        msg = str(step.get("content") or "")
        if STOP_HOOK_SYS_RE.search(msg) or PRE_HOOK_SYS_RE.search(msg):
            continue
        if (
            BG_MESSAGE_SYS_RE.search(msg)
            or EXECUTOR_PHASE_RE.search(msg)
            or PLANNER_PHASE_RE.search(msg)
        ):
            epoch_key = str(step.get("step") or step.get("timestamp") or f"sys:{i}")
            break

    # Resolve execution vs planning phase from the most recent Plan-mode transition.
    phase_found = False
    is_executor_phase = False
    for step in reversed(steps):
        if step.get("type") != "SYSTEM_MESSAGE":
            continue
        msg = str(step.get("content") or "")
        if EXECUTOR_PHASE_RE.search(msg):
            is_executor_phase = True
            phase_found = True
            break
        if PLANNER_PHASE_RE.search(msg):
            is_executor_phase = False
            phase_found = True
            break
    if not phase_found:
        is_executor_phase = find_latest_plan_phase(transcript_path, chunk_bytes=chunk_bytes)

    # Track schedules & background tasks within the current execution epoch only!
    # An older timer that ALREADY fired before a [Message] wakeup does not cover the new epoch.
    epoch_start_in_turn = 0
    for i in range(len(turn_steps) - 1, -1, -1):
        step = turn_steps[i]
        if step.get("type") == "SYSTEM_MESSAGE":
            msg = str(step.get("content") or "")
            if BG_MESSAGE_SYS_RE.search(msg):
                epoch_start_in_turn = i + 1
                break

    scheduled_ids: set[str] = set()
    anonymous_schedules = 0
    cancelled_ids: set[str] = set()
    bg_task_ids: set[str] = set()
    completed_bg_ids: set[str] = set()

    for step in turn_steps:
        stype = str(step.get("type") or "")
        res = str(step.get("result") or "")
        content = str(step.get("content") or "")

        if stype == "SYSTEM_MESSAGE" and BG_MESSAGE_SYS_RE.search(content):
            for match in BG_SENDER_TASK_RE.finditer(content):
                completed_bg_ids.add(match.group(1))

        if _is_antigravity_manage_task_step(step) and _step_succeeded(step):
            for match in TASK_ID_CANCEL_RE.finditer(res):
                cancelled_ids.add(match.group(1))
            args = step.get("args")
            if isinstance(args, dict) and str(args.get("Action") or "").lower() == "kill":
                tid = str(args.get("TaskId") or "").strip()
                if tid:
                    cancelled_ids.add(tid)

    for idx, step in enumerate(turn_steps):
        res = str(step.get("result") or "")
        if _is_antigravity_schedule_step(step) and _step_succeeded(step):
            # Only treat timers armed in the current epoch (or still RUNNING) as active.
            status = str(step.get("status") or "").upper()
            in_current_epoch = idx >= epoch_start_in_turn
            if in_current_epoch or status == "RUNNING":
                match = TASK_ID_START_RE.search(res)
                if match:
                    scheduled_ids.add(match.group(1))
                else:
                    anonymous_schedules += 1
        elif _step_succeeded(step):
            match = TASK_ID_START_RE.search(res)
            if match:
                bg_task_ids.add(match.group(1))

    active_schedules = scheduled_ids - cancelled_ids - completed_bg_ids
    has_active_schedule = bool(active_schedules) or (anonymous_schedules > 0 and not cancelled_ids)
    active_bg = bg_task_ids - cancelled_ids - completed_bg_ids - scheduled_ids
    has_active_background_task = bool(active_bg)

    last_assistant_message = ""
    last_step_idx: int | None = None
    last_timestamp = ""
    for step in reversed(turn_steps):
        if step.get("type") == "PLANNER_RESPONSE":
            txt = str(step.get("content") or "").strip()
            if txt:
                last_assistant_message = txt
                raw_step = step.get("step")
                last_step_idx = int(raw_step) if isinstance(raw_step, int) else None
                last_timestamp = str(step.get("timestamp") or "")
                break

    return TurnInspection(
        harness="antigravity",
        last_assistant_message=last_assistant_message,
        last_user_text=last_user_text,
        user_turn_key=user_turn_key,
        epoch_key=epoch_key,
        has_active_schedule=has_active_schedule,
        has_active_background_task=has_active_background_task,
        is_executor_phase=is_executor_phase,
        last_step_idx=last_step_idx,
        last_timestamp=last_timestamp,
    )


def inspect_claude_code_transcript(
    transcript_path: Path | None,
    *,
    last_assistant_message: str = "",
    tail_bytes: int = 262144,
    chunk_bytes: int = 131072,
) -> TurnInspection:
    if transcript_path is None or not transcript_path.is_file():
        return TurnInspection(
            harness="claude-code",
            last_assistant_message=last_assistant_message.strip(),
            user_turn_key="0",
            epoch_key="0",
        )

    steps = _read_tail_steps(transcript_path, tail_bytes)
    last_user_idx = -1
    last_user_text = ""
    user_turn_key = "0"
    for i, obj in enumerate(steps):
        is_human, text = _is_claude_human_user_record(obj)
        if is_human:
            last_user_idx = i
            last_user_text = text
            user_turn_key = str(obj.get("uuid") or obj.get("timestamp") or i)

    if last_user_idx >= 0:
        turn_steps = steps[last_user_idx + 1 :]
    else:
        user_turn_key, last_user_text = find_latest_user_input(
            transcript_path,
            harness="claude-code",
            chunk_bytes=chunk_bytes,
        )
        turn_steps = steps

    # Track ScheduleWakeup / CronCreate tool_use calls and verify tool_result wasn't an error or deleted.
    schedule_tool_ids: dict[str, str] = {}
    errored_tool_ids: set[str] = set()
    deleted_cron = False
    has_monitor_tool = False
    extracted_msg = ""

    for obj in turn_steps:
        rec_type = str(obj.get("type") or "").lower()
        msg = obj.get("message")
        content = msg.get("content") if isinstance(msg, dict) else obj.get("content")

        if rec_type == "assistant" or (isinstance(msg, dict) and msg.get("role") == "assistant"):
            txt = _extract_claude_text(content)
            if txt:
                extracted_msg = txt
            if isinstance(content, list):
                for item in content:
                    if not isinstance(item, dict) or item.get("type") != "tool_use":
                        continue
                    tname = str(item.get("name") or "")
                    tid = str(item.get("id") or "")
                    tinput = item.get("input") if isinstance(item.get("input"), dict) else {}
                    if tname in ("ScheduleWakeup", "schedule_wakeup"):
                        stop_flag = tinput.get("stop")
                        if stop_flag is not True and str(stop_flag).lower() != "true":
                            schedule_tool_ids[tid or f"wakeup:{len(schedule_tool_ids)}"] = tname
                    elif tname in ("CronCreate", "cron_create"):
                        schedule_tool_ids[tid or f"cron:{len(schedule_tool_ids)}"] = tname
                    elif tname in ("CronDelete", "cron_delete"):
                        deleted_cron = True
                    elif tname == "Monitor":
                        has_monitor_tool = True

        if rec_type == "user" or (isinstance(msg, dict) and msg.get("role") == "user"):
            if isinstance(content, list):
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "tool_result":
                        if item.get("is_error"):
                            errored_tool_ids.add(str(item.get("tool_use_id") or ""))

    active_ids = [
        tid
        for tid, tname in schedule_tool_ids.items()
        if tid not in errored_tool_ids and not (deleted_cron and tname in ("CronCreate", "cron_create"))
    ]
    final_msg = last_assistant_message.strip() or extracted_msg
    return TurnInspection(
        harness="claude-code",
        last_assistant_message=final_msg,
        last_user_text=last_user_text,
        user_turn_key=user_turn_key,
        epoch_key=user_turn_key,
        has_active_schedule=bool(active_ids),
        has_active_background_task=has_monitor_tool,
        is_executor_phase=False,
    )


def inspect_codex_transcript(
    transcript_path: Path | None,
    *,
    last_assistant_message: str = "",
    tail_bytes: int = 262144,
    chunk_bytes: int = 131072,
) -> TurnInspection:
    insp = inspect_claude_code_transcript(
        transcript_path,
        last_assistant_message=last_assistant_message,
        tail_bytes=tail_bytes,
        chunk_bytes=chunk_bytes,
    )
    return TurnInspection(
        harness="codex",
        last_assistant_message=insp.last_assistant_message,
        last_user_text=insp.last_user_text,
        user_turn_key=insp.user_turn_key,
        epoch_key=insp.epoch_key,
        has_active_schedule=insp.has_active_schedule,
        has_active_background_task=insp.has_active_background_task,
        is_executor_phase=False,
    )


def inspect_transcript(
    harness: str,
    transcript_path: Path | None,
    *,
    fallback_user_input: str = "",
    last_assistant_message: str = "",
    tail_bytes: int = 262144,
    chunk_bytes: int = 131072,
) -> TurnInspection:
    if harness == "antigravity":
        return inspect_antigravity_transcript(
            transcript_path,
            fallback_user_input=fallback_user_input,
            tail_bytes=tail_bytes,
            chunk_bytes=chunk_bytes,
        )
    if harness == "claude-code":
        return inspect_claude_code_transcript(
            transcript_path,
            last_assistant_message=last_assistant_message,
            tail_bytes=tail_bytes,
            chunk_bytes=chunk_bytes,
        )
    return inspect_codex_transcript(
        transcript_path,
        last_assistant_message=last_assistant_message,
        tail_bytes=tail_bytes,
        chunk_bytes=chunk_bytes,
    )
