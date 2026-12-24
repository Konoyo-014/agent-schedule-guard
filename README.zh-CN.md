<div align="center">
  <img src="assets/logo.svg" width="84" height="84" alt="agent-schedule-guard">
  <h1>agent-schedule-guard</h1>
  <p><a href="README.md">English</a> &nbsp;|&nbsp; <b>简体中文</b></p>
</div>

阻止 AI 编程智能体在长时任务中因假定时、空口等待和参数错误的定时调用而静默停住。

`agent-schedule-guard` 仅使用 Python 3.9+ 标准库实现，零外部依赖。仓库根目录本身就是完整的 **Google Antigravity** 原生插件，同时内置 **Claude Code** 与 **OpenAI Codex CLI** 的生命周期钩子适配与安装器。

## 真实停顿场景

在监控集群训练、等待 CI 构建或跟踪远端文件传输时，智能体经常按下面这四步静默停住：

1. 上一轮设置的 90 秒单次定时器到期，把会话重新唤醒。
2. 模型检查远端日志，发现任务还在运行，于是回复：
   > “文件传输已到 62%，60 秒后读取 `report.md` 继续核查进度。”
3. 模型忘记再次调用 `schedule`（Antigravity）或 `ScheduleWakeup` / `CronCreate`（Claude Code）。
4. 本轮在 `fullyIdle=true` 状态下直接结束，没有任何定时器或本地后台任务会再次唤醒会话。会话就此永久空闲，直到人工手动催促。

## 工作流程

```mermaid
flowchart LR
    ToolCall["schedule / ScheduleWakeup / CronCreate"] --> Pre["PreToolUse 参数检查"]
    Pre -->|参数或 cron 无效| Deny["拒绝调用并给出修改提示"]
    Pre -->|参数有效| Exec["正常创建定时任务"]
    TurnEnd["模型准备结束回合 (Stop)"] --> Stop["Stop 钩子检查"]
    Stop --> Scan["分块反向扫描转录文件"]
    Scan --> Check{"存在活跃定时器或后台任务？"}
    Check -->|存在| Allow["允许进入等待状态"]
    Check -->|不存在| Detect["检测假定时 / 空口等待 / 执行期停顿"]
    Detect -->|命中且未超单轮次数上限| Block["拦截结束并要求立即补设定时或继续执行"]
    Detect -->|正常结束或人工阻塞| Allow
```

## 解决的五个具体问题

1. **识别中英文假定时与裸倒计时**
   同时覆盖显式宣称定时（“已设置 90 秒定时”）、裸倒计时续查（“60 秒后读取 `report.md`”“I'll check back in 90 seconds”）、被动等待回调（“等待下一次定时检查”“待后台任务回调”），以及在没有活跃后台任务的情况下空口等待远端主机或集群作业完成。代码块、引用行、引号内的示例文本、元语境前缀，以及明确等待人工介入的情况（例如等待人工审批、手动登录、用户拍板）都会自动跳过。
2. **跟踪同轮取消与失败的定时器**
   把本轮由 `schedule`、`ScheduleWakeup`、`CronCreate` 创建的任务编号，与同轮报错返回以及取消操作（`manage_task` 终止任务或 `CronDelete`）逐一核对，避免被已经取消或失败的定时器蒙蔽。
3. **修复长对话尾部 256 KB 窗口丢失用户输入**
   如果钩子只读 `transcript.jsonl` 最后 256 KB，数 MB 的长会话在单轮工具调用超过 256 KB 后就会找不到 `USER_INPUT`，状态键退化成 `:0` 并在拦截两次后彻底失效。本工具改用 128 KB 分块反向扫描定位真实用户输入，并按执行轮次边界（`USER_INPUT`、后台 `[Message]` 唤醒或 `Plan mode is off/on:` 切换）独立计数，既防止死循环，又不会过早耗尽次数。
4. **拦截执行阶段的空闲进展停顿**
   在 Antigravity 规划—执行双阶段流程中，按最近一次 `Plan mode is off:` 与 `Plan mode is on:` 切换确认当前阶段；当执行阶段在完全空闲状态下只输出一条简短进展、未达到 100% 且没有需要用户拍板的分岔问题时，自动拦住并推动继续执行。
