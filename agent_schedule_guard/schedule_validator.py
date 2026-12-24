#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PreToolUse validators for Antigravity schedule and Claude Code ScheduleWakeup/CronCreate."""

from __future__ import annotations

from dataclasses import dataclass
import re

CRON_FIELD_LIMITS = (
    ("minute", "分钟", 0, 59, {}),
    ("hour", "小时", 0, 23, {}),
    ("day-of-month", "日期", 1, 31, {}),
    (
        "month",
        "月份",
        1,
        12,
        {
            "JAN": 1,
            "FEB": 2,
            "MAR": 3,
            "APR": 4,
            "MAY": 5,
            "JUN": 6,
            "JUL": 7,
            "AUG": 8,
            "SEP": 9,
            "OCT": 10,
            "NOV": 11,
            "DEC": 12,
        },
    ),
    (
        "day-of-week",
        "星期",
        0,
        7,
        {
            "SUN": 0,
            "MON": 1,
            "TUE": 2,
            "WED": 3,
            "THU": 4,
            "FRI": 5,
            "SAT": 6,
        },
    ),
)

SENDER_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?:/task-\d+)?$"
)
BARE_TASK_RE = re.compile(r"^task-\d+$")

ANTIGRAVITY_HINT = {
    "zh": (
        '标准格式：周期巡检用 schedule(CronExpression="*/15 * * * *", MaxIterations=24, Prompt="...")；'
        '单次等待用 schedule(DurationSeconds=120, TimerCondition="never", Prompt="...")。'
    ),
    "en": (
        'Standard usage: recurring check schedule(CronExpression="*/15 * * * *", MaxIterations=24, Prompt="..."); '
        'one-shot timer schedule(DurationSeconds=120, TimerCondition="never", Prompt="...").'
    ),
}

CLAUDE_WAKEUP_HINT = {
    "zh": '标准格式：ScheduleWakeup(delaySeconds=120, prompt="...")，或者结束循环时传入 stop=true。',
    "en": 'Standard usage: ScheduleWakeup(delaySeconds=120, prompt="..."), or stop=true to end the loop.',
}

CLAUDE_CRON_HINT = {
    "zh": '标准格式：CronCreate(cron="*/10 * * * *", prompt="...")，使用标准 5 字段 cron 表达式。',
    "en": 'Standard usage: CronCreate(cron="*/10 * * * *", prompt="...") with a standard 5-field cron expression.',
}


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    reason: str = ""
    field: str = ""


def _parse_positive_int(val: object) -> int | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val if val >= 1 else None
    if isinstance(val, float):
        if val >= 1 and val.is_integer():
            return int(val)
        return None
    if isinstance(val, str) and val.strip().isdigit():
        num = int(val.strip())
        return num if num >= 1 else None
    return None


def _parse_cron_atom(token: str, lo: int, hi: int, names: dict[str, int]) -> int | None:
    up = token.upper()
    if up in names:
        return names[up]
    if not token.isdigit():
        return None
    num = int(token)
    return num if lo <= num <= hi else None


def _validate_cron_field(field: str, lo: int, hi: int, names: dict[str, int]) -> bool:
    if not field:
        return False
    for part in field.split(","):
        if not part:
            return False
        if "/" in part:
            pieces = part.split("/")
            if len(pieces) != 2:
                return False
            base, step_str = pieces
            if not step_str.isdigit() or int(step_str) < 1:
                return False
        else:
            base = part
        if base == "*":
            continue
        if "-" in base:
            bounds = base.split("-")
            if len(bounds) != 2:
                return False
            start = _parse_cron_atom(bounds[0], lo, hi, names)
            end = _parse_cron_atom(bounds[1], lo, hi, names)
            if start is None or end is None or start > end:
                return False
        elif _parse_cron_atom(base, lo, hi, names) is None:
            return False
    return True


