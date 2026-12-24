<div align="center">
  <img src="assets/logo.svg" width="84" height="84" alt="agent-schedule-guard">
  <h1>agent-schedule-guard</h1>
  <p><b>English</b> &nbsp;|&nbsp; <a href="README.zh-CN.md">简体中文</a></p>
</div>

Stop AI coding agents from silently stalling on phantom timers, unbacked waits, and invalid scheduling tool calls.

`agent-schedule-guard` is a zero-dependency Python 3.9+ lifecycle hook suite and native **Google Antigravity** plugin, with first-class installers and adapters for **Claude Code** and **OpenAI Codex CLI**.

## The Failure Mode

During long-running autonomous tasks—polling cluster training jobs, watching CI builds, or waiting for remote transfers—agents routinely stall like this:

1. A one-shot timer wakes the agent up after 90 seconds.
2. The agent checks the remote log, sees the job is still running, and writes:
   > *"The transfer is at 62%. I'll read `report.md` again in 60 seconds."*
3. The agent forgets to call `schedule` (Antigravity) or `ScheduleWakeup` / `CronCreate` (Claude Code).
4. The turn exits `fullyIdle=true` with no active timer or local background task. The session stays idle until a human manually nudges it.

## How It Works

```mermaid
flowchart LR
    ToolCall["schedule / ScheduleWakeup / CronCreate"] --> Pre["PreToolUse Guard"]
    Pre -->|Invalid schema or cron| Deny["Deny with exact fix hint"]
    Pre -->|Valid| Exec["Tool executes"]
    TurnEnd["Agent ends turn (Stop)"] --> Stop["Stop Guard"]
    Stop --> Scan["Reverse-chunked transcript scan"]
    Scan --> Check{"Active timer or background task?"}
    Check -->|Yes| Allow["Allow turn to wait"]
    Check -->|No| Detect["Detect phantom timer / unbacked wait / idle stall"]
    Detect -->|Flagged within epoch budget| Block["Force continuation"]
    Detect -->|Clean or human blocker| Allow
```

## Five Concrete Bugs Solved

1. **Phantom timers and bare countdowns (English & Chinese)**
   Catches explicit false setup claims (*"I've set a 90-second timer"*), bare countdown follow-ups (*"I'll check `report.md` in 60 seconds"*, *"60 秒后读取报告"*), passive timer/callback waits (*"waiting for the next scheduled check"*), and unbacked waits on remote hosts or cluster jobs when no local task will wake the session. Code blocks, blockquotes, quoted examples, meta-commentary prefixes, and explicit human blockers (*"waiting for your approval"*, *"please log in"*) are ignored.
2. **Cancelled and failed timers**
   Tracks task IDs created by `schedule` / `ScheduleWakeup` / `CronCreate` against failed tool results and same-turn cancellations (`manage_task` kill or `CronDelete`), so a cancelled timer does not mask a phantom wait.
3. **Multi-megabyte transcript tail-window loss**
   Naive hooks that read only the last 256 KB of `transcript.jsonl` miss `USER_INPUT` on long turns, collapse the state key to `:0`, and silently disable themselves after 2 blocks. `agent-schedule-guard` scans backwards in 128 KB chunks to recover exact turn boundaries and tracks circuit-breaker budgets per execution epoch (`USER_INPUT`, background `[Message]` wakeup, or `Plan mode is off/on:` transition).
4. **Execution-phase idle progress stalls**
   In Antigravity Plan-Execute workflows, resolves the latest `Plan mode is off:` vs `Plan mode is on:` boundary and catches short in-progress updates emitted while fully idle with no timer, no 100% completion, and no user decision question.
5. **Pre-execution schedule argument validation**
   Validates Antigravity `schedule` (`Prompt`, `DurationSeconds` 1–86400 XOR strict 5-field `CronExpression`, no `CRON_TZ=`/`TZ=`, valid `TimerCondition` rejecting bare `task-123`), Claude Code `ScheduleWakeup` (`delaySeconds` + non-empty `prompt` unless `stop=true`), and Claude Code `CronCreate` before execution so agents fix malformed calls instead of giving up.

