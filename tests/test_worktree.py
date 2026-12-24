"""skills/dev-task 的槽位引擎的测试。

每个用例在临时目录里建一个主检出（repo/）和它旁边的槽位目录（repo.worktrees/），
以子进程从主检出或槽位运行仓库外的引擎脚本，与部署后的用法一致。
git 配置与用户的全局配置隔离，免得钩子、签名等设置影响结果。
"""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parent.parent / "skills" / "dev-task"
SCRIPT = SKILL / "scripts" / "worktree.py"

sys.path.insert(0, str(SCRIPT.parent))
import worktree  # noqa: E402

GITCONFIG = """\
[user]
\tname = Test
\temail = test@example.com
[init]
\tdefaultBranch = main
[core]
\tautocrlf = false
[commit]
\tgpgsign = false
[protocol "file"]
\tallow = always
"""

CHANGELOG_BASE = """\
# Changelog

## [Unreleased]

- fix one

## [1.0.0] - 2026-01-01

- initial
"""

# 分支在 Unreleased 下加一条
CHANGELOG_BRANCH = CHANGELOG_BASE.replace("- fix one\n", "- fix one\n- feature two\n")

# main 在分支拉出之后发了 1.1.0
CHANGELOG_RELEASED = CHANGELOG_BASE.replace(
    "## [Unreleased]\n", "## [Unreleased]\n\n## [1.1.0] - 2026-02-01\n"
)

FEATURE_DOC = """\
---
code:
  - src/pos/**
  - "tools/*.py"  # helpers
---

# Positioning
"""

# 任何改动都触发、且必定失败的合入检查
FAILING_CHECK_CONFIG = """\
import sys

from worktree import Check


def select_project_checks(here, paths):
    return [
        Check(name="failing check", commands=[[sys.executable, "-c", "raise SystemExit(1)"]])
    ]
"""

# 合入检查改动了工作树：main 上 a.txt 与分支不同，槽位因此切不回任务分支
DIRTYING_CHECK_CONFIG = """\
import sys

from worktree import Check


def select_project_checks(here, paths):
    code = "open('a.txt', 'w').write('formatted\\\\n')"
    return [Check(name="formatter", commands=[[sys.executable, "-c", code]])]
"""

# 模拟语言项目的 worktree_config.py：src/ 改动触发环境校验与测试命令
PROJECT_CHECK_CONFIG = """\
import os
import re
import sys

from worktree import Check, Die

BUILD_PATHS = re.compile(r"^src/")


def require_env():
    if os.environ.get("TEST_TOOLCHAIN_READY") != "1":
        raise Die("toolchain environment is not ready")


def select_project_checks(here, paths):
    if any(BUILD_PATHS.match(p) for p in paths):
        return [
            Check(
                name="project check",
                commands=[[sys.executable, "-c", "pass"]],
                check_env=require_env,
            )
        ]
    return []
"""


def same_path(a, b):
    def norm(p):
        return os.path.normcase(os.path.realpath(p))

    return norm(a) == norm(b)


def rmtree(path):
    def make_writable_and_retry(func, p, _):
        # git 的对象文件是只读的，Windows 上要先去掉只读属性才能删除
        os.chmod(p, stat.S_IWRITE)
        func(p)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=make_writable_and_retry)
    else:
        shutil.rmtree(path, onerror=make_writable_and_retry)


