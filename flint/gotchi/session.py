from __future__ import annotations

import time
from dataclasses import dataclass, field

_CLAUDE_TOOLS = frozenset({
    "Bash", "Read", "Edit", "Write", "Agent", "WebFetch", "WebSearch",
    "TodoWrite", "NotebookEdit", "ToolSearch", "Skill",
    "AskUserQuestion", "SendMessage", "Monitor", "TaskOutput", "TaskStop",
    "EnterPlanMode", "ExitPlanMode", "EnterWorktree", "ExitWorktree",
    "CronCreate", "CronDelete", "CronList", "ScheduleWakeup",
    "PushNotification", "RemoteTrigger", "DesignSync",
    "ListMcpResourcesTool", "ReadMcpResourceTool",
    "SendUserFile",
})

_OPENCODE_TOOLS = frozenset({
    "bash", "read", "write", "edit", "glob", "grep",
    "task", "question", "skill", "webfetch", "websearch",
    "todowrite", "todoread", "apply_patch", "patch", "multiedit",
    "list", "lsp", "codesearch",
})


def infer_client(tool_name: str) -> str:
    if tool_name in _CLAUDE_TOOLS:
        return "claude"
    if tool_name in _OPENCODE_TOOLS:
        return "opencode"
    return "unknown"


@dataclass
class SessionInfo:
    id: str
    client: str = "unknown"
    started_at: float = field(default_factory=time.monotonic)
    tool_calls: int = 0
    last_tool: str = ""
    status: str = "active"
    ended_at: float | None = None

    def elapsed_seconds(self) -> float:
        end = self.ended_at if self.ended_at is not None else time.monotonic()
        return end - self.started_at

    def elapsed_label(self) -> str:
        secs = int(self.elapsed_seconds())
        if secs < 60:
            return f"{secs}s"
        minutes = secs // 60
        if minutes < 60:
            return f"{minutes}m"
        return f"{minutes // 60}h {minutes % 60}m"
