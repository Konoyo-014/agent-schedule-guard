#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent-schedule-guard: Stop AI coding agents from stalling on phantom timers and bad schedule calls."""

from __future__ import annotations

from .audit import AuditFinding, audit_transcript
from .config import GuardConfig
from .detectors import Detection, detect_executor_idle_stall, detect_phantom_timer
from .pretool_hook import evaluate_pretool
from .schedule_validator import ValidationResult, validate_schedule_args
from .stop_hook import evaluate_stop
from .transcript import TurnInspection, find_latest_user_input, inspect_transcript

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "AuditFinding",
    "Detection",
    "GuardConfig",
    "TurnInspection",
    "ValidationResult",
    "audit_transcript",
    "detect_executor_idle_stall",
    "detect_phantom_timer",
    "evaluate_pretool",
    "evaluate_stop",
    "find_latest_user_input",
    "inspect_transcript",
    "validate_schedule_args",
]
