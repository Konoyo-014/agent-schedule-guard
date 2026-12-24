#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Configuration and environment overrides for agent-schedule-guard."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
        return val if val >= minimum else default
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return default


def default_state_dir() -> Path:
    explicit = os.environ.get("ASG_STATE_DIR", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    plugin_data = os.environ.get("PLUGIN_DATA", "").strip()
    if plugin_data:
        return Path(plugin_data).expanduser() / "agent-schedule-guard"
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    if xdg_cache:
        return Path(xdg_cache).expanduser() / "agent-schedule-guard"
    return Path.home() / ".cache" / "agent-schedule-guard"


@dataclass(frozen=True)
class GuardConfig:
    lang: str = "auto"
    state_dir: Path = default_state_dir()
    tail_bytes: int = 262144
    chunk_bytes: int = 131072
    max_blocks_per_epoch: int = 2
    max_blocks_per_user_turn: int = 12
    max_forced_executions: int = 8
    max_executor_stall_chars: int = 700
    enable_unbacked_async_wait: bool = True
    enable_executor_stall: bool = True

    @classmethod
    def from_env(
        cls,
        *,
        lang: str | None = None,
        state_dir: Path | str | None = None,
    ) -> "GuardConfig":
        raw_lang = (lang or os.environ.get("ASG_LANG") or "auto").strip().lower()
        if raw_lang.startswith("zh"):
            resolved_lang = "zh"
        elif raw_lang.startswith("en"):
            resolved_lang = "en"
        else:
            resolved_lang = "auto"

        resolved_state = Path(state_dir).expanduser() if state_dir else default_state_dir()
        return cls(
            lang=resolved_lang,
            state_dir=resolved_state,
            tail_bytes=_env_int("ASG_TAIL_BYTES", 262144, minimum=4096),
            chunk_bytes=_env_int("ASG_CHUNK_BYTES", 131072, minimum=4096),
            max_blocks_per_epoch=_env_int("ASG_MAX_BLOCKS_PER_EPOCH", 2, minimum=1),
            max_blocks_per_user_turn=_env_int("ASG_MAX_BLOCKS_PER_USER_TURN", 12, minimum=1),
            max_forced_executions=_env_int("ASG_MAX_FORCED_EXECUTIONS", 8, minimum=1),
            max_executor_stall_chars=_env_int("ASG_MAX_EXECUTOR_STALL_CHARS", 700, minimum=100),
            enable_unbacked_async_wait=_env_bool("ASG_UNBACKED_WAIT_CHECK", True),
            enable_executor_stall=_env_bool("ASG_EXECUTOR_STALL_CHECK", True),
        )