def validate_cron_expression(expr: str, lang: str = "en", hint: str | None = None) -> ValidationResult:
    text = expr.strip()
    effective_hint = hint if hint is not None else ANTIGRAVITY_HINT["zh" if lang == "zh" else "en"]
    if not text:
        msg = (
            f"CronExpression 不可为空。{effective_hint}"
            if lang == "zh"
            else f"Cron expression cannot be empty. {effective_hint}"
        )
        return ValidationResult(ok=False, reason=msg, field="CronExpression")

    if re.search(r"(?:^|\s)(?:CRON_TZ|TZ)=", text):
        msg = (
            f"Cron 表达式禁止包含 CRON_TZ= 或 TZ= 前缀，请直接填写标准 5 字段表达式。{effective_hint}"
            if lang == "zh"
            else f"Cron expression must not include CRON_TZ= or TZ= prefixes; provide 5 fields. {effective_hint}"
        )
        return ValidationResult(ok=False, reason=msg, field="CronExpression")

    fields = text.split()
    if len(fields) != 5:
        msg = (
            f"Cron 表达式必须为标准 5 字段（当前为 {len(fields)} 个字段）。{effective_hint}"
            if lang == "zh"
            else f"Cron expression must have exactly 5 fields (got {len(fields)}). {effective_hint}"
        )
        return ValidationResult(ok=False, reason=msg, field="CronExpression")

    for raw_field, (en_label, zh_label, lo, hi, names) in zip(fields, CRON_FIELD_LIMITS):
        if not _validate_cron_field(raw_field, lo, hi, names):
            msg = (
                f"Cron 表达式的{zh_label}字段无效：{raw_field}（允许范围 {lo}-{hi}）。{effective_hint}"
                if lang == "zh"
                else f"Invalid {en_label} field in cron expression: {raw_field} (expected {lo}-{hi}). {effective_hint}"
            )
            return ValidationResult(ok=False, reason=msg, field=en_label)
    return ValidationResult(ok=True)


def validate_antigravity_schedule(args: dict, lang: str = "en") -> ValidationResult:
    hint = ANTIGRAVITY_HINT["zh" if lang == "zh" else "en"]
    prompt = str(args.get("Prompt") or "").strip()
    if not prompt:
        msg = f"schedule 调用缺少非空 Prompt 参数。{hint}" if lang == "zh" else f"schedule requires a non-empty Prompt. {hint}"
        return ValidationResult(ok=False, reason=msg, field="Prompt")

    has_duration = args.get("DurationSeconds") is not None and str(args.get("DurationSeconds")).strip() != ""
    has_cron = args.get("CronExpression") is not None and str(args.get("CronExpression")).strip() != ""

    if has_duration and has_cron:
        msg = (
            f"DurationSeconds 与 CronExpression 互斥，禁止同时传入。{hint}"
            if lang == "zh"
            else f"DurationSeconds and CronExpression are mutually exclusive. {hint}"
        )
        return ValidationResult(ok=False, reason=msg, field="DurationSeconds")
    if not has_duration and not has_cron:
        msg = (
            f"必须传入 DurationSeconds 或 CronExpression 二者之一。{hint}"
            if lang == "zh"
            else f"Provide exactly one of DurationSeconds or CronExpression. {hint}"
        )
        return ValidationResult(ok=False, reason=msg, field="DurationSeconds")

    if has_duration:
        dur = _parse_positive_int(args.get("DurationSeconds"))
        if dur is None or dur > 86400:
            msg = (
                f"DurationSeconds 必须为 1 至 86400 之间的正整数（当前值：{args.get('DurationSeconds')!r}）。{hint}"
                if lang == "zh"
                else f"DurationSeconds must be an integer between 1 and 86400 (got {args.get('DurationSeconds')!r}). {hint}"
            )
            return ValidationResult(ok=False, reason=msg, field="DurationSeconds")
        cron_only = [k for k in ("IsDaemon", "ExactTiming", "MaxIterations") if args.get(k) is not None]
        if cron_only:
            joined = ", ".join(cron_only)
            msg = (
                f"单次定时器 DurationSeconds 不可附带仅限 cron 的参数：{joined}。{hint}"
                if lang == "zh"
                else f"One-shot DurationSeconds cannot include cron-only arguments: {joined}. {hint}"
            )
            return ValidationResult(ok=False, reason=msg, field=cron_only[0])
        cond_raw = args.get("TimerCondition")
        if cond_raw is not None:
            cond = str(cond_raw).strip()
            if cond and cond not in ("never", "any"):
                if BARE_TASK_RE.match(cond):
                    msg = (
                        f'TimerCondition 不可只写 {cond}，请填写完整 <conversationId>/{cond} 或改用 TimerCondition="never"。{hint}'
                        if lang == "zh"
                        else f'TimerCondition cannot be bare {cond}; use <conversationId>/{cond} or TimerCondition="never". {hint}'
                    )
                    return ValidationResult(ok=False, reason=msg, field="TimerCondition")
                if not SENDER_ID_RE.match(cond):
                    msg = (
                        f'TimerCondition 取值无效：{cond!r}（仅允许 "never"、"any"、<uuid> 或 <uuid>/task-<n>）。{hint}'
                        if lang == "zh"
                        else f'Invalid TimerCondition {cond!r} (expected "never", "any", <uuid>, or <uuid>/task-<n>). {hint}'
                    )
                    return ValidationResult(ok=False, reason=msg, field="TimerCondition")
        return ValidationResult(ok=True)

    cron_res = validate_cron_expression(str(args.get("CronExpression") or ""), lang=lang, hint=hint)
    if not cron_res.ok:
        return cron_res
    if args.get("TimerCondition") is not None and str(args.get("TimerCondition")).strip() != "":
        msg = (
            f"CronExpression 模式禁止传入 TimerCondition。{hint}"
            if lang == "zh"
            else f"CronExpression mode must not include TimerCondition. {hint}"
        )
        return ValidationResult(ok=False, reason=msg, field="TimerCondition")
    if args.get("MaxIterations") is not None and _parse_positive_int(args.get("MaxIterations")) is None:
        msg = (
            f"MaxIterations 必须为正整数（当前值：{args.get('MaxIterations')!r}）。{hint}"
            if lang == "zh"
            else f"MaxIterations must be a positive integer (got {args.get('MaxIterations')!r}). {hint}"
        )
        return ValidationResult(ok=False, reason=msg, field="MaxIterations")
    for bkey in ("IsDaemon", "ExactTiming"):
        bval = args.get(bkey)
        if bval is not None and not isinstance(bval, bool):
            if str(bval).strip().lower() not in ("true", "false"):
                msg = (
                    f"{bkey} 必须为布尔值（当前值：{bval!r}）。{hint}"
                    if lang == "zh"
                    else f"{bkey} must be a boolean (got {bval!r}). {hint}"
                )
                return ValidationResult(ok=False, reason=msg, field=bkey)
    return ValidationResult(ok=True)


