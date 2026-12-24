#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bilingual detectors for phantom timers, unbacked waits, and idle progress stalls."""

from __future__ import annotations

from dataclasses import dataclass
import re

CJK_RE = re.compile(r"[\u4e00-\u9fff]")

FENCED_CODE_RE = re.compile(r"```[\s\S]*?```")
BLOCKQUOTE_LINE_RE = re.compile(r"^\s*>.*$", re.MULTILINE)
CJK_QUOTED_SPAN_RE = re.compile(r"“[^”\n]{0,240}”|「[^」\n]{0,240}」")
ASCII_QUOTED_SPAN_RE = re.compile(r'"[^"\n]{1,240}"')
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")

META_PREFIX_RE = re.compile(
    r"(?:声称|宣称|假称|空口|禁止|严禁|不得|不要|不可|避免|防止|拦截|检测到|写出|出现|比如|例如|诸如|示例|匹配|命中|触发)\s*$"
    r"|(?:\b(?:not|never|avoid|without|claiming|claimed|claims|forbid|forbids|detect|detects|"
    r"catching|catch|example|such\s+as|like|e\.g\.)\s+(?:to\s+have\s+)?$)",
    re.IGNORECASE,
)

PHANTOM_TIMER_CLAIM_RE = re.compile(
    # Chinese explicit timer setup claims
    r"(?:(?:(?<!出)现已|已|正在)(?:设|设定|设置|调度|安排|注册|启动|挂好|挂上)[^。！？\n]{0,35}"
    r"(?:定时|timer|计时器|自动唤醒|定时唤醒|定时巡检|定时检查|定时回调|定时复查|cron|\d+\s*(?:秒|分钟|分|小时)后))"
    r"|(?:(?:让我先|先)(?:设|设定|设置|挂上)[^。！？\n]{0,20}(?:定时|timer|计时器|唤醒|巡检|提醒))"
    # Chinese bare countdown follow-ups ("60 秒后读取...", "约 2 分钟后继续检查...")
    r"|(?:(?:^|[，,。；;：:（(\s])(?:约|大约|将于|将在|将在约|预计)?\d+\s*(?:秒|分钟|分|小时)(?:之)?后"
    r"(?:自动|再|再次|继续|将|会|去)?(?:读取|查看|检查|核查|核对|复查|拉取|取回|获取|跟进|巡检|轮询|唤醒|继续|推进|汇报|确认|查询|监控|探测))"
    # Chinese passive timer/callback wait claims
    r"|(?:(?:继续由|继续等待|等待)(?:已设(?:置|定)的|下一次|第\s*\d+\s*次|本轮|当前)?\s*"
    r"(?:定时|计时器|timer|cron|巡检|轮询|唤醒|回调|自动探测|自动检查|task-\d+))"
    r"|(?:(?:等待|待)(?:本轮|当前)?(?:定时|计时器|timer|cron|后台(?:任务|复制|作业|脚本|进程|子任务|子代理)?)"
    r"(?:回调|到期|到达|触发|完成|结束|跑完))"
    r"|(?:(?:到期|触发)后?自动(?:检查|读取|查看|继续|推进|汇报|拉取|回写|核查|跟进))"
    r"|(?:等待\s*\d+\s*(?:秒|分钟|分|小时)(?:后|定时))"
    # English explicit timer setup claims
    r"|(?:\b(?:set|scheduled|armed|created|registered)\s+(?:a|an|the)\s+[^.!?\n]{0,35}"
    r"(?:timer|cron|wakeup|wake-up|scheduled\s+check))"
    # English passive timer/callback waits
    r"|(?:\bwaiting\s+(?:passively\s+)?(?:on|for)\s+(?:a|an|the)\s+[^.!?\n]{0,40}"
    r"(?:timer|cron|wakeup|wake-up|next\s+(?:scheduled\s+)?check|background\s+(?:task|job|callback|command)))"
    r"|(?:\bwill\s+automatically\s+(?:check|resume|continue|poll|read|inspect|wake)\b[^.!?\n]{0,35}"
    r"(?:when|once|after)\s+[^.!?\n]{0,25}(?:timer|cron|callback|expires|fires|completes))"
    # English bare countdown follow-ups ("I'll check back in 60 seconds", "Will read report.md in 2 minutes")
    r"|(?:\b(?:will\s+|I(?:'ll|'m\s+going\s+to)\s+)?(?:check(?:ing)?(?:\s+back|\s+again)?|read(?:ing)?|"
    r"poll(?:ing)?(?:\s+again)?|inspect(?:ing)?|fetch(?:ing)?|verify(?:ing)?|continu(?:e|ing)|"
    r"resum(?:e|ing)|follow(?:ing)?\s+up|report(?:ing)?|recheck(?:ing)?)\b"
    r"(?:[^.!?\n]|\.(?!\s|$)){0,40}\bin\s+(?:about\s+|~)?"
    r"\d+\s*(?:s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours)\b)"
    r"|(?:\b(?:in|after)\s+(?:about\s+|~)?\d+\s*(?:s|sec|secs|second|seconds|m|min|mins|minute|minutes)\s*,?\s*"
    r"(?:I(?:'ll|\s+will)\s+)?(?:check(?:\s+back|\s+again)?|read|poll|inspect|fetch|verify|continue|resume|follow\s+up)\b)",
    re.IGNORECASE,
)

