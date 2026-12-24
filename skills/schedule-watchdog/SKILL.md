---
name: schedule-watchdog
description: Diagnose why an Antigravity or Claude Code session stalled mid-run by auditing its JSONL transcript for phantom timers, unbacked waits, and cancelled schedules, and configure reliable polling loops.
---

# Schedule Watchdog

Use this skill when a long-running Antigravity, Claude Code, or Codex session stops unexpectedly while waiting on background work, or when you want to verify how `agent-schedule-guard` handles a reply or transcript.

## Diagnose a Stalled Session

Run the offline transcript auditor from the plugin or repository root:

```bash
python3 -m agent_schedule_guard audit /path/to/transcript.jsonl
python3 -m agent_schedule_guard audit /path/to/transcript.jsonl --json
```

The report lists every turn-ending assistant message where no active timer or background task remained armed, along with the matched phrase, execution phase, and the idle gap in seconds before the next event.

## Test a Reply Snippet

Check whether a specific message triggers phantom-timer, unbacked-wait, or execution-phase stall detection:

```bash
python3 -m agent_schedule_guard check-text --text "Will check the build log in 90 seconds."
python3 -m agent_schedule_guard check-text --executor-phase --text "Remote training job is still running."
```

## Configure Reliable Polling Loops

1. Prefer a bounded recurring cron check (`CronExpression: "*/5 * * * *"`, `MaxIterations: 24`) over chaining manual one-shot timers when polling a multi-hour job, so forgetting one re-arm does not halt the session.
2. When using a one-shot timer (`DurationSeconds`), pass `TimerCondition: "never"` unless you have a full `<conversationId>/task-<n>` sender ID from a local background task.
3. Cancel obsolete timers with `manage_task` once the monitored job finishes, and re-arm explicitly if you cancel a timer while still waiting.