def validate_claude_schedule_wakeup(args: dict, lang: str = "en") -> ValidationResult:
    hint = CLAUDE_WAKEUP_HINT["zh" if lang == "zh" else "en"]
    stop_flag = args.get("stop")
    if stop_flag is True or str(stop_flag).strip().lower() == "true":
        return ValidationResult(ok=True)

    prompt = str(args.get("prompt") or args.get("Prompt") or "").strip()
    if not prompt:
        msg = (
            f"ScheduleWakeup 在未设置 stop=true 时必须提供非空 prompt。{hint}"
            if lang == "zh"
            else f"ScheduleWakeup requires a non-empty prompt unless stop=true. {hint}"
        )
        return ValidationResult(ok=False, reason=msg, field="prompt")

    delay_raw = args.get("delaySeconds")
    if delay_raw is None:
        delay_raw = args.get("delay_seconds")
    delay = _parse_positive_int(delay_raw)
    if delay is None or delay > 86400:
        msg = (
            f"ScheduleWakeup 的 delaySeconds 必须为 1 至 86400 之间的正整数（当前值：{delay_raw!r}）。{hint}"
            if lang == "zh"
            else f"ScheduleWakeup delaySeconds must be an integer between 1 and 86400 (got {delay_raw!r}). {hint}"
        )
        return ValidationResult(ok=False, reason=msg, field="delaySeconds")
    return ValidationResult(ok=True)


def validate_claude_cron_create(args: dict, lang: str = "en") -> ValidationResult:
    hint = CLAUDE_CRON_HINT["zh" if lang == "zh" else "en"]
    prompt = str(args.get("prompt") or args.get("Prompt") or "").strip()
    if not prompt:
        msg = f"CronCreate 缺少非空 prompt 参数。{hint}" if lang == "zh" else f"CronCreate requires a non-empty prompt. {hint}"
        return ValidationResult(ok=False, reason=msg, field="prompt")

    cron_expr = str(
        args.get("cron")
        or args.get("cronExpression")
        or args.get("CronExpression")
        or args.get("schedule")
        or ""
    )
    return validate_cron_expression(cron_expr, lang=lang, hint=hint)


def validate_schedule_args(tool_name: str, args: dict, lang: str = "en") -> ValidationResult:
    """Dispatch schedule parameter validation by tool name."""
    norm = tool_name.strip()
    if norm == "schedule":
        return validate_antigravity_schedule(args, lang=lang)
    if norm in ("ScheduleWakeup", "schedule_wakeup"):
        return validate_claude_schedule_wakeup(args, lang=lang)
    if norm in ("CronCreate", "cron_create"):
        return validate_claude_cron_create(args, lang=lang)
    return ValidationResult(ok=True)
