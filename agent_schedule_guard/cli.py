#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Command-line interface for agent-schedule-guard."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .audit import audit_transcript
from .config import GuardConfig
from .detectors import detect_executor_idle_stall, detect_phantom_timer
from .installer import get_install_status, install_guard, uninstall_guard
from .pretool_hook import run_pretool_hook_stdio
from .stop_hook import run_stop_hook_stdio


def _cmd_check_text(args: argparse.Namespace) -> int:
    text = args.text if args.text is not None else sys.stdin.read()
    hit = detect_phantom_timer(
        text,
        enable_unbacked_async_wait=not args.no_async_wait,
    )
    if hit is None and args.executor_phase:
        hit = detect_executor_idle_stall(
            text,
            is_executor_phase=True,
            has_active_schedule=False,
            has_active_background_task=False,
        )
    result = {
        "flagged": hit is not None,
        "kind": hit.kind if hit else None,
        "snippet": hit.snippet if hit else None,
        "detail": hit.detail if hit else None,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if hit is not None else 0


def _cmd_audit(args: argparse.Namespace) -> int:
    path = Path(args.transcript).expanduser()
    if not path.is_file():
        print(f"Error: transcript not found: {path}", file=sys.stderr)
        return 2
    cfg = GuardConfig.from_env(lang=args.lang)
    report = audit_transcript(path, harness=args.harness, config=cfg)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"Transcript: {report['transcript']} "
            f"(format={report['format']}, records={report['total_records']}, "
            f"findings={report['finding_count']})"
        )
        for item in report["findings"]:
            gap = f", gap={item['gap_seconds']}s -> {item['next_event_type']}" if item["gap_seconds"] is not None else ""
            print(
                f"  - step {item['step']} [{item['kind']}] "
                f"({item['timestamp']}{gap}): {item['snippet']}"
            )
    return 0


def _cmd_install(args: argparse.Namespace) -> int:
    target = Path(args.target).expanduser().resolve() if args.target else None
    res = install_guard(
        harness=args.harness,
        mode=args.mode,
        target=target,
        lang=args.lang,
        python_cmd=args.python,
        include_pretool=not args.no_pretool,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def _cmd_uninstall(args: argparse.Namespace) -> int:
    target = Path(args.target).expanduser().resolve() if args.target else None
    res = uninstall_guard(
        harness=args.harness,
        mode=args.mode,
        target=target,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    target = Path(args.target).expanduser().resolve() if args.target else None
    res = get_install_status(target=target)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-schedule-guard",
        description="Stop AI coding agents from stalling on phantom timers and invalid schedule calls.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_stop = sub.add_parser("stop-hook", help="Run Stop hook reading JSON from stdin.")
    p_stop.add_argument("--harness", choices=("auto", "antigravity", "claude-code", "codex"), default="auto")
    p_stop.add_argument("--lang", choices=("auto", "en", "zh"), default=None)
    p_stop.add_argument("--state-dir", default=None)

    p_pre = sub.add_parser("pretool-hook", help="Run PreToolUse schedule validator reading JSON from stdin.")
    p_pre.add_argument("--harness", choices=("auto", "antigravity", "claude-code", "codex"), default="auto")
    p_pre.add_argument("--lang", choices=("auto", "en", "zh"), default=None)
    p_pre.add_argument("--state-dir", default=None)

    p_audit = sub.add_parser("audit", help="Scan a JSONL transcript for phantom timers and idle stalls.")
    p_audit.add_argument("transcript", help="Path to transcript.jsonl")
    p_audit.add_argument("--harness", choices=("auto", "antigravity", "claude-code"), default="auto")
    p_audit.add_argument("--lang", choices=("auto", "en", "zh"), default="auto")
    p_audit.add_argument("--json", action="store_true", help="Emit JSON output")

    p_chk = sub.add_parser("check-text", help="Test a single reply snippet against the detectors.")
    p_chk.add_argument("--text", default=None, help="Reply text (reads stdin if omitted)")
    p_chk.add_argument("--executor-phase", action="store_true", help="Also run execution-phase idle stall check")
    p_chk.add_argument("--no-async-wait", action="store_true", help="Disable unbacked async wait check")

    p_inst = sub.add_parser("install", help="Install hooks/plugin for Antigravity, Claude Code, or Codex CLI.")
    p_inst.add_argument("--harness", choices=("antigravity", "claude-code", "codex"), default="antigravity")
    p_inst.add_argument("--mode", choices=("plugin", "global", "workspace"), default=None)
    p_inst.add_argument("--target", default=None, help="Workspace directory (required for --mode workspace)")
    p_inst.add_argument("--lang", choices=("auto", "en", "zh"), default="auto")
    p_inst.add_argument("--python", default=None, help="Python executable for hook commands")
    p_inst.add_argument("--no-pretool", action="store_true", help="Install Stop hook only")
    p_inst.add_argument("--dry-run", action="store_true", help="Print planned actions without writing files")

    p_un = sub.add_parser("uninstall", help="Remove installed hooks/plugin cleanly.")
    p_un.add_argument("--harness", choices=("antigravity", "claude-code", "codex"), default="antigravity")
    p_un.add_argument("--mode", choices=("plugin", "global", "workspace"), default=None)
    p_un.add_argument("--target", default=None)
    p_un.add_argument("--dry-run", action="store_true")

    p_st = sub.add_parser("status", help="Inspect installation status across harnesses.")
    p_st.add_argument("--target", default=None, help="Optional workspace directory to check")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "stop-hook":
        return run_stop_hook_stdio(harness=args.harness, lang=args.lang, state_dir=args.state_dir)
    if args.command == "pretool-hook":
        return run_pretool_hook_stdio(harness=args.harness, lang=args.lang, state_dir=args.state_dir)
    if args.command == "audit":
        return _cmd_audit(args)
    if args.command == "check-text":
        return _cmd_check_text(args)
    if args.command == "install":
        return _cmd_install(args)
    if args.command == "uninstall":
        return _cmd_uninstall(args)
    if args.command == "status":
        return _cmd_status(args)
    return 2