## Quick Start

Requires Python 3.9+ (standard library only; no `pip install` needed for hooks).

```bash
git clone https://github.com/Konoyo-014/agent-schedule-guard.git
cd agent-schedule-guard
```

### Google Antigravity

```bash
# Option A: Install as a native global Antigravity plugin (recommended)
python3 scripts/install.py --harness antigravity --mode plugin

# Option B: Merge asg-* hooks into ~/.gemini/config/hooks.json
python3 scripts/install.py --harness antigravity --mode global

# Option C: Install into a single workspace (.agents/hooks.json)
python3 scripts/install.py --harness antigravity --mode workspace --target /path/to/project
```

The repository root is itself a valid Antigravity plugin (`plugin.json` + `hooks.json`), passing `agy plugin validate . --strict --json` with zero errors and zero warnings.

### Claude Code

```bash
# Global (~/.claude/settings.json)
python3 scripts/install.py --harness claude-code --mode global

# Workspace (<project>/.claude/settings.json)
python3 scripts/install.py --harness claude-code --mode workspace --target /path/to/project
```

### OpenAI Codex CLI

```bash
# Global (~/.codex/hooks.json)
python3 scripts/install.py --harness codex --mode global

# Workspace (<project>/.codex/hooks.json)
python3 scripts/install.py --harness codex --mode workspace --target /path/to/project
```

### Uninstall and Status

Uninstall removes only `agent-schedule-guard` entries and leaves all other hooks untouched:

```bash
python3 scripts/uninstall.py --harness antigravity --mode plugin
python3 scripts/uninstall.py --harness claude-code --mode global
python3 -m agent_schedule_guard status
```

## Offline Transcript Forensics & Rule Testing

Inspect any existing Antigravity or Claude Code `transcript.jsonl` to see every turn where an agent stalled on a phantom timer or unbacked wait, along with the exact idle gap in seconds:

```bash
python3 -m agent_schedule_guard audit /path/to/transcript.jsonl
python3 -m agent_schedule_guard audit /path/to/transcript.jsonl --json
```

Test a single draft reply against the detectors:

```bash
python3 -m agent_schedule_guard check-text --text "Will inspect the build log in 90 seconds."
python3 -m agent_schedule_guard check-text --executor-phase --text "Remote training job is still running."
```

Optional editable install if you want the `agent-schedule-guard` command on your `PATH`:

```bash
pip install -e .
```

## Configuration

All limits and feature toggles can be overridden with environment variables:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ASG_LANG` | `auto` | Feedback language (`auto`, `en`, or `zh`; `auto` matches conversation text) |
| `ASG_STATE_DIR` | `~/.cache/agent-schedule-guard` | Directory for circuit-breaker state (`state.json`) and error logs (`errors.log`) |
| `ASG_MAX_BLOCKS_PER_EPOCH` | `2` | Maximum Stop-hook interventions within one execution epoch |
| `ASG_MAX_BLOCKS_PER_USER_TURN` | `12` | Maximum Stop-hook interventions across wakeups under one user turn |
| `ASG_MAX_FORCED_EXECUTIONS` | `8` | Hard cap on consecutive `executionNum` continuations |
| `ASG_UNBACKED_WAIT_CHECK` | `1` | Set to `0` to disable unbacked remote/async wait detection |
| `ASG_EXECUTOR_STALL_CHECK` | `1` | Set to `0` to disable execution-phase short progress stall detection |
| `ASG_MAX_EXECUTOR_STALL_CHARS` | `700` | Maximum reply length considered for execution-phase progress stalls |

Hooks always fail open on malformed input or unexpected I/O errors so a guard failure never locks out a session.

## Tests and Validation

```bash
python3 -m unittest discover -s tests -v
agy plugin validate . --strict --json
```

## License

Released under the [MIT License](LICENSE).
