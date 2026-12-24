#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone Stop hook entrypoint (zero pip install required)."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_schedule_guard.stop_hook import run_stop_hook_stdio


def main() -> int:
    parser = argparse.ArgumentParser(description="agent-schedule-guard Stop hook")
    parser.add_argument("--harness", choices=("auto", "antigravity", "claude-code", "codex"), default="auto")
    parser.add_argument("--lang", choices=("auto", "en", "zh"), default=None)
    parser.add_argument("--state-dir", default=None)
    args = parser.parse_args()
    return run_stop_hook_stdio(harness=args.harness, lang=args.lang, state_dir=args.state_dir)


if __name__ == "__main__":
    raise SystemExit(main())