def dead_pid():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="worktree-test-")))
        self.addCleanup(rmtree, self.root)
        gitconfig = self.root / "gitconfig"
        gitconfig.write_text(GITCONFIG, encoding="utf-8")
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("GIT_") and k != "TEST_TOOLCHAIN_READY"
        }
        self.env.update(
            GIT_CONFIG_GLOBAL=str(gitconfig),
            GIT_CONFIG_NOSYSTEM="1",
            PYTHONIOENCODING="utf-8",
        )
        self.main = self.root / "repo"
        self.slots = self.root / "repo.worktrees"
        self.main.mkdir()
        self.git(self.main, "init", "--quiet")
        # .gitignore 只写 take 要求的那一行：引擎不能依赖仓库为它做的其他准备
        self.commit(
            self.main,
            "chore: initial",
            {"a.txt": "one\ntwo\nthree\n", ".gitignore": "/scratch/\n"},
        )

    # ---- 辅助 ----

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def git(self, cwd, *args):
        result = subprocess.run(
            ["git", *args],
            cwd=cwd,
            check=False,
            env=self.env,
            capture_output=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, f"git {args}: {result.stderr}")
        return result.stdout.strip()

    def commit(self, cwd, message, files=None):
        for name, text in (files or {}).items():
            self.write(Path(cwd) / name, text)
        self.git(cwd, "add", "-A")
        self.git(cwd, "commit", "--quiet", "-m", message)
        return self.git(cwd, "rev-parse", "HEAD")

    def wt(self, *args, cwd=None, extra_env=None):
        cwd = cwd or self.main
        env = {**self.env, **extra_env} if extra_env else self.env
        # 不加 -B，见 load_project_checks
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=cwd,
            check=False,
            env=env,
            capture_output=True,
            encoding="utf-8",
        )

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_exit(self, result, code, text):
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertIn(text, result.stderr)

    def take(self, branch):
        result = self.wt("take", branch)
        self.assert_ok(result)
        return Path(result.stdout.strip())

    def add(self, *args):
        result = self.wt("add", *args)
        self.assert_ok(result)
        return Path(result.stdout.strip())

    def branch_of(self, slot):
        return self.git(slot, "branch", "--show-current")

    def head(self, cwd, rev="HEAD"):
        return self.git(cwd, "rev-parse", rev)

    def state_dir(self, slot):
        return (
            Path(self.git(slot, "rev-parse", "--absolute-git-dir")) / "worktree-merge"
        )

    def merge_lock(self):
        return self.main / ".git" / "worktree-merge.lock"

    def status_line(self, slot_name):
        result = self.wt("status")
        self.assert_ok(result)
        for line in result.stdout.splitlines():
            if line.split()[:1] == [slot_name]:
                return line
        self.fail(f"slot {slot_name} not in status:\n{result.stdout}")


class TakeAndAddTest(Sandbox):
    def test_take_adds_a_slot_and_branches_from_main(self):
        slot = self.take("feat-a")

        self.assertTrue(same_path(slot, self.slots / "1"))
        self.assertEqual(self.branch_of(slot), "feat-a")
        self.assertEqual(self.head(slot), self.head(self.main, "main"))

    def test_task_records_leave_a_slot_idle(self):
        slot = self.add()

        self.write(slot / "scratch" / "tasks" / "t1" / "task.md", "x\n")

        self.assertIn(" idle ", self.status_line("1"))

    def test_take_needs_scratch_ignored_on_main(self):
        self.git(self.main, "rm", "--quiet", ".gitignore")
        self.git(self.main, "commit", "--quiet", "-m", "chore: drop gitignore")
        # 槽位从 main 检出，主检出里没提交的 .gitignore 管不到它
        self.write(self.main / ".gitignore", "/scratch/\n")

        result = self.wt("take", "feat-a")

        self.assert_exit(result, 1, "/scratch/")
        self.assertEqual(self.git(self.main, "branch", "--list", "feat-a"), "")
        self.assertIn(" idle ", self.status_line("1"))

    def test_runs_from_a_subdirectory_of_the_main_checkout(self):
        sub = self.main / "deep" / "er"
        sub.mkdir(parents=True)

        result = self.wt("take", "feat-a", cwd=sub)

        self.assert_ok(result)
        self.assertTrue(same_path(result.stdout.strip(), self.slots / "1"))

    def test_refuses_a_repo_without_main(self):
        self.git(self.main, "branch", "--quiet", "-m", "main", "master")

        self.assert_exit(self.wt("take", "feat-a"), 1, "no local main branch")
        self.assertFalse(self.slots.exists())

    def test_take_reuses_an_idle_slot(self):
        first = self.add()

        slot = self.take("feat-a")

        self.assertTrue(same_path(slot, first))
        self.assertFalse((self.slots / "2").exists())

    def test_take_skips_busy_slots(self):
        self.take("feat-a")  # 1：在分支上
        dirty = self.add()  # 2：分离但有未跟踪文件
        self.write(dirty / "junk.txt", "x\n")
        merging = self.add()  # 3：分离、干净，但在合入中
        self.state_dir(merging).mkdir()

        result = self.wt("take", "feat-b")

        self.assert_exit(result, 1, "add --force")
        self.assertIn(" busy ", self.status_line("1"))
        self.assertIn(" busy ", self.status_line("2"))
        self.assertIn(" merging ", self.status_line("3"))

    def test_take_adds_a_slot_when_none_is_idle(self):
        self.take("feat-a")

        slot = self.take("feat-b")

        self.assertTrue(same_path(slot, self.slots / "2"))

    def test_take_refuses_when_slots_are_full(self):
        for name in ("feat-a", "feat-b", "feat-c"):
            self.take(name)

        result = self.wt("take", "feat-d")

        self.assert_exit(result, 1, "add --force")
        self.assertFalse((self.slots / "4").exists())
        self.assertEqual(self.git(self.main, "branch", "--list", "feat-d"), "")

    def test_add_respects_the_limit_unless_forced(self):
        for _ in range(3):
            self.add()

        self.assert_exit(self.wt("add"), 1, "--force")

        slot = self.add("--force")
        self.assertTrue(same_path(slot, self.slots / "4"))

    def test_add_named_slot(self):
        slot = self.add("spare")

        self.assertTrue(same_path(slot, self.slots / "spare"))
        self.assert_exit(self.wt("add", "spare"), 1, "already exists")

    def test_take_validates_the_branch_name(self):
        self.assert_exit(self.wt("take", "feat/a"), 1, "'/'")
        self.assert_exit(self.wt("take", "bad..name"), 1, "invalid branch name")
        self.assert_exit(self.wt("take", "main"), 1, "already exists")
        self.assertFalse(self.slots.exists())

    def test_add_initializes_submodules(self):
        sub = self.root / "sub"
        sub.mkdir()
        self.git(sub, "init", "--quiet")
        self.commit(sub, "init", {"lib.txt": "lib\n"})
        self.git(self.main, "submodule", "--quiet", "add", str(sub), "sub")
        self.git(self.main, "commit", "--quiet", "-m", "chore: add sub")

        slot = self.add()

        self.assertTrue((slot / "sub" / "lib.txt").is_file())
        self.assertIn(" idle ", self.status_line("1"))


