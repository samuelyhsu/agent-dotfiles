"""从 Claude Code 和 Codex 的会话记录里找反复出现的问题，并检查处理过的问题是否复发。

随 retro skill 部署在各 agent 工具的 skills 目录里；只读会话记录，只用标准库。命令见 --help。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator, NamedTuple

DUE_DAYS = 14
DUE_ENTRIES = 10
# 复盘会话自己会大段引用问题的特征，算进去会把"已根治"误判成复发
SELF_MARK = re.compile(r"retro\.py\S*\s+(?:scan|count)\b")
SHELL_TOOLS = {"Bash", "PowerShell", "exec", "shell_command"}


class Call(NamedTuple):
    """会话里的一次工具调用，两种工具的记录都归一成它。"""

    source: str
    session: str
    project: str
    day: date
    tool: str
    command: str
    output: str
    failed: bool


def claude_root() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def codex_root() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"


def project_of(cwd: str) -> str:
    """worktree 槽位 <主检出>.worktrees/<N> 算作主检出那个项目；临时目录里的试验会话返回空串，不参与统计。"""
    path = cwd.replace("\\", "/").rstrip("/")
    temp = tempfile.gettempdir().replace("\\", "/").rstrip("/").lower()
    if path.lower().startswith(temp + "/"):
        return ""
    return re.sub(r"\.worktrees/.*$", "", path).lower()


def _day(stamp: str) -> date:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().date()


def _records(path: Path, *needles: bytes) -> Iterator[dict[str, Any]]:
    """只解析含有所需字样的行：记录有上 GB，逐行解析 JSON 太慢。"""
    with path.open("rb") as f:
        for line in f:
            if any(n in line for n in needles):
                try:
                    record = json.loads(line)
                except ValueError:
                    continue  # 正在写入的会话，最后一行可能只写了一半
                if isinstance(record, dict):
                    yield record


def _text(content: Any) -> str:
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return str(content or "")


def claude_calls(path: Path) -> Iterator[Call]:
    # 子 agent 的记录在 <会话>/subagents/ 下，算进它所属的会话
    session = path.relative_to(claude_root()).parts[1].removesuffix(".jsonl")
    pending: dict[str, tuple[str, str]] = {}
    for record in _records(path, b'"tool_use"', b'"tool_result"'):
        # api-request-blob 记录是发给模型的请求副本，里面的工具调用会重复计数
        if record.get("type") not in ("user", "assistant"):
            continue
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                args = block.get("input") or {}
                command = args.get("command") or args.get("file_path") or args.get("pattern") or ""
                pending[block["id"]] = (block["name"], str(command))
            elif block.get("type") == "tool_result":
                tool, command = pending.pop(block.get("tool_use_id"), ("?", ""))
                yield Call("claude", session, project_of(record.get("cwd", "")), _day(record["timestamp"]), tool, command,
                           _text(block.get("content")), bool(block.get("is_error")))


_CODEX_EXIT = re.compile(r'(?:"exit_code":\s*|Exit code: |exited with code )(-?\d+)')


def codex_calls(path: Path) -> Iterator[Call]:
    session = project = ""
    pending: dict[str, tuple[str, str]] = {}
    for record in _records(path, b'"session_meta"', b'_call"', b'_call_output"'):
        payload = record.get("payload")
        if not isinstance(payload, dict):
            continue
        kind = str(payload.get("type") or "")
        if record.get("type") == "session_meta":
            # 子 agent 的 session_id 是父会话的
            session, project = str(payload.get("session_id") or payload["id"]), project_of(str(payload.get("cwd") or ""))
        elif kind in ("function_call", "custom_tool_call"):
            pending[payload["call_id"]] = (payload["name"], str(payload.get("arguments") or payload.get("input") or ""))
        elif kind in ("function_call_output", "custom_tool_call_output"):
            tool, command = pending.pop(payload.get("call_id"), (str(payload.get("name") or "?"), ""))
            output = _text(payload.get("output"))
            # 新格式把命令输出包在 JSON 字符串里，换行是转义过的
            output = output.replace("\\r\\n", "\n").replace("\\n", "\n")
            failed = any(code != "0" for code in _CODEX_EXIT.findall(output))
            yield Call("codex", session, project, _day(record["timestamp"]), tool, command, output, failed)


# 管道和 "; true" 会吞掉退出码，所以退出码为 0 的输出也找，但只认这些几乎不会出现在正常输出里的整句
_KNOWN = re.compile(
    r"command not found|is not recognized as|is not installed|No module named|cannot open shared object"
    r"|Permission denied|Access is denied|Unicode(?:En|De)codeError|cannot execute|EPERM|EACCES",
    re.I,
)
_ERROR = re.compile(
    _KNOWN.pattern + r"|error|not found|cannot|can't|denied|fail|invalid|no such|unable|timed? ?out|refus|exception", re.I
)
_NOISE = re.compile(r"^(Exit code:? \d+|<tool_use_error>|Traceback \(most recent.*|Script (completed|failed).*|Wall time.*|Output:)$")

# 命令成功时，这样开头的行多半是它打印的文档、源码或搜索结果，不是这次的报错
_FILE_TEXT = re.compile(r"[-#>*`]|\d+[:.\-]|//|raise\b|return\b|[\w./\\-]+:\d+:")


def error_key(output: str, failed: bool) -> str | None:
    """取最能说明问题的一行并归一化，让同一个问题在不同会话里得到同一个键。"""
    output = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", output)
    # PowerShell 的报错正文每行以 "|" 开头
    lines = [s for s in (line.strip().removeprefix("| ") for line in output.splitlines()) if s and not _NOISE.match(s)]
    line = next((s for s in lines if _KNOWN.search(s) and (failed or not _FILE_TEXT.match(s))), None)
    if line is None:
        if not failed:
            return None
        # Python 的异常在回溯的最后一行
        tail = [s for s in lines if re.match(r"[\w.]+(Error|Exception)\b", s)]
        line = tail[-1] if tail else next((s for s in lines if _ERROR.search(s)), None)
        if line is None:
            return None  # 只有退出码非零（如 grep 没找到），说明不了问题
    line = re.sub(r"</?tool_use_error>", "", line)
    line = re.sub(r"\\{2,}", r"\\", line)
    line = re.sub(r"'[^']*[\\/][^']*'", "'<path>'", line)
    line = re.sub(r"(?:[A-Za-z]:|~|/)?(?:[\\/]+[^\\/\s'\":]+){2,}", "<path>", line)
    line = re.sub(r"\b[0-9a-f]{7,}\b|\d+", "N", line)
    return line[:140]


@dataclass
class Group:
    count: int = 0
    sessions: set[str] = field(default_factory=set)
    projects: set[str] = field(default_factory=set)
    tools: set[str] = field(default_factory=set)
    last: date = date.min
    example: str = ""

    def add(self, call: Call) -> None:
        self.count += 1
        self.sessions.add(f"{call.source}:{call.session}")
        self.projects.add(call.project)
        self.tools.add(f"{call.source}/{call.tool}")
        if call.day >= self.last:
            self.last, self.example = call.day, " ".join(call.command.split())[:160]

    def merge(self, other: Group) -> None:
        self.count += other.count
        self.sessions |= other.sessions
        self.projects |= other.projects
        self.tools |= other.tools
        if other.last >= self.last:
            self.last, self.example = other.last, other.example


@dataclass
class FileResult:
    """一个会话文件的统计：session 按"工具:会话"区分，retro 表示这个会话自己跑过扫描。"""

    sessions: dict[str, date] = field(default_factory=dict)
    retro: bool = False
    groups: dict[str, Group] = field(default_factory=lambda: defaultdict(Group))


def _scan_file(job: tuple[str, str, date, str | None]) -> FileResult:
    source, name, since, pattern = job
    wanted = re.compile(pattern, re.I) if pattern else None
    result = FileResult()
    for call in (claude_calls if source == "claude" else codex_calls)(Path(name)):
        if SELF_MARK.search(call.command):
            result.retro = True
        if not call.project:
            continue
        sid = f"{source}:{call.session}"
        result.sessions[sid] = max(result.sessions.get(sid, date.min), call.day)
        if wanted:
            if wanted.search(call.command) or wanted.search(call.output):
                result.groups["since" if call.day >= since else "before"].add(call)
        elif call.day >= since:
            # Read、Grep 的正常输出是文件内容，里面的报错字样不是这次遇到的问题
            if call.failed or call.tool in SHELL_TOOLS:
                key = error_key(call.output, call.failed)
                if key:
                    result.groups[key].add(call)
    return result


def collect(since: date, pattern: str | None) -> tuple[dict[str, date], dict[str, Group]]:
    """返回参与统计的会话（及其最后活动日）和按键归并的问题。"""
    jobs = [(source, str(p), since, pattern)
            for source, root in (("claude", claude_root()), ("codex", codex_root()))
            for p in root.rglob("*.jsonl")
            # 查复发要对比 since 之前的情况，扫描只看之后的
            if pattern or date.fromtimestamp(p.stat().st_mtime) >= since]
    # 大文件先做，免得最后剩一个进程单独收尾
    jobs.sort(key=lambda j: -os.path.getsize(j[1]))
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
        results = list(pool.map(_scan_file, jobs, chunksize=1))
    skipped = {sid for r in results if r.retro for sid in r.sessions}
    sessions: dict[str, date] = {}
    groups: dict[str, Group] = defaultdict(Group)
    for r in results:
        if skipped & r.sessions.keys():
            continue
        for sid, day in r.sessions.items():
            sessions[sid] = max(sessions.get(sid, date.min), day)
        for key, group in r.groups.items():
            groups[key].merge(group)
    return sessions, groups


def scan(since: date, top: int, min_sessions: int) -> int:
    sessions, groups = collect(since, None)
    print(f"{sum(day >= since for day in sessions.values())} sessions since {since} (retro sessions and temp directories left out)")
    print("s = sessions, p = projects, n = occurrences; a high n can still be harmless noise: check cause and cost first\n")
    ranked = sorted(groups.items(), key=lambda kv: (-len(kv[1].sessions), -kv[1].count))
    for key, g in [kv for kv in ranked if len(kv[1].sessions) >= min_sessions][:top]:
        tools = ",".join(sorted(g.tools))
        print(f"s={len(g.sessions)} p={len(g.projects)} n={g.count} last={g.last} [{tools}] {key}\n    e.g. {g.example}")
    return 0


def count(pattern: str, since: date) -> int:
    sessions, groups = collect(since, pattern)
    for name in ("before", "since"):
        total = sum((day >= since) == (name == "since") for day in sessions.values())
        g = groups.get(name, Group())
        last = f", last {g.last}: {g.example}" if g.count else ""
        print(f"{name} {since}: {len(g.sessions)} of {total} sessions, {len(g.projects)} projects, {g.count} calls{last}")
    return 0


def due_message(folder: Path, today: date) -> str | None:
    """log.md 每次复盘一个 "## YYYY-MM-DD" 标题，inbox.md 每条候选一个 "## " 标题。"""
    def headings(name: str) -> list[str]:
        path = folder / name
        return re.findall(r"^## (.+)$", path.read_text("utf-8"), re.M) if path.is_file() else []

    entries = len(headings("inbox.md"))
    days = [date.fromisoformat(h[:10]) for h in headings("log.md")]
    age = (today - max(days)).days if days else None
    if entries < DUE_ENTRIES and age is not None and age <= DUE_DAYS:
        return None
    last = "no retro has been done yet" if age is None else f"the last retro was {age} days ago"
    return (f"Retro reminder: {last} and {entries} problem(s) wait in {(folder / 'inbox.md').as_posix()}. "
            "Tell the user so in one sentence at the start of your first reply, and that asking for a retro starts it. "
            "Do not start it yourself.")


def due(folder: Path) -> int:
    # 脚本调用的无界面会话没有人看，提醒只会混进它的输出
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):
        return 0
    # 一天开很多会话，每天只提醒一次
    stamp = folder / "reminded"
    if stamp.is_file() and date.fromtimestamp(stamp.stat().st_mtime) == date.today():
        return 0
    message = due_message(folder, date.today())
    if message:
        folder.mkdir(parents=True, exist_ok=True)
        stamp.touch()
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Find recurring problems in Claude Code and Codex session logs.")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("scan", help="list errors that came back in several sessions")
    p.add_argument("--since", type=date.fromisoformat, default=date.min, metavar="YYYY-MM-DD")
    p.add_argument("--top", type=int, default=40)
    p.add_argument("--min-sessions", type=int, default=2)
    p = commands.add_parser("count", help="sessions whose commands or output match PATTERN, before and since a date")
    p.add_argument("pattern", help="Python regular expression, case ignored")
    p.add_argument("--since", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    p = commands.add_parser("due", help="SessionStart hook: print a reminder when a retro is due")
    p.add_argument("folder", type=Path, help="folder holding inbox.md and log.md")
    args = parser.parse_args()
    # 会话内容里有控制台代码页编不出的字符
    sys.stdout.reconfigure(errors="replace")
    if args.command == "scan":
        return scan(args.since, args.top, args.min_sessions)
    if args.command == "count":
        return count(args.pattern, args.since)
    return due(args.folder)


if __name__ == "__main__":
    sys.exit(main())
