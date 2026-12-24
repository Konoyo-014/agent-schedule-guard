#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Convenience wrapper for `agent-schedule-guard uninstall`."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_schedule_guard.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["uninstall", *sys.argv[1:]]))