class MergeTest(Sandbox):
    def start_task(self, branch="feat-a", files=None, message="feat(a): add b"):
        slot = self.take(branch)
        self.commit(slot, message, files or {"b.txt": "b\n"})
        return slot

    def conflict(self):
        """槽位和 main 改同一行，合入停在冲突上。"""
        slot = self.start_task(files={"a.txt": "one\nTWO-branch\nthree\n"})
        self.commit(self.main, "fix: main", {"a.txt": "one\nTWO-main\nthree\n"})
        result = self.wt("merge", "-m", "merge(a): change two", cwd=slot)
        self.assert_exit(result, 3, "a.txt")
        return slot

    def test_merge_fast_forwards_main_to_a_merge_commit(self):
        old_main = self.head(self.main, "main")
        slot = self.start_task()
        tip = self.head(slot)

        result = self.wt("merge", "-m", "merge(a): add b", "-m", "why", cwd=slot)

        self.assert_ok(result)
        merge = self.head(self.main, "main")
        self.assertEqual(self.git(self.main, "rev-parse", "HEAD^1"), old_main)
        self.assertEqual(self.git(self.main, "rev-parse", "HEAD^2"), tip)
        message = self.git(self.main, "log", "-1", "--format=%B")
        self.assertTrue(message.startswith("merge(a): add b\n\nwhy\n"), message)
        self.assertIn("Merge-Check: none", message)
        self.assertTrue((self.main / "b.txt").is_file())
        self.assertEqual(self.git(self.main, "branch", "--list", "feat-a"), "")
        self.assertEqual(self.head(slot), merge)
        self.assertIn(" idle ", self.status_line("1"))
        self.assertFalse(self.merge_lock().exists())
        self.assertFalse(self.state_dir(slot).exists())

    def test_merge_keeps_the_task_record(self):
        slot = self.start_task()
        record = slot / "scratch" / "tasks" / "feat-a" / "task.md"
        self.write(record, "x\n")

        self.assert_ok(self.wt("merge", "-m", "merge(a): add b", cwd=slot))

        self.assertTrue(record.is_file())

    def test_merge_checks_the_title_and_scope(self):
        slot = self.start_task()

        self.assert_exit(self.wt("merge", "-m", "feat: x", cwd=slot), 1, "merge(scope)")
        self.assert_exit(
            self.wt("merge", "-m", "merge(b): x", cwd=slot), 1, "they use: a"
        )
        self.assertEqual(self.branch_of(slot), "feat-a")
        self.assertFalse(self.merge_lock().exists())

    def test_branch_named_like_a_directory(self):
        self.commit(self.main, "docs: add docs", {"docs/a.md": "a\n"})
        slot = self.start_task(branch="docs", files={"docs/a.md": "b\n"})

        self.assert_ok(self.wt("merge", "-m", "merge(a): change docs", cwd=slot))

    def test_any_scope_when_no_commit_has_one(self):
        slot = self.start_task(message="docs: add b")

        self.assert_ok(self.wt("merge", "-m", "merge(docs): add b", cwd=slot))

    def test_merge_runs_only_in_a_slot(self):
        self.start_task()

        self.assert_exit(self.wt("merge", "-m", "merge(a): x"), 1, "not in the main")

    def test_merge_needs_a_clean_main_checkout_on_main(self):
        slot = self.start_task()
        self.write(self.main / "a.txt", "changed\n")

        self.assert_exit(
            self.wt("merge", "-m", "merge(a): x", cwd=slot), 1, "uncommitted changes"
        )

        self.git(self.main, "checkout", "--quiet", "a.txt")
        self.git(self.main, "switch", "--quiet", "-c", "other")
        self.assert_exit(
            self.wt("merge", "-m", "merge(a): x", cwd=slot), 1, "not on main"
        )

    def test_conflict_pauses_and_continue_finishes(self):
        slot = self.conflict()
        self.assertTrue(self.state_dir(slot).is_dir())
        self.assertIn(" merging ", self.status_line("1"))
        holder = worktree.parse_holder(self.merge_lock().read_text("utf-8"))
        self.assertTrue(same_path(holder.note, slot))

        self.write(slot / "a.txt", "one\nTWO-both\nthree\n")
        self.git(slot, "add", "a.txt")
        result = self.wt("merge", "--continue", "-m", "kept both", cwd=slot)

        self.assert_ok(result)
        message = self.git(self.main, "log", "-1", "--format=%B")
        self.assertIn("kept both", message)
        self.assertIn("Conflicts: a.txt", message)
        self.assertIn("TWO-both", (self.main / "a.txt").read_text("utf-8"))
        self.assertFalse(self.merge_lock().exists())

    def test_continue_refuses_unresolved_files(self):
        slot = self.conflict()

        self.assert_exit(self.wt("merge", "--continue", cwd=slot), 3, "unresolved")

    def test_abort_returns_the_slot_to_its_branch(self):
        slot = self.conflict()
        old_main = self.head(self.main, "main")

        result = self.wt("merge", "--abort", cwd=slot)

        self.assert_ok(result)
        self.assertEqual(self.branch_of(slot), "feat-a")
        self.assertEqual(self.git(slot, "status", "--porcelain"), "")
        self.assertEqual(self.head(self.main, "main"), old_main)
        self.assertFalse(self.merge_lock().exists())
        self.assertFalse(self.state_dir(slot).exists())

    def test_continue_pauses_on_untracked_files(self):
        slot = self.conflict()
        self.write(slot / "a.txt", "one\nTWO-both\nthree\n")
        self.write(slot / "a.txt.orig", "left by a merge tool\n")
        self.git(slot, "add", "a.txt")

        self.assert_exit(self.wt("merge", "--continue", cwd=slot), 3, "a.txt.orig")

        (slot / "a.txt.orig").unlink()
        self.assert_ok(self.wt("merge", "--continue", cwd=slot))

    def test_continue_refuses_a_merge_committed_by_hand(self):
        slot = self.conflict()
        self.write(slot / "a.txt", "one\nTWO-both\nthree\n")
        self.git(slot, "add", "a.txt")
        self.git(slot, "commit", "--quiet", "--no-edit")

        self.assert_exit(self.wt("merge", "--continue", cwd=slot), 1, "merge --abort")
        self.assertTrue(self.state_dir(slot).is_dir())
        self.assert_ok(self.wt("merge", "--abort", cwd=slot))
        self.assertEqual(self.branch_of(slot), "feat-a")

    def test_continue_refuses_when_main_moved(self):
        slot = self.conflict()
        self.commit(self.main, "fix: more", {"c.txt": "c\n"})

        self.assert_exit(self.wt("merge", "--continue", cwd=slot), 1, "main moved")
        self.assert_ok(self.wt("merge", "--abort", cwd=slot))

    def test_paused_merge_keeps_its_lock(self):
        slot = self.conflict()
        holder = worktree.parse_holder(self.merge_lock().read_text("utf-8"))

        self.assertFalse(worktree.process_alive(holder.pid))
        self.assertFalse(worktree.merge_lock_stale(holder))

        self.assert_ok(self.wt("merge", "--abort", cwd=slot))
        self.assertTrue(worktree.merge_lock_stale(holder))

    def test_failed_check_leaves_main_unchanged(self):
        self.commit(
            self.main,
            "chore: add a failing check",
            {"tools/worktree_config.py": FAILING_CHECK_CONFIG},
        )
        old_main = self.head(self.main, "main")
        slot = self.start_task()

        result = self.wt("merge", "-m", "merge(a): add a", cwd=slot)

        self.assert_exit(result, 1, "failing check")
        self.assertEqual(self.head(self.main, "main"), old_main)
        self.assertEqual(self.branch_of(slot), "feat-a")
        self.assertFalse(self.merge_lock().exists())
        self.assertFalse(self.state_dir(slot).exists())

    def test_project_check_runs_commands_and_records_trailer(self):
        self.commit(
            self.main,
            "chore: add worktree config",
            {"tools/worktree_config.py": PROJECT_CHECK_CONFIG},
        )
        slot = self.start_task(files={"src/app.txt": "ok\n"})

        result = self.wt(
            "merge",
            "-m",
            "merge(a): add app",
            cwd=slot,
            extra_env={"TEST_TOOLCHAIN_READY": "1"},
        )

        self.assert_ok(result)
        message = self.git(self.main, "log", "-1", "--format=%B")
        self.assertIn("Merge-Check: project check", message)

    def test_project_check_env_fails_before_taking_lock(self):
        self.commit(
            self.main,
            "chore: add worktree config",
            {"tools/worktree_config.py": PROJECT_CHECK_CONFIG},
        )
        slot = self.start_task(files={"src/app.txt": "ok\n"})

        result = self.wt("merge", "-m", "merge(a): add app", cwd=slot)

        self.assert_exit(result, 1, "toolchain environment is not ready")
        self.assertEqual(self.branch_of(slot), "feat-a")
        self.assertFalse(self.merge_lock().exists())

    def test_moving_a_file_out_of_a_checked_path_still_triggers_project_check(self):
        self.commit(
            self.main,
            "chore: add config and src",
            {
                "tools/worktree_config.py": PROJECT_CHECK_CONFIG,
                "src/x.txt": "x\n",
            },
        )
        slot = self.take("feat-a")
        self.git(slot, "mv", "src/x.txt", "docs.txt")
        self.git(slot, "commit", "--quiet", "-m", "feat(a): move x")

        result = self.wt("merge", "-m", "merge(a): move x", cwd=slot)

        self.assert_exit(result, 1, "toolchain environment is not ready")

    def test_continue_checks_the_environment_before_committing(self):
        self.commit(
            self.main,
            "chore: add worktree config",
            {"tools/worktree_config.py": PROJECT_CHECK_CONFIG},
        )
        slot = self.start_task(files={"src/x.txt": "x = 1\n"})
        self.commit(self.main, "fix: main", {"src/x.txt": "x = 2\n"})
        result = self.wt(
            "merge",
            "-m",
            "merge(a): x",
            cwd=slot,
            extra_env={"TEST_TOOLCHAIN_READY": "1"},
        )
        self.assert_exit(result, 3, "src/x.txt")
        self.write(slot / "src" / "x.txt", "x = 3\n")
        self.git(slot, "add", "src/x.txt")

        result = self.wt("merge", "--continue", cwd=slot)

        self.assert_exit(result, 1, "toolchain environment is not ready")
        self.assertTrue(self.state_dir(slot).is_dir())
        self.assertIn("x = 3", (slot / "src" / "x.txt").read_text("utf-8"))

    def test_changelog_lines_stay_unreleased(self):
        self.commit(self.main, "docs: changelog", {"CHANGELOG.md": CHANGELOG_BASE})
        slot = self.start_task(files={"CHANGELOG.md": CHANGELOG_BRANCH})

        self.assert_ok(self.wt("merge", "-m", "merge(a): feature two", cwd=slot))

    def test_changelog_lines_moved_by_a_release_pause_the_merge(self):
        self.commit(self.main, "docs: changelog", {"CHANGELOG.md": CHANGELOG_BASE})
        slot = self.start_task(files={"CHANGELOG.md": CHANGELOG_BRANCH})
        self.commit(
            self.main,
            "chore: release 1.1.0",
            {"CHANGELOG.md": CHANGELOG_RELEASED},
        )

        result = self.wt("merge", "-m", "merge(a): feature two", cwd=slot)

        self.assert_exit(result, 3, "- feature two")
        fixed = CHANGELOG_RELEASED.replace(
            "## [Unreleased]\n", "## [Unreleased]\n\n- feature two\n"
        )
        self.write(slot / "CHANGELOG.md", fixed)
        self.git(slot, "add", "CHANGELOG.md")
        self.assert_ok(self.wt("merge", "--continue", cwd=slot))
        self.assertEqual((self.main / "CHANGELOG.md").read_text("utf-8"), fixed)

    def test_changelogs_in_subdirectories_are_checked_too(self):
        path = "apps/x/CHANGELOG.md"
        self.commit(self.main, "docs: changelog", {path: CHANGELOG_BASE})
        slot = self.start_task(files={path: CHANGELOG_BRANCH})
        self.commit(self.main, "chore: release 1.1.0", {path: CHANGELOG_RELEASED})

        result = self.wt("merge", "-m", "merge(a): feature two", cwd=slot)

        self.assert_exit(result, 3, f"{path}: - feature two")
        self.assert_ok(self.wt("merge", "--abort", cwd=slot))

    def start_documented_task(self, files):
        self.commit(
            self.main,
            "docs: add feature doc",
            {"docs/features/pos.md": FEATURE_DOC, "src/pos/a.c": "1\n", "src/b.c": "1\n"},
        )
        return self.start_task(files=files)

    def test_unchanged_docs_of_changed_code_refuse_the_merge(self):
        slot = self.start_documented_task({"src/pos/deep/new.c": "2\n"})

        result = self.wt("merge", "-m", "merge(a): x", cwd=slot)

        self.assert_exit(result, 1, "docs/features/pos.md\n    src/pos/deep/new.c")
        self.assertEqual(self.branch_of(slot), "feat-a")
        self.assertFalse(self.merge_lock().exists())
        self.commit(slot, "docs(a): x", {"docs/features/pos.md": FEATURE_DOC + "new\n"})
        self.assert_ok(self.wt("merge", "-m", "merge(a): x", cwd=slot))

    def test_moving_described_code_away_needs_its_doc_too(self):
        slot = self.start_documented_task({"b.txt": "b\n"})
        self.git(slot, "mv", "src/pos/a.c", "src/a.c")
        self.git(slot, "commit", "--quiet", "-m", "refactor(a): move")

        result = self.wt("merge", "-m", "merge(a): x", cwd=slot)

        self.assert_exit(result, 1, "src/pos/a.c")

    def test_docs_of_other_code_do_not_matter(self):
        slot = self.start_documented_task({"src/b.c": "2\n", "tools/sub/x.py": "x\n"})

        self.assert_ok(self.wt("merge", "-m", "merge(a): x", cwd=slot))

    def test_reason_for_an_unchanged_doc_survives_a_pause_into_the_commit(self):
        slot = self.start_documented_task({"src/pos/a.c": "2\n", "tools/x.py": "x\n"})
        self.commit(self.main, "fix: main", {"src/pos/a.c": "3\n"})
        reason = "docs/features/pos.md: pure rename: a = b"

        result = self.wt(
            "merge", "-m", "merge(a): x", "--docs-unchanged", reason, cwd=slot
        )

        self.assert_exit(result, 3, "src/pos/a.c")
        self.git(slot, "add", "src/pos/a.c")
        self.assert_ok(self.wt("merge", "--continue", cwd=slot))
        message = self.git(self.main, "log", "-1", "--format=%B")
        self.assertIn(f"\nDocs-Unchanged: {reason}", message)

    def test_reason_must_name_a_doc_the_merge_lists(self):
        slot = self.start_documented_task({"src/b.c": "2\n"})

        result = self.wt(
            "merge",
            "-m",
            "merge(a): x",
            "--docs-unchanged",
            "docs/features/pos.md: typo fix",
            cwd=slot,
        )

        self.assert_exit(result, 1, "needs no reason")
        self.assertFalse(self.merge_lock().exists())

    def test_code_list_the_merge_cannot_read_is_an_error(self):
        slot = self.start_task(
            files={"docs/x.md": "---\ncode: [src/**]\n---\n", "docs/y.md": "---\ncode: E42\n---\n"}
        )

        result = self.wt("merge", "-m", "merge(a): x", cwd=slot)
        self.assert_ok(result)

        slot = self.start_task(branch="feat-b", files={"src/x.c": "1\n"})
        result = self.wt("merge", "-m", "merge(a): x", cwd=slot)
        self.assert_exit(result, 1, "write code: as a list")
        self.assertIn("x.md", result.stderr)

    def test_a_tag_named_like_the_branch_or_main_is_ignored(self):
        old_main = self.head(self.main, "refs/heads/main")
        self.git(self.main, "switch", "--quiet", "-c", "side")
        self.commit(self.main, "chore: unrelated", {"tagged.txt": "x\n"})
        self.git(self.main, "tag", "feat-a")
        self.git(self.main, "tag", "main")
        self.git(self.main, "switch", "--quiet", "main")
        self.git(self.main, "branch", "--quiet", "-D", "side")
        slot = self.start_task()
        tip = self.head(slot)

        self.assert_ok(self.wt("merge", "-m", "merge(a): add b", cwd=slot))

        self.assertEqual(self.git(self.main, "rev-parse", "HEAD^1"), old_main)
        self.assertEqual(self.git(self.main, "rev-parse", "HEAD^2"), tip)
        self.assertTrue((self.main / "b.txt").is_file())
        self.assertFalse((self.main / "tagged.txt").exists())

    def test_continue_refuses_a_different_merge(self):
        slot = self.conflict()
        self.git(self.main, "switch", "--quiet", "-c", "other")
        self.commit(self.main, "feat(o): other", {"c.txt": "c\n"})
        self.git(self.main, "switch", "--quiet", "main")
        self.git(slot, "merge", "--abort")
        self.git(slot, "merge", "--quiet", "--no-ff", "--no-commit", "other")

        self.assert_exit(self.wt("merge", "--continue", cwd=slot), 1, "is not feat-a")
        self.assertFalse((self.main / "c.txt").exists())
        self.assert_ok(self.wt("merge", "--abort", cwd=slot))
        self.assertEqual(self.branch_of(slot), "feat-a")

    def test_merge_keeps_ignored_files_of_the_main_checkout(self):
        self.commit(
            self.main, "chore: ignore", {".gitignore": "/scratch/\nlocal.ini\n"}
        )
        self.write(self.main / "local.ini", "mine\n")
        old_main = self.head(self.main, "main")
        slot = self.start_task(
            files={".gitignore": "/scratch/\n", "local.ini": "default\n"}
        )

        result = self.wt("merge", "-m", "merge(a): track local.ini", cwd=slot)

        self.assert_exit(result, 1, "local.ini")
        self.assertEqual((self.main / "local.ini").read_text("utf-8"), "mine\n")
        self.assertEqual(self.head(self.main, "main"), old_main)
        self.assertEqual(self.branch_of(slot), "feat-a")
        self.assertFalse(self.merge_lock().exists())

    def test_loading_the_config_leaves_no_bytecode(self):
        self.commit(
            self.main,
            "chore: add worktree config",
            {"tools/worktree_config.py": PROJECT_CHECK_CONFIG},
        )
        slot = self.start_task(files={"src/app.txt": "ok\n"})

        result = self.wt(
            "merge",
            "-m",
            "merge(a): add app",
            cwd=slot,
            extra_env={"TEST_TOOLCHAIN_READY": "1"},
        )

        self.assert_ok(result)
        self.assertFalse((slot / "tools" / "__pycache__").exists())

    def test_check_that_blocks_the_way_back_keeps_the_merge_for_abort(self):
        self.commit(
            self.main,
            "chore: add a formatting check",
            {"tools/worktree_config.py": DIRTYING_CHECK_CONFIG},
        )
        slot = self.start_task()
        self.commit(self.main, "fix: main", {"a.txt": "one\nTWO-main\nthree\n"})

        result = self.wt("merge", "-m", "merge(a): add b", cwd=slot)

        self.assert_exit(result, 1, "merge --abort")
        self.assertIn(" merging ", self.status_line("1"))
        self.assertTrue(self.merge_lock().exists())
        self.git(slot, "checkout", "--", "a.txt")
        self.assert_ok(self.wt("merge", "--abort", cwd=slot))
        self.assertEqual(self.branch_of(slot), "feat-a")
        self.assertFalse(self.merge_lock().exists())

    def test_unpushed_submodule_commit_reaches_the_main_checkout(self):
        sub = self.root / "sub"
        sub.mkdir()
        self.git(sub, "init", "--quiet")
        self.commit(sub, "init", {"lib.txt": "lib\n"})
        self.git(self.main, "submodule", "--quiet", "add", str(sub), "sub")
        self.git(self.main, "commit", "--quiet", "-m", "chore: add sub")
        slot = self.take("feat-a")
        # 子模块提交只在槽位的子模块仓库里，没有推送到 sub
        new = self.commit(slot / "sub", "feat: more", {"lib.txt": "lib 2\n"})
        self.git(slot, "add", "sub")
        self.git(slot, "commit", "--quiet", "-m", "feat(a): bump sub")

        self.assert_ok(self.wt("merge", "-m", "merge(a): bump sub", cwd=slot))

        self.assertEqual(self.head(self.main / "sub"), new)
        self.assertEqual(self.git(self.main, "status", "--porcelain"), "")
        self.assertNotEqual(self.head(sub), new)

    def test_submodule_commit_missing_in_the_slot_comes_from_its_remote(self):
        sub = self.root / "sub"
        sub.mkdir()
        self.git(sub, "init", "--quiet")
        old_sub = self.commit(sub, "init", {"lib.txt": "lib\n"})
        self.git(self.main, "submodule", "--quiet", "add", str(sub), "sub")
        old = self.commit(self.main, "chore: add sub")
        # 主检出的子模块克隆在这个提交之前，槽位里没有这个子模块
        new_sub = self.commit(sub, "feat: more", {"lib.txt": "lib 2\n"})
        self.git(self.main, "update-index", "--cacheinfo", f"160000,{new_sub},sub")
        self.git(self.main, "commit", "--quiet", "-m", "chore: bump sub")
        new = self.head(self.main)

        missing = worktree.fetch_submodule_commits(
            self.main, self.root / "nowhere", old, new
        )

        self.assertEqual(missing, [])
        self.git(self.main / "sub", "cat-file", "-e", f"{new_sub}^{{commit}}")
        self.assertNotEqual(old_sub, new_sub)

    def test_leftover_unfinished_merge_state_does_not_block(self):
        slot = self.start_task()
        partial = self.state_dir(slot).with_name("worktree-merge.new")
        partial.mkdir()
        (partial / "title").write_text("x", encoding="utf-8")

        self.assertIn(" busy ", self.status_line("1"))
        self.assert_ok(self.wt("merge", "-m", "merge(a): add b", cwd=slot))
        self.assertFalse(partial.exists())

    def test_invalid_config_fails_fast(self):
        self.commit(
            self.main,
            "chore: broken config",
            {"tools/worktree_config.py": "select_project_checks = None\n"},
        )
        slot = self.start_task()

        result = self.wt("merge", "-m", "merge(a): add a", cwd=slot)

        self.assert_exit(result, 1, "must be callable")
        self.assertEqual(self.branch_of(slot), "feat-a")
        self.assertFalse(self.merge_lock().exists())


class LockTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="worktree-lock-"))
        self.addCleanup(rmtree, self.dir)
        self.lock = self.dir / "test.lock"

    def test_process_alive_does_not_signal_the_process(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.assertTrue(worktree.process_alive(child.pid))
            time.sleep(0.5)
            self.assertIsNone(child.poll())
        finally:
            child.kill()
            child.wait()
        self.assertFalse(worktree.process_alive(child.pid))

    def test_process_alive_for_this_process_and_a_dead_one(self):
        self.assertTrue(worktree.process_alive(os.getpid()))
        self.assertFalse(worktree.process_alive(dead_pid()))

    def test_acquire_records_the_holder(self):
        worktree.acquire_lock(self.lock, "slot-x", worktree.take_lock_stale)

        holder = worktree.parse_holder(self.lock.read_text("utf-8"))
        self.assertEqual((holder.pid, holder.note), (os.getpid(), "slot-x"))
        worktree.release_lock(self.lock)
        self.assertFalse(self.lock.exists())

    def test_permission_error_during_lock_handover_is_retried(self):
        create = os.open
        attempts = iter([PermissionError(), FileExistsError(), None])

        def transient_open(*args):
            error = next(attempts)
            if error:
                raise error
            return create(*args)

        with mock.patch.object(worktree, "read_text", side_effect=[PermissionError(), None]):
            with mock.patch.object(os, "open", transient_open):
                worktree.acquire_lock(self.lock, "me", worktree.take_lock_stale)
        self.assertEqual(worktree.parse_holder(self.lock.read_text("utf-8")).note, "me")

    def test_acquire_waits_for_a_live_holder(self):
        self.lock.write_text(f"{os.getpid()}|2026-01-01T00:00:00|other", "utf-8")
        thread = threading.Thread(
            target=worktree.acquire_lock,
            args=(self.lock, "me", worktree.take_lock_stale),
            kwargs={"poll": 0.05},
            daemon=True,
        )
        thread.start()
        time.sleep(0.3)
        self.assertTrue(thread.is_alive())

        worktree.release_lock(self.lock)
        thread.join(5)

        self.assertFalse(thread.is_alive())
        self.assertEqual(worktree.parse_holder(self.lock.read_text("utf-8")).note, "me")

    @unittest.skipUnless(
        sys.platform == "win32", "only Windows refuses to delete open files"
    )
    def test_release_waits_for_a_reader_to_close_the_lock(self):
        self.lock.write_text("1|2026-01-01T00:00:00|x", "utf-8")
        reader = open(self.lock, encoding="utf-8")  # noqa: SIM115
        threading.Timer(0.3, reader.close).start()

        worktree.release_lock(self.lock)

        self.assertFalse(self.lock.exists())

    def test_acquire_replaces_a_stale_lock(self):
        self.lock.write_text(f"{dead_pid()}|2026-01-01T00:00:00|gone", "utf-8")

        worktree.acquire_lock(self.lock, "me", worktree.take_lock_stale, poll=0.05)

        self.assertEqual(worktree.parse_holder(self.lock.read_text("utf-8")).note, "me")

    def test_acquire_replaces_an_old_unreadable_lock(self):
        # 建了文件、没写完内容就崩溃的持有者
        self.lock.write_text("", "utf-8")
        old = time.time() - 3600
        os.utime(self.lock, (old, old))

        worktree.acquire_lock(self.lock, "me", worktree.take_lock_stale, poll=0.05)

        self.assertEqual(worktree.parse_holder(self.lock.read_text("utf-8")).note, "me")

    def test_merge_lock_of_a_dead_holder_without_a_merge_is_stale(self):
        holder = worktree.Holder(pid=dead_pid(), since="", note=str(self.dir))

        self.assertTrue(worktree.merge_lock_stale(holder))


if __name__ == "__main__":
    unittest.main()
