#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-platform installer/uninstaller for Antigravity, Claude Code, and Codex CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil

PLUGIN_NAME = "agent-schedule-guard"
HOOKS_DIR_NAME = f"{PLUGIN_NAME}-hooks"
ASG_ANTIGRAVITY_KEYS = ("asg-stop-guard", "asg-schedule-pretool-guard")
ASG_MARKER = "agent-schedule-guard"


def package_root() -> Path:
    return Path(__file__).resolve().parent.parent


def default_python_cmd() -> str:
    return "python" if os.name == "nt" else "python3"


def quote_if_needed(path_str: str) -> str:
    if any(ch in path_str for ch in (" ", "\t", "(", ")")):
        return f'"{path_str}"'
    return path_str


def _load_json_dict(path: Path) -> dict:
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return raw


def _write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _ignore_pycache(_directory: str, names: list[str]) -> set[str]:
    return {n for n in names if n == "__pycache__" or n.endswith((".pyc", ".pyo")) or n == ".DS_Store"}


def _copy_runtime_tree(src_root: Path, dest_dir: Path, *, include_plugin_files: bool) -> None:
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    shutil.copytree(
        src_root / "agent_schedule_guard",
        dest_dir / "agent_schedule_guard",
        ignore=_ignore_pycache,
    )
    shutil.copytree(src_root / "hooks", dest_dir / "hooks", ignore=_ignore_pycache)

    if include_plugin_files:
        for fname in ("plugin.json", "LICENSE"):
            src = src_root / fname
            if src.is_file():
                shutil.copy2(src, dest_dir / fname)
        for dname in ("assets", "rules", "skills"):
            src = src_root / dname
            if src.is_dir():
                shutil.copytree(src, dest_dir / dname, ignore=_ignore_pycache)


def build_antigravity_hooks_json(
    *,
    python_cmd: str,
    lang: str,
    hooks_prefix: str | None,
    include_pretool: bool = True,
) -> dict:
    def cmd_for(script: str) -> str:
        rel = f"hooks/{script}" if hooks_prefix is None else quote_if_needed(f"{hooks_prefix}/{script}")
        return f"{python_cmd} {rel} --harness antigravity --lang {lang}"

    data: dict = {}
    if include_pretool:
        data["asg-schedule-pretool-guard"] = {
            "PreToolUse": [
                {
                    "matcher": "schedule",
                    "hooks": [
                        {
                            "type": "command",
                            "command": cmd_for("schedule_pretool_guard.py"),
                            "timeout": 5,
                        }
                    ],
                }
            ]
        }
    data["asg-stop-guard"] = {
        "Stop": [
            {
                "type": "command",
                "command": cmd_for("stop_guard.py"),
                "timeout": 15,
            }
        ]
    }
    return data


