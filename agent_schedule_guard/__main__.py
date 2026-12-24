#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Module entrypoint for `python3 -m agent_schedule_guard`."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