UNBACKED_ASYNC_WAIT_RE = re.compile(
    # Chinese unbacked remote/async waits
    r"(?:(?:当前|正在|继续|同时)?等待\s*(?:远端|对端|集群|服务器|节点|主机|作业|训练|评测|测试|构建|任务|会话|探测|报告|后台|子代理|流水线)"
    r"(?:端|侧)?[^。！？\n]{0,28}(?:完成|返回|结束|产出|写入|结果|报告|状态|就绪|输出|回调|跑完))"
    r"|(?:待\s*(?:远端|对端|集群|服务器|节点|主机|作业|训练|评测|测试|构建|任务|会话|探测)"
    r"(?:端|侧)?[^。！？\n]{0,24}(?:完成|返回|结束|产出|写入|结果|报告|状态|就绪|输出|回调|跑完))"
    # English unbacked remote/async waits
    r"|(?:\b(?:currently\s+|still\s+)?waiting\s+(?:for|on)\s+(?:the\s+)?"
    r"(?:remote|cluster|ci|build|job|training|eval|evaluation|transfer|copy|upload|download|"
    r"pipeline|background|subagent|worker|host|server|report|task|script|deployment|test\s+suite)"
    r"[^.!?\n]{0,36}(?:to\s+(?:finish|complete|return|write|produce|settle|exit|pass|succeed)|"
    r"callback|result|report|output|status))",
    re.IGNORECASE,
)

EXECUTOR_STALL_PROGRESS_RE = re.compile(
    # Chinese short progress-only stall lines
    r"(?:(?:当前|目前|现|正|仍在|还在)(?:正在)?(?:运行中|执行中|推进中|处理中|排队中|提交中|复制中|构建中|训练中|评测中|核查中|清理中|等待中))"
    r"|(?:(?:远端|对端|集群|后台|桌面端|可见会话|会话|作业|任务|脚本|流水线)(?:端|侧)?[^\n。！？]{0,18}"
    r"(?:仍在运行|正在运行|正在提交|正在执行|正在推进|正在清理|正在核查|正在处理|正在复制|正在读取|正在操作|正在连接|稳步推进))"
    r"|(?:(?:^|[，,。；;\s])正在(?:提交|清理|核查|运行|执行|复制|同步|拉取|下载|上传|排查|重试)[^。！？\n]{0,36}"
    r"(?:作业|任务|探测|预检|报告|脚本|评审|评测|训练|复制|结果|状态|重试))"
    # English short progress-only stall lines
    r"|(?:\b(?:the\s+)?(?:remote|cluster|ci|build|job|worker|script|session|transfer|pipeline|task|run)"
    r"[^.!?\n]{0,24}\b(?:is\s+still\s+running|is\s+currently\s+running|is\s+running|is\s+executing|"
    r"is\s+copying|is\s+in\s+progress|remains\s+active|is\s+queued)\b)"
    r"|(?:\b(?:currently|still)\s+(?:running|executing|processing|copying|building|training|"
    r"evaluating|uploading|downloading|polling|syncing)\b[^.!?\n]{0,32}\b(?:in\s+the\s+background|remotely|on\s+the\s+cluster)\b)",
    re.IGNORECASE,
)

HUMAN_BLOCKER_RE = re.compile(
    r"(?:审批|刷脸|人工|手动|登录|认证|告知我|通知我|回复我|由你|请你|你可以|你直接|请确认|选定|拍板|外部阻塞|受[^。！？\n]{0,16}阻塞)"
    r"|(?:\b(?:waiting\s+for\s+your|need\s+your|needs\s+your|please\s+(?:approve|log\s*in|sign\s*in|authenticate|"
    r"confirm|reply|let\s+me\s+know|complete|provide)|human\s+(?:approval|intervention|review|action)|"
    r"manual\s+(?:approval|login|step|action|intervention)|blocked\s+on\s+(?:you|user|approval|auth|login|captcha))\b)",
    re.IGNORECASE,
)

USER_PAUSE_RE = re.compile(
    r"(?:全部工作已暂停|已按要求停止|等待(?:你|您)的?(?:指示|指令|后续指令|确认|审阅|决定|通知))"
    r"|(?:\b(?:all\s+work\s+paused|stopped\s+as\s+requested|paused\s+as\s+requested|"
    r"waiting\s+for\s+your\s+(?:instructions|next\s+command|confirmation|input))\b)",
    re.IGNORECASE,
)

