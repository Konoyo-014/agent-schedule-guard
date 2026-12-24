#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline forensic auditor for Antigravity and Claude Code JSONL transcripts."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import json
from pathlib import Path

from .config import GuardConfig
from .detectors import detect_executor_idle_stall, detect_phantom_timer
from .transcript import (
    BG_MESSAGE_SYS_RE,
    BG_SENDER_TASK_RE,
    EXECUTOR_PHASE_RE,
    PLANNER_PHASE_RE,
    TASK_ID_CANCEL_RE,
    TASK_ID_START_RE,
    _extract_claude_text,
    _is_antigravity_manage_task_step,
    _is_antigravity_schedule_step,
    _is_claude_human_user_record,
    _step_succeeded,
)


@dataclass(frozen=True)
class AuditFinding:
    step: int
    timestamp: str
    kind: str
    snippet: str
    is_executor_phase: bool
    gap_seconds: float | None
    next_event_type: str
    excerpt: str

    def to_dict(self) -> dict:
        return asdict(self)


def _parse_iso_ts(raw: str) -> datetime | None:
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _detect_format(transcript_path: Path) -> str:
    with transcript_path.open("r", encoding="utf-8", errors="replace") as fh:
        for _ in range(40):
            line = fh.readline()
            if not line:
                break
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            t = str(obj.get("type") or "")
            if t in ("USER_INPUT", "PLANNER_RESPONSE", "SYSTEM_MESSAGE", "SCHEDULE", "RUN_COMMAND"):
                return "antigravity"
            if t in ("user", "assistant") and isinstance(obj.get("message"), dict):
                return "claude-code"
    return "antigravity"


def _audit_antigravity(transcript_path: Path, cfg: GuardConfig) -> tuple[int, list[AuditFinding]]:
    records: list[dict] = []
    with transcript_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                records.append(obj)

    findings: list[AuditFinding] = []
    is_executor = False
    last_user_text = ""
    scheduled_ids: set[str] = set()
    anonymous_schedules = 0
    bg_ids: set[str] = set()
    cancelled_ids: set[str] = set()
    completed_ids: set[str] = set()

    for idx, step in enumerate(records):
        stype = str(step.get("type") or "")
        content = str(step.get("content") or "")
        res = str(step.get("result") or "")

        if stype == "USER_INPUT":
            last_user_text = content
            scheduled_ids.clear()
            anonymous_schedules = 0
            bg_ids.clear()
            cancelled_ids.clear()
            completed_ids.clear()
            continue

        if stype == "SYSTEM_MESSAGE":
            if EXECUTOR_PHASE_RE.search(content):
                is_executor = True
            elif PLANNER_PHASE_RE.search(content):
                is_executor = False
            if BG_MESSAGE_SYS_RE.search(content):
                for m in BG_SENDER_TASK_RE.finditer(content):
                    completed_ids.add(m.group(1))
                # Wakeup starts a new execution epoch for one-shot schedules.
                scheduled_ids = {tid for tid in scheduled_ids if tid not in completed_ids}
                anonymous_schedules = 0
            continue

        if _is_antigravity_manage_task_step(step) and _step_succeeded(step):
            for m in TASK_ID_CANCEL_RE.finditer(res):
                cancelled_ids.add(m.group(1))
            args = step.get("args")
            if isinstance(args, dict) and str(args.get("Action") or "").lower() == "kill":
                tid = str(args.get("TaskId") or "").strip()
                if tid:
                    cancelled_ids.add(tid)
            continue

        if _is_antigravity_schedule_step(step) and _step_succeeded(step):
            m = TASK_ID_START_RE.search(res)
            if m:
                scheduled_ids.add(m.group(1))
            else:
                anonymous_schedules += 1
            continue

        if stype != "PLANNER_RESPONSE":
            if _step_succeeded(step):
                m = TASK_ID_START_RE.search(res)
                if m:
                    bg_ids.add(m.group(1))
            continue

        # Check whether this PLANNER_RESPONSE ended the turn (next step is USER_INPUT, SYSTEM_MESSAGE, or EOF).
        next_step = records[idx + 1] if idx + 1 < len(records) else None
        next_type = str(next_step.get("type") or "EOF") if next_step else "EOF"
        turn_ended = next_step is None or next_type in ("USER_INPUT", "SYSTEM_MESSAGE")
        if not turn_ended:
            continue

        text = content.strip()
        if not text:
            continue

        has_sched = bool(scheduled_ids - cancelled_ids - completed_ids) or (
            anonymous_schedules > 0 and not cancelled_ids
        )
        has_bg = bool(bg_ids - cancelled_ids - completed_ids - scheduled_ids)

        hit = None
        if not has_sched:
            hit = detect_phantom_timer(
                text,
                enable_unbacked_async_wait=cfg.enable_unbacked_async_wait and not has_bg,
            )
        if hit is None and cfg.enable_executor_stall:
            hit = detect_executor_idle_stall(
                text,
                is_executor_phase=is_executor,
                has_active_schedule=has_sched,
                has_active_background_task=has_bg,
                last_user_text=last_user_text,
                max_chars=cfg.max_executor_stall_chars,
            )
        if hit is None:
            continue

        ts = str(step.get("timestamp") or "")
        gap_s: float | None = None
        if next_step is not None:
            t1 = _parse_iso_ts(ts)
            t2 = _parse_iso_ts(str(next_step.get("timestamp") or ""))
            if t1 and t2:
                gap_s = round((t2 - t1).total_seconds(), 1)

        step_num = step.get("step") if isinstance(step.get("step"), int) else idx
        excerpt = " ".join(text.split())[:160]
        findings.append(
            AuditFinding(
                step=step_num,
                timestamp=ts,
                kind=hit.kind,
                snippet=hit.snippet,
                is_executor_phase=is_executor,
                gap_seconds=gap_s,
                next_event_type=next_type,
                excerpt=excerpt,
            )
        )

    return len(records), findings


