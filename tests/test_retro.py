import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "skills" / "retro" / "scripts" / "retro.py"
sys.path.insert(0, str(SCRIPT.parent))
import retro  # noqa: E402


def claude_pair(n: int, day: str, cwd: str, command: str, output: str, error: bool, tool="Bash", kind=("assistant", "user")):
    common = {"timestamp": f"{day}T12:00:00.000Z", "cwd": cwd}
    use = {"type": "tool_use", "id": f"t{n}", "name": tool, "input": {"command": command}}
    result = {"type": "tool_result", "tool_use_id": f"t{n}", "is_error": error, "content": [{"type": "text", "text": output}]}
    return [common | {"type": kind[0], "message": {"content": [use]}}, common | {"type": kind[1], "message": {"content": [result]}}]


class LogsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, rel: str, records: list) -> None:
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in records) + '{"cut off', encoding="utf-8")

    def run_cli(self, *args: str) -> str:
        env = os.environ | {
            "CLAUDE_CONFIG_DIR": str(self.tmp / "claude"),
            "CODEX_HOME": str(self.tmp / "codex"),
            "ANTIGRAVITY_DIR": str(self.tmp / "antigravity"),
        }
        result = subprocess.run([sys.executable, str(SCRIPT), *args], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_one_problem_is_merged_across_tools_sessions_and_slots(self):
        missing = "/usr/bin/bash: line 3: jq: command not found"
        # 子 agent 算进父会话；请求副本不重复计数；槽位算主检出的项目
        self.write("claude/projects/p/s1.jsonl", claude_pair(1, "2026-12-01", "D:/dev/x", "jq .", missing, True))
        self.write("claude/projects/p/s1/subagents/agent-a.jsonl", claude_pair(2, "2026-12-01", "D:/dev/x", "jq .", missing, True))
        blob = claude_pair(3, "2026-12-02", "D:/dev/x.worktrees/1", "jq . | head", missing, False)
        self.write("claude/projects/p/s2.jsonl", blob + [r | {"type": "api-request-blob"} for r in blob])
        self.write("codex/sessions/2026/12/a.jsonl", [
            {"timestamp": "2026-12-03T12:00:00Z", "type": "session_meta", "payload": {"id": "c1", "cwd": "D:\\dev\\y"}},
            {"timestamp": "2026-12-03T12:00:00Z", "type": "response_item",
             "payload": {"type": "function_call_output", "id": "o", "name": "ide_context", "output": "# Open tabs"}},
            {"timestamp": "2026-12-03T12:00:00Z", "type": "response_item",
             "payload": {"type": "custom_tool_call", "call_id": "k", "name": "exec", "input": "jq"}},
            {"timestamp": "2026-12-03T12:00:00Z", "type": "response_item",
             "payload": {"type": "custom_tool_call_output", "call_id": "k",
                         "output": [{"type": "input_text", "text": json.dumps({"exit_code": 127, "output": f"a\n{missing}\n"})}]}},
        ])
        # 跑过扫描的会话会引用别人的报错，临时目录里的是试验
        self.write("claude/projects/p/s3.jsonl", claude_pair(4, "2026-12-04", "D:/dev/x", "python retro.py scan", missing, False))
        self.write("claude/projects/p/s4.jsonl", claude_pair(5, "2026-12-04", tempfile.gettempdir() + "/t", "jq", missing, True))
        out = self.run_cli("scan")
        self.assertIn("3 sessions since", out)
        self.assertIn("s=3 p=2 n=4 last=2026-12-03 [claude/Bash,codex/exec] <path>: line N: jq: command not found", out)

    def test_forks_subdirectories_and_temp_aliases_do_not_inflate_the_ranking(self):
        glob = "(eval):1: no matches found: "
        start = claude_pair(1, "2026-12-01", "/dev/x", "ls *.a", glob + "*.a", False)
        self.write("claude/projects/p/s1.jsonl",
                   start + claude_pair(2, "2026-12-01", "/dev/x/sub/dir", "grep --include=*.b", glob + "--include=*.b", False))
        # 分叉出来的会话开头是原会话的记录，工具调用的 id 不变
        self.write("claude/projects/p/s2.jsonl", start)
        self.write("claude/projects/p/s3.jsonl",
                   claude_pair(3, "2026-12-02", "/dev/x/.claude/worktrees/fix", "ls a/*.c", glob + "a/*.c", False))
        real_temp = os.path.realpath(tempfile.gettempdir())
        self.write("claude/projects/p/s4.jsonl", claude_pair(4, "2026-12-03", real_temp + "/t", "ls *.d", glob + "*.d", False))
        self.assertIn("s=2 p=1 n=3 last=2026-12-02 [claude/Bash] (eval):N: no matches found:\n", self.run_cli("scan"))

    def test_count_splits_at_the_date(self):
        for n, day in enumerate(("2026-12-01", "2026-12-02", "2026-12-10", "2026-12-11")):
            command = "call vcvars64.bat" if day != "2026-12-11" else "cl"
            self.write(f"claude/projects/p/s{n}.jsonl", claude_pair(n, day, "D:/dev/x", command, "ok", False))
        out = self.run_cli("count", "VCVARS64", "--since", "2026-12-10")
        self.assertIn("before 2026-12-10: 2 of 2 sessions", out)
        self.assertIn("since 2026-12-10: 1 of 2 sessions", out)

    def test_antigravity_transcripts_merge_with_claude_and_codex(self):
        missing = "/usr/bin/bash: line 3: jq: command not found"
        self.write("claude/projects/p/s1.jsonl", claude_pair(1, "2026-12-20", "/dev/x", "jq .", missing, True))
        # Antigravity 主会话：沙箱提示模板应被剥离，子 agent 归并进父会话，临时目录与复盘会话被排除
        self.write("antigravity/brain/ag1/.system_generated/logs/transcript.jsonl", [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-12-21T01:00:00Z",
             "content": "Active Document: /dev/x/README.md (MARKDOWN)\n"},
            {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-12-21T01:00:01Z",
             "tool_calls": [
                 {"name": "run_command", "args": {"CommandLine": json.dumps("jq .")}},
                 {"name": "invoke_subagent", "args": {"Prompt": json.dumps("check")}},
             ]},
            {"step_index": 2, "source": "MODEL", "type": "GENERIC", "exit_code": 127, "status": "DONE",
             "created_at": "2026-12-21T01:00:02Z",
             "content": (
                 "Created At: 2026-12-21T10:00:02+09:00\nCompleted At: 2026-12-21T10:00:02+09:00\n"
                 "Command exited with code 127.\n\n"
                 "There were sandbox errors that may or may not be related to the failure.\n\n"
                 f"Command output:\n{missing}\n"
             )},
            {"step_index": 3, "source": "MODEL", "type": "GENERIC", "status": "DONE",
             "created_at": "2026-12-21T01:00:03Z",
             "content": 'Created the following subagent:\n{"conversationId": "ag-sub"}\n'},
        ])
        # chunks 和 transcript_full 不应被重复计入
        self.write("antigravity/brain/ag1/.system_generated/logs/transcript_full.jsonl", [
            {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-12-21T01:00:01Z",
             "tool_calls": [{"name": "run_command", "args": {"CommandLine": json.dumps("jq .")}}]},
            {"step_index": 2, "source": "MODEL", "type": "GENERIC", "exit_code": 127, "status": "DONE",
             "created_at": "2026-12-21T01:00:02Z", "content": f"Command output:\n{missing}\n"},
        ])
        self.write("antigravity/brain/ag-sub/.system_generated/logs/transcript.jsonl", [
            {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-12-21T01:00:05Z",
             "tool_calls": [{"name": "run_command", "args": {"CommandLine": json.dumps("jq .")}}]},
            {"step_index": 2, "source": "MODEL", "type": "GENERIC", "exit_code": 127, "status": "DONE",
             "created_at": "2026-12-21T01:00:06Z", "content": f"Command output:\n{missing}\n"},
        ])
        self.write("antigravity/brain/ag-temp/.system_generated/logs/transcript.jsonl", [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-12-22T01:00:00Z",
             "content": f"Active Document: {tempfile.gettempdir()}/exp/a.py (PYTHON)\n"},
            {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-12-22T01:00:01Z",
             "tool_calls": [{"name": "run_command", "args": {"CommandLine": json.dumps("jq .")}}]},
            {"step_index": 2, "source": "MODEL", "type": "GENERIC", "exit_code": 127, "status": "DONE",
             "created_at": "2026-12-22T01:00:02Z", "content": f"Command output:\n{missing}\n"},
        ])
        self.write("antigravity/brain/ag-retro/.system_generated/logs/transcript.jsonl", [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-12-22T01:00:00Z",
             "content": "Active Document: /dev/x/README.md (MARKDOWN)\n"},
            {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-12-22T01:00:01Z",
             "tool_calls": [{"name": "run_command", "args": {"CommandLine": json.dumps("python3 retro.py scan")}}]},
            {"step_index": 2, "source": "MODEL", "type": "GENERIC", "exit_code": 0, "status": "DONE",
             "created_at": "2026-12-22T01:00:02Z", "content": f"Command output:\n{missing}\n"},
        ])
        out = self.run_cli("scan")
        self.assertIn("2 sessions since", out)
        self.assertIn("s=2 p=1 n=3 last=2026-12-21 [antigravity/run_command,claude/Bash] <path>: line N: jq: command not found", out)
        cnt = self.run_cli("count", "jq", "--since", "2026-12-21")
        self.assertIn("before 2026-12-21: 1 of 1 sessions", cnt)
        self.assertIn("since 2026-12-21: 1 of 1 sessions", cnt)