USER_STOP_OR_PLAN_ONLY_RE = re.compile(
    r"(?:只给方案|先出方案|仅规划|先不改(?:代码|文件)?|先不要(?:改|执行|动手)|暂停|停下来|先到这里|只做分析|不要执行|别动手|只回答问题|"
    r"\b(?:stop\s+here|plan\s+only|don'?t\s+edit|do\s+not\s+execute|pause\s+here|just\s+answer)\b)",
    re.IGNORECASE,
)

DECISION_CHOICE_RE = re.compile(
    r"(?:请(?:您)?(?:拍板|选择|决定|选定|告知选择)|请选择|请决定|是否(?:认可|接受|同意|改为|采用|需要)|更倾向于|"
    r"路线\s*[AB]\s*还是|方案\s*[12AB]\s*还是|"
    r"\b(?:which\s+(?:option|approach|route|direction)|please\s+(?:choose|decide|confirm\s+which)|"
    r"option\s+[AB12]\s+or\s+(?:option\s+)?[AB12]|would\s+you\s+prefer)\b)",
    re.IGNORECASE,
)

COMPLETED_100_RE = re.compile(r"(?:\b100(?:\.0+)?%|(?:all\s+done|100%\s+complete|全部完成|整体进度\s*100%))", re.IGNORECASE)

LEADING_PUNCT = "，,。；;：:（( \t\n"


@dataclass(frozen=True)
class Detection:
    kind: str
    snippet: str
    detail: str


def detect_text_language(text: str, preferred: str = "auto") -> str:
    if preferred in ("en", "zh"):
        return preferred
    cjk_count = len(CJK_RE.findall(text))
    return "zh" if cjk_count >= 4 else "en"


def strip_non_claim_spans(text: str) -> str:
    cleaned = FENCED_CODE_RE.sub(" ", text)
    cleaned = BLOCKQUOTE_LINE_RE.sub(" ", cleaned)
    cleaned = CJK_QUOTED_SPAN_RE.sub(" <q> ", cleaned)
    cleaned = ASCII_QUOTED_SPAN_RE.sub(" <q> ", cleaned)
    cleaned = INLINE_CODE_RE.sub(
        lambda m: m.group(1) if len(m.group(1)) <= 24 else " <code> ",
        cleaned,
    )
    return cleaned


def _find_non_meta_match(pattern: re.Pattern[str], cleaned: str) -> str | None:
    for match in pattern.finditer(cleaned):
        prefix = cleaned[max(0, match.start() - 28) : match.start()]
        if META_PREFIX_RE.search(prefix):
            continue
        snippet = match.group(0).lstrip(LEADING_PUNCT).strip()
        if snippet:
            return snippet[:120]
    return None


def has_decision_question(text: str) -> bool:
    if ("？" not in text and "?" not in text) and not DECISION_CHOICE_RE.search(text):
        return False
    return bool(DECISION_CHOICE_RE.search(text))


def detect_phantom_timer(
    text: str,
    *,
    enable_unbacked_async_wait: bool = True,
) -> Detection | None:
    """Detect false timer claims, bare countdowns, passive waits, or unbacked async waits."""
    cleaned = strip_non_claim_spans(text)
    if USER_PAUSE_RE.search(cleaned):
        return None

    hit = _find_non_meta_match(PHANTOM_TIMER_CLAIM_RE, cleaned)
    if hit:
        return Detection(
            kind="phantom_timer",
            snippet=hit,
            detail="Response promises a timed follow-up or passive timer/callback wait without an active timer.",
        )

    if enable_unbacked_async_wait and not HUMAN_BLOCKER_RE.search(cleaned):
        async_hit = _find_non_meta_match(UNBACKED_ASYNC_WAIT_RE, cleaned)
        if async_hit:
            return Detection(
                kind="unbacked_async_wait",
                snippet=async_hit,
                detail="Response claims to wait for remote/background work while fully idle with no wakeup armed.",
            )
    return None


def detect_executor_idle_stall(
    text: str,
    *,
    is_executor_phase: bool,
    has_active_schedule: bool,
    has_active_background_task: bool,
    last_user_text: str = "",
    max_chars: int = 700,
) -> Detection | None:
    """Detect short progress-only exits during execution mode when no timer/task will wake the session."""
    if not is_executor_phase or has_active_schedule or has_active_background_task:
        return None
    if last_user_text and USER_STOP_OR_PLAN_ONLY_RE.search(last_user_text):
        return None

    cleaned = strip_non_claim_spans(text).strip()
    if not cleaned or len(cleaned) > max_chars:
        return None
    if USER_PAUSE_RE.search(cleaned) or HUMAN_BLOCKER_RE.search(cleaned):
        return None
    if has_decision_question(cleaned):
        return None
    if COMPLETED_100_RE.search(cleaned):
        return None

    hit = _find_non_meta_match(EXECUTOR_STALL_PROGRESS_RE, cleaned)
    if hit:
        return Detection(
            kind="executor_idle_progress",
            snippet=hit,
            detail="Execution phase ended idle after a short in-progress update without arming a wakeup.",
        )
    return None