def _audit_claude_code(transcript_path: Path, cfg: GuardConfig) -> tuple[int, list[AuditFinding]]:
    records: list[dict] = []
    with transcript_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                records.append(obj)

    findings: list[AuditFinding] = []
    sched_ids: dict[str, str] = {}
    errored_ids: set[str] = set()
    deleted_cron = False
    has_monitor = False

    for idx, obj in enumerate(records):
        is_human, _ = _is_claude_human_user_record(obj)
        if is_human:
            sched_ids.clear()
            errored_ids.clear()
            deleted_cron = False
            has_monitor = False
            continue

        rec_type = str(obj.get("type") or "").lower()
        msg = obj.get("message")
        content = msg.get("content") if isinstance(msg, dict) else obj.get("content")

        if rec_type == "user" and isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "tool_result" and item.get("is_error"):
                    errored_ids.add(str(item.get("tool_use_id") or ""))
            continue

        if rec_type != "assistant":
            continue

        has_tool_use = False
        if isinstance(content, list):
            for item in content:
                if not isinstance(item, dict) or item.get("type") != "tool_use":
                    continue
                has_tool_use = True
                tname = str(item.get("name") or "")
                tid = str(item.get("id") or "")
                tinput = item.get("input") if isinstance(item.get("input"), dict) else {}
                if tname in ("ScheduleWakeup", "schedule_wakeup"):
                    if tinput.get("stop") is not True and str(tinput.get("stop")).lower() != "true":
                        sched_ids[tid or f"w:{idx}"] = tname
                elif tname in ("CronCreate", "cron_create"):
                    sched_ids[tid or f"c:{idx}"] = tname
                elif tname in ("CronDelete", "cron_delete"):
                    deleted_cron = True
                elif tname == "Monitor":
                    has_monitor = True

        if has_tool_use:
            continue

        text = _extract_claude_text(content)
        if not text:
            continue

        active_sched = [
            tid
            for tid, tname in sched_ids.items()
            if tid not in errored_ids and not (deleted_cron and tname in ("CronCreate", "cron_create"))
        ]
        if active_sched:
            continue

        hit = detect_phantom_timer(
            text,
            enable_unbacked_async_wait=cfg.enable_unbacked_async_wait and not has_monitor,
        )
        if hit is None:
            continue

        ts = str(obj.get("timestamp") or "")
        next_obj = records[idx + 1] if idx + 1 < len(records) else None
        next_type = str(next_obj.get("type") or "EOF") if next_obj else "EOF"
        gap_s: float | None = None
        if next_obj is not None:
            t1 = _parse_iso_ts(ts)
            t2 = _parse_iso_ts(str(next_obj.get("timestamp") or ""))
            if t1 and t2:
                gap_s = round((t2 - t1).total_seconds(), 1)

        findings.append(
            AuditFinding(
                step=idx,
                timestamp=ts,
                kind=hit.kind,
                snippet=hit.snippet,
                is_executor_phase=False,
                gap_seconds=gap_s,
                next_event_type=next_type,
                excerpt=" ".join(text.split())[:160],
            )
        )

    return len(records), findings


def audit_transcript(
    transcript_path: Path,
    *,
    harness: str = "auto",
    config: GuardConfig | None = None,
) -> dict:
    cfg = config or GuardConfig.from_env()
    fmt = _detect_format(transcript_path) if harness == "auto" else harness
    if fmt == "claude-code":
        total, findings = _audit_claude_code(transcript_path, cfg)
    else:
        total, findings = _audit_antigravity(transcript_path, cfg)
    return {
        "transcript": str(transcript_path),
        "format": fmt,
        "total_records": total,
        "finding_count": len(findings),
        "findings": [f.to_dict() for f in findings],
    }