class ErrorKeyTest(unittest.TestCase):
    def test_printed_files_are_not_errors_but_failures_are(self):
        self.assertIsNone(retro.error_key('raise Die("cargo is not installed")\n- x: Permission denied', False))
        self.assertEqual(retro.error_key("    | Access denied", True), "Access denied")
        self.assertIsNone(retro.error_key("some error text", False))
        self.assertIsNone(retro.error_key("Exit code 1", True))
        trace = "Traceback (most recent call last):\n  raise ValueError(error)\nValueError: bad 'C:\\\\a\\\\b c' at 12"
        self.assertEqual(retro.error_key(trace, True), "ValueError: bad '<path>' at N")


class DueTest(unittest.TestCase):
    TODAY = date(2026, 12, 17)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def put(self, days_ago: int, entries: int) -> None:
        day = self.TODAY - timedelta(days=days_ago)
        (self.dir / "log.md").write_text(f"## 2026-01-01\n\n## {day}\n\n### x\n", encoding="utf-8")
        (self.dir / "inbox.md").write_text("## 2026-12-01 x\n\ntext\n\n" * entries, encoding="utf-8")

    def test_due_by_age_or_by_entries(self):
        self.assertIn("no retro has been done yet and 0 problem(s)", retro.due_message(self.dir, self.TODAY))
        for days_ago, entries, expected in ((14, 9, False), (15, 0, True), (0, 10, True)):
            self.put(days_ago, entries)
            self.assertEqual(retro.due_message(self.dir, self.TODAY) is not None, expected, (days_ago, entries))

    def test_reminds_once_a_day_and_never_without_a_user(self):
        with mock.patch("builtins.print") as printed, mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
            retro.due(self.dir)
            printed.assert_not_called()
            os.environ["CLAUDE_CODE_ENTRYPOINT"] = "cli"
            retro.due(self.dir)
            retro.due(self.dir)
            printed.assert_called_once()
        output = json.loads(printed.call_args.args[0])["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "SessionStart")
        os.utime(self.dir / "reminded", (0, 0))
        with mock.patch("builtins.print") as printed, mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "cli"}):
            retro.due(self.dir)
            printed.assert_called_once()


if __name__ == "__main__":
    unittest.main()