5. **调用前校验定时工具参数**
   在工具实际执行前校验 Antigravity 的 `schedule`（非空 `Prompt`、`DurationSeconds` 1 至 86400 与标准 5 字段 `CronExpression` 二选一、禁止 `CRON_TZ=`/`TZ=`、`TimerCondition` 拒绝裸写 `task-123`）、Claude Code 的 `ScheduleWakeup`（未设 `stop=true` 时必须提供 `delaySeconds` 和非空 `prompt`）以及 `CronCreate`，避免参数报错后模型直接放弃调度。

## 快速开始

需要 Python 3.9 及以上版本（仅用标准库，运行钩子不需要执行 `pip install`）。

```bash
git clone https://github.com/Konoyo-014/agent-schedule-guard.git
cd agent-schedule-guard
```

### Google Antigravity

```bash
# 方式 A：安装为原生全局 Antigravity 插件（推荐）
python3 scripts/install.py --harness antigravity --mode plugin

# 方式 B：将 asg-* 钩子合并写入 ~/.gemini/config/hooks.json
python3 scripts/install.py --harness antigravity --mode global

# 方式 C：仅安装到单个项目工作区（.agents/hooks.json）
python3 scripts/install.py --harness antigravity --mode workspace --target /path/to/project
```

仓库根目录自带 `plugin.json` 与 `hooks.json`，可直接通过 `agy plugin validate . --strict --json` 的零错误、零警告校验。

### Claude Code

```bash
# 全局安装（合并写入 ~/.claude/settings.json）
python3 scripts/install.py --harness claude-code --mode global

# 项目级安装（合并写入 <project>/.claude/settings.json）
python3 scripts/install.py --harness claude-code --mode workspace --target /path/to/project
```

### OpenAI Codex CLI

```bash
# 全局安装（合并写入 ~/.codex/hooks.json）
python3 scripts/install.py --harness codex --mode global

# 项目级安装（合并写入 <project>/.codex/hooks.json）
python3 scripts/install.py --harness codex --mode workspace --target /path/to/project
```

### 卸载与状态查看

卸载操作只会移除 `agent-schedule-guard` 自身写入的条目，不影响你的其他钩子配置：

```bash
python3 scripts/uninstall.py --harness antigravity --mode plugin
python3 scripts/uninstall.py --harness claude-code --mode global
python3 -m agent_schedule_guard status
```

## 转录离线排查与规则自测

对任意已有的 Antigravity 或 Claude Code `transcript.jsonl` 运行离线回放，找出所有未设真实定时器却空口等待的回合，并统计停顿后的空闲时长：

```bash
python3 -m agent_schedule_guard audit /path/to/transcript.jsonl
python3 -m agent_schedule_guard audit /path/to/transcript.jsonl --json
```

直接测试单条回复文本是否会命中规则：

```bash
python3 -m agent_schedule_guard check-text --text "60 秒后读取 report.md 检查进度。"
python3 -m agent_schedule_guard check-text --executor-phase --text "远端训练作业仍在运行。"
```

如果希望在任意目录下直接使用 `agent-schedule-guard` 命令，可以可选执行可编辑安装：

```bash
pip install -e .
```

## 环境变量配置

| 变量名 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `ASG_LANG` | `auto` | 提示语言（`auto`、`en` 或 `zh`；`auto` 自动跟随对话语言） |
| `ASG_STATE_DIR` | `~/.cache/agent-schedule-guard` | 存放计数状态（`state.json`）与异常日志（`errors.log`）的目录 |
| `ASG_MAX_BLOCKS_PER_EPOCH` | `2` | 单个执行轮次内允许的最大拦截次数 |
| `ASG_MAX_BLOCKS_PER_USER_TURN` | `12` | 单次用户输入跨多次唤醒累计允许的最大拦截次数 |
| `ASG_MAX_FORCED_EXECUTIONS` | `8` | 连续强制续跑次数（`executionNum`）硬上限 |
| `ASG_UNBACKED_WAIT_CHECK` | `1` | 设为 `0` 可关闭无后台支撑的远端/异步等待检测 |
| `ASG_EXECUTOR_STALL_CHECK` | `1` | 设为 `0` 可关闭执行阶段简短进展停顿检测 |
| `ASG_MAX_EXECUTOR_STALL_CHARS` | `700` | 触发执行阶段进展停顿检测的回复字数上限 |

遇到损坏输入或意外读写异常时，所有钩子默认安全放行并记录错误日志，避免影响宿主会话正常运行。

## 测试与校验

```bash
python3 -m unittest discover -s tests -v
agy plugin validate . --strict --json
```

## 许可证

本项目基于 [MIT License](LICENSE) 开源。