def _is_asg_hook_entry(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    cmd = str(entry.get("command") or "")
    if ASG_MARKER in cmd:
        return True
    nested = entry.get("hooks")
    if isinstance(nested, list):
        return any(
            isinstance(h, dict) and ASG_MARKER in str(h.get("command") or "") for h in nested
        )
    return False


def _merge_hooks_list(existing: object, new_entry: dict) -> list:
    items = list(existing) if isinstance(existing, list) else []
    cleaned = [item for item in items if not _is_asg_hook_entry(item)]
    cleaned.append(new_entry)
    return cleaned


def _remove_asg_from_hooks_list(existing: object) -> list:
    if not isinstance(existing, list):
        return []
    return [item for item in existing if not _is_asg_hook_entry(item)]


def install_guard(
    *,
    harness: str = "antigravity",
    mode: str | None = None,
    target: Path | None = None,
    home_dir: Path | None = None,
    lang: str = "auto",
    python_cmd: str | None = None,
    include_pretool: bool = True,
    dry_run: bool = False,
) -> dict:
    src_root = package_root()
    home = home_dir or Path.home()
    py = python_cmd or default_python_cmd()
    resolved_mode = mode or ("plugin" if harness == "antigravity" else "global")

    if resolved_mode == "workspace" and target is None:
        raise ValueError("--target is required when --mode workspace is selected.")

    actions: list[str] = []

    if harness == "antigravity":
        if resolved_mode == "plugin":
            dest_dir = (target / ".agents" / "plugins" / PLUGIN_NAME) if target else (
                home / ".gemini" / "config" / "plugins" / PLUGIN_NAME
            )
            hooks_cfg = build_antigravity_hooks_json(
                python_cmd=py,
                lang=lang,
                hooks_prefix=None,
                include_pretool=include_pretool,
            )
            actions.append(f"Install native Antigravity plugin into {dest_dir}")
            if not dry_run:
                _copy_runtime_tree(src_root, dest_dir, include_plugin_files=True)
                _write_json_atomic(dest_dir / "hooks.json", hooks_cfg)
            return {"ok": True, "harness": harness, "mode": resolved_mode, "dest": str(dest_dir), "actions": actions}

        base_dir = (target / ".agents") if resolved_mode == "workspace" else (home / ".gemini" / "config")
        runtime_dir = base_dir / HOOKS_DIR_NAME
        hooks_path = base_dir / "hooks.json"
        hooks_cfg = build_antigravity_hooks_json(
            python_cmd=py,
            lang=lang,
            hooks_prefix=str(runtime_dir / "hooks"),
            include_pretool=include_pretool,
        )
        actions.append(f"Copy runtime to {runtime_dir}")
        actions.append(f"Merge keys {list(hooks_cfg.keys())} into {hooks_path}")
        if not dry_run:
            _copy_runtime_tree(src_root, runtime_dir, include_plugin_files=False)
            existing = _load_json_dict(hooks_path)
            for k in ASG_ANTIGRAVITY_KEYS:
                existing.pop(k, None)
            existing.update(hooks_cfg)
            _write_json_atomic(hooks_path, existing)
        return {"ok": True, "harness": harness, "mode": resolved_mode, "dest": str(hooks_path), "actions": actions}

    if harness == "claude-code":
        base_dir = (target / ".claude") if resolved_mode == "workspace" else (home / ".claude")
        runtime_dir = base_dir / HOOKS_DIR_NAME
        settings_path = base_dir / "settings.json"
        stop_cmd = f"{py} {quote_if_needed(str(runtime_dir / 'hooks' / 'stop_guard.py'))} --harness claude-code --lang {lang}"
        pre_cmd = f"{py} {quote_if_needed(str(runtime_dir / 'hooks' / 'schedule_pretool_guard.py'))} --harness claude-code --lang {lang}"

        actions.append(f"Copy runtime to {runtime_dir}")
        actions.append(f"Merge Stop/PreToolUse hooks into {settings_path}")
        if not dry_run:
            _copy_runtime_tree(src_root, runtime_dir, include_plugin_files=False)
            settings = _load_json_dict(settings_path)
            hooks_obj = settings.get("hooks")
            if not isinstance(hooks_obj, dict):
                hooks_obj = {}
            hooks_obj["Stop"] = _merge_hooks_list(
                hooks_obj.get("Stop"),
                {"hooks": [{"type": "command", "command": stop_cmd, "timeout": 15}]},
            )
            if include_pretool:
                hooks_obj["PreToolUse"] = _merge_hooks_list(
                    hooks_obj.get("PreToolUse"),
                    {
                        "matcher": "ScheduleWakeup|CronCreate",
                        "hooks": [{"type": "command", "command": pre_cmd, "timeout": 5}],
                    },
                )
            else:
                cleaned = _remove_asg_from_hooks_list(hooks_obj.get("PreToolUse"))
                if cleaned:
                    hooks_obj["PreToolUse"] = cleaned
                else:
                    hooks_obj.pop("PreToolUse", None)
            settings["hooks"] = hooks_obj
            _write_json_atomic(settings_path, settings)
        return {"ok": True, "harness": harness, "mode": resolved_mode, "dest": str(settings_path), "actions": actions}

    if harness == "codex":
        base_dir = (target / ".codex") if resolved_mode == "workspace" else (home / ".codex")
        runtime_dir = base_dir / HOOKS_DIR_NAME
        hooks_path = base_dir / "hooks.json"
        stop_cmd = f"{py} {quote_if_needed(str(runtime_dir / 'hooks' / 'stop_guard.py'))} --harness codex --lang {lang}"

        actions.append(f"Copy runtime to {runtime_dir}")
        actions.append(f"Merge Stop hook into {hooks_path}")
        if not dry_run:
            _copy_runtime_tree(src_root, runtime_dir, include_plugin_files=False)
            cfg = _load_json_dict(hooks_path)
            hooks_obj = cfg.get("hooks")
            if not isinstance(hooks_obj, dict):
                hooks_obj = {}
            hooks_obj["Stop"] = _merge_hooks_list(
                hooks_obj.get("Stop"),
                {"hooks": [{"type": "command", "command": stop_cmd, "timeout": 15}]},
            )
            cfg["hooks"] = hooks_obj
            _write_json_atomic(hooks_path, cfg)
        return {"ok": True, "harness": harness, "mode": resolved_mode, "dest": str(hooks_path), "actions": actions}

    raise ValueError(f"Unsupported harness: {harness}")


def uninstall_guard(
    *,
    harness: str = "antigravity",
    mode: str | None = None,
    target: Path | None = None,
    home_dir: Path | None = None,
    dry_run: bool = False,
) -> dict:
    home = home_dir or Path.home()
    resolved_mode = mode or ("plugin" if harness == "antigravity" else "global")
    if resolved_mode == "workspace" and target is None:
        raise ValueError("--target is required when --mode workspace is selected.")

    actions: list[str] = []

    if harness == "antigravity":
        if resolved_mode == "plugin":
            dest_dir = (target / ".agents" / "plugins" / PLUGIN_NAME) if target else (
                home / ".gemini" / "config" / "plugins" / PLUGIN_NAME
            )
            if dest_dir.exists():
                actions.append(f"Remove plugin directory {dest_dir}")
                if not dry_run:
                    shutil.rmtree(dest_dir)
            return {"ok": True, "harness": harness, "mode": resolved_mode, "actions": actions}

        base_dir = (target / ".agents") if resolved_mode == "workspace" else (home / ".gemini" / "config")
        runtime_dir = base_dir / HOOKS_DIR_NAME
        hooks_path = base_dir / "hooks.json"
        if runtime_dir.exists():
            actions.append(f"Remove runtime directory {runtime_dir}")
            if not dry_run:
                shutil.rmtree(runtime_dir)
        if hooks_path.is_file():
            existing = _load_json_dict(hooks_path)
            removed = [k for k in ASG_ANTIGRAVITY_KEYS if k in existing]
            if removed:
                actions.append(f"Remove keys {removed} from {hooks_path}")
                if not dry_run:
                    for k in removed:
                        existing.pop(k, None)
                    _write_json_atomic(hooks_path, existing)
        return {"ok": True, "harness": harness, "mode": resolved_mode, "actions": actions}

    if harness in ("claude-code", "codex"):
        dot_dir = ".claude" if harness == "claude-code" else ".codex"
        cfg_name = "settings.json" if harness == "claude-code" else "hooks.json"
        base_dir = (target / dot_dir) if resolved_mode == "workspace" else (home / dot_dir)
        runtime_dir = base_dir / HOOKS_DIR_NAME
        cfg_path = base_dir / cfg_name

        if runtime_dir.exists():
            actions.append(f"Remove runtime directory {runtime_dir}")
            if not dry_run:
                shutil.rmtree(runtime_dir)
        if cfg_path.is_file():
            cfg = _load_json_dict(cfg_path)
            hooks_obj = cfg.get("hooks")
            if isinstance(hooks_obj, dict):
                changed = False
                for ev in ("Stop", "PreToolUse"):
                    if ev in hooks_obj:
                        before = hooks_obj[ev]
                        after = _remove_asg_from_hooks_list(before)
                        if len(after) != (len(before) if isinstance(before, list) else 0):
                            changed = True
                            if after:
                                hooks_obj[ev] = after
                            else:
                                hooks_obj.pop(ev, None)
                if changed:
                    actions.append(f"Remove agent-schedule-guard hooks from {cfg_path}")
                    if not dry_run:
                        if not hooks_obj:
                            cfg.pop("hooks", None)
                        _write_json_atomic(cfg_path, cfg)
        return {"ok": True, "harness": harness, "mode": resolved_mode, "actions": actions}

    raise ValueError(f"Unsupported harness: {harness}")


def get_install_status(*, home_dir: Path | None = None, target: Path | None = None) -> dict:
    home = home_dir or Path.home()
    agy_plugin = home / ".gemini" / "config" / "plugins" / PLUGIN_NAME / "plugin.json"
    agy_hooks = home / ".gemini" / "config" / "hooks.json"
    cc_settings = home / ".claude" / "settings.json"
    codex_hooks = home / ".codex" / "hooks.json"

    agy_global_installed = False
    if agy_hooks.is_file():
        try:
            d = _load_json_dict(agy_hooks)
            agy_global_installed = any(k in d for k in ASG_ANTIGRAVITY_KEYS)
        except ValueError:
            pass

    def _has_marker(path: Path) -> bool:
        if not path.is_file():
            return False
        try:
            cfg = _load_json_dict(path)
            hooks_obj = cfg.get("hooks")
            if not isinstance(hooks_obj, dict):
                return False
            return any(
                _is_asg_hook_entry(item)
                for ev_list in hooks_obj.values()
                if isinstance(ev_list, list)
                for item in ev_list
            )
        except ValueError:
            return False

    status = {
        "antigravity_plugin": agy_plugin.is_file(),
        "antigravity_global": agy_global_installed,
        "claude_code_global": _has_marker(cc_settings),
        "codex_global": _has_marker(codex_hooks),
    }
    if target is not None:
        ws_agy = target / ".agents" / "hooks.json"
        ws_cc = target / ".claude" / "settings.json"
        ws_codex = target / ".codex" / "hooks.json"
        ws_agy_ok = False
        if ws_agy.is_file():
            try:
                ws_agy_ok = any(k in _load_json_dict(ws_agy) for k in ASG_ANTIGRAVITY_KEYS)
            except ValueError:
                pass
        status["workspace_antigravity"] = ws_agy_ok
        status["workspace_claude_code"] = _has_marker(ws_cc)
        status["workspace_codex"] = _has_marker(ws_codex)
    return status
