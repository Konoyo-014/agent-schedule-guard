#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Atomic epoch and user-turn circuit-breaker state store."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from .config import GuardConfig


class StateStore:
    def __init__(self, config: GuardConfig) -> None:
        self.config = config
        self.state_dir = config.state_dir
        self.state_file = self.state_dir / "state.json"
        self.error_log = self.state_dir / "errors.log"

    def log_error(self, message: str) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            with self.error_log.open("a", encoding="utf-8") as fh:
                fh.write(f"[{ts}] {message}\n")
        except OSError:
            pass

    def load(self) -> dict[str, int]:
        if not self.state_file.is_file():
            return {}
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return {}
            return {str(k): int(v) for k, v in raw.items() if isinstance(v, (int, float))}
        except (OSError, ValueError, TypeError):
            return {}

    def save(self, state: dict[str, int]) -> bool:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            if len(state) > 500:
                keys = list(state.keys())[-300:]
                state = {k: state[k] for k in keys}
            tmp_path = self.state_dir / "state.json.tmp"
            tmp_path.write_text(
                json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            tmp_path.replace(self.state_file)
            return True
        except OSError as exc:
            self.log_error(f"save_state failed: {exc}")
            return False

    def can_block(
        self,
        *,
        harness: str,
        session_id: str,
        user_turn_key: str,
        epoch_key: str,
        execution_num: int = 0,
    ) -> tuple[bool, dict[str, int], str, str]:
        state = self.load()
        epoch_state_key = f"asg:{harness}:{session_id}:ep:{epoch_key}"
        turn_state_key = f"asg:{harness}:{session_id}:turn:{user_turn_key}"

        if execution_num >= self.config.max_forced_executions:
            return False, state, epoch_state_key, turn_state_key
        if state.get(epoch_state_key, 0) >= self.config.max_blocks_per_epoch:
            return False, state, epoch_state_key, turn_state_key
        if state.get(turn_state_key, 0) >= self.config.max_blocks_per_user_turn:
            return False, state, epoch_state_key, turn_state_key
        return True, state, epoch_state_key, turn_state_key

    def record_block(
        self,
        state: dict[str, int],
        epoch_state_key: str,
        turn_state_key: str,
    ) -> bool:
        state[epoch_state_key] = state.get(epoch_state_key, 0) + 1
        state[turn_state_key] = state.get(turn_state_key, 0) + 1
        return self.save(state)
