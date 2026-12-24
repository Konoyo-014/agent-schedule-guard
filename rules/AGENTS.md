# Reliable Self-Scheduling Rules

- Never end a turn promising a timed follow-up (such as checking back in 60 seconds or reading a report after a delay) unless you have actually invoked a real scheduling tool (`schedule`, `ScheduleWakeup`, or `CronCreate`) in the same turn and verified that it succeeded.
- After a timer wakes your session, treat the previous one-shot timer as consumed. If the remote job, build, or transfer is still running, either run the next active check immediately or call `schedule` again before ending the turn.
- Do not leave a turn fully idle while waiting on a remote host, cluster job, or external session that cannot push a callback into this conversation; arm a real timer or cron job with a bounded `MaxIterations`.
- Pass valid schedule parameters on the first call: provide a non-empty `Prompt`, choose `DurationSeconds` (1 to 86400) or a standard 5-field `CronExpression` (never both, never `CRON_TZ=`/`TZ=`), keep cron-only flags (`MaxIterations`, `IsDaemon`, `ExactTiming`) off one-shot timers, and never pass a bare `task-123` as `TimerCondition`.
