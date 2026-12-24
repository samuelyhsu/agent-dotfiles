"""skills/dev-task 的槽位引擎的测试。

每个用例在临时目录里建一个主检出（repo/）和它旁边的槽位目录（repo.worktrees/），
以子进程从主检出或槽位运行仓库外的引擎脚本，与部署后的用法一致。
git 配置与用户的全局配置隔离，免得钩子、签名等设置影响结果。
"""

import json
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


def link_dir(link, target):
    """目录链接：Windows 上用不需要特殊权限的 Junction，其他系统用符号链接。"""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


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

    def borrow(self, *args, cwd=None):
        result = self.wt("borrow", *args, cwd=cwd)
        self.assert_ok(result)
        return Path(result.stdout.strip())

    def add_submodule(self):
        sub = self.root / "sub"
        sub.mkdir()
        self.git(sub, "init", "--quiet")
        self.commit(sub, "init", {"lib.txt": "lib\n"})
        self.git(self.main, "submodule", "--quiet", "add", str(sub), "sub")
        self.git(self.main, "commit", "--quiet", "-m", "chore: add sub")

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
        self.add_submodule()

        slot = self.add()

        self.assertTrue((slot / "sub" / "lib.txt").is_file())
        self.assertIn(" idle ", self.status_line("1"))


class BorrowTest(Sandbox):
    """任务名 ab 由 --for 给出；要用旧版本的用例先调用 second_commit。"""

    def second_commit(self, files=None):
        """main 前进一个提交，返回前一个提交。"""
        old = self.head(self.main)
        self.commit(self.main, "feat: change a", files or {"a.txt": "new\n"})
        return old

    def shared_data(self):
        """主检出里不进版本库的数据目录，常被链接进槽位。"""
        self.write(self.main / "data" / "real.csv", "precious\n")
        return self.main / "data"

    def assert_shared_data_intact(self):
        real = self.main / "data" / "real.csv"
        self.assertTrue(real.is_file(), "deleted through the link")
        self.assertEqual(real.read_text("utf-8"), "precious\n")

    def test_borrow_reuses_an_idle_slot_and_release_keeps_its_build_files(self):
        old = self.second_commit({"a.txt": "new\n", ".gitignore": "/scratch/\n/build/\n"})
        slot = self.add()
        self.write(slot / "build" / "cache.txt", "x\n")

        borrowed = self.borrow(old, "--for", "ab")

        self.assertTrue(same_path(borrowed, slot))
        self.assertEqual(self.head(slot), old)
        self.assertFalse((self.slots / "2").exists())

        self.assert_ok(self.wt("release", "--for", "ab"))

        self.assertIn(" idle ", self.status_line("1"))
        self.assertEqual(self.head(slot), self.head(self.main, "main"))
        self.assertTrue((slot / "build" / "cache.txt").is_file())

    def test_without_an_idle_slot_a_temporary_one_is_added_past_the_limit(self):
        for name in ("feat-a", "feat-b", "feat-c"):
            self.take(name)

        borrowed = self.borrow("main", "--for", "ab")

        self.assertTrue(same_path(borrowed, self.slots / "4"))
        self.write(borrowed / "scratch" / "build.log", "x\n")
        self.assert_ok(self.wt("release", "--for", "ab"))
        self.assertFalse(borrowed.exists())
        self.assertNotIn("repo.worktrees/4", self.git(self.main, "worktree", "list"))
        self.assertEqual(sorted(p.name for p in self.slots.iterdir()), ["1", "2", "3"])

    def test_temporary_slots_leave_the_limit_to_the_others(self):
        self.borrow("main", "--for", "ab")

        for name in ("feat-a", "feat-b", "feat-c"):
            self.take(name)

    def test_release_removes_the_slots_directory_it_leaves_empty(self):
        self.borrow("main", "--for", "ab")

        self.assert_ok(self.wt("release", "--for", "ab"))

        self.assertFalse(self.slots.exists())

    def test_a_borrowed_slot_is_not_handed_out_again(self):
        self.add()
        first = self.borrow("main", "--for", "ab")

        second = self.borrow("main", "--for", "other")
        taken = self.take("feat-a")

        self.assertEqual(len({first, second, taken}), 3)
        self.assert_ok(self.wt("release", "--for", "ab"))
        self.assertIn(" idle ", self.status_line("1"))
        self.assertIn(" borrowed ", self.status_line("2"))

    def test_status_points_out_a_borrow_whose_task_is_gone(self):
        record = self.main / "scratch" / "tasks" / "ab"
        record.mkdir(parents=True)
        self.borrow("main", "--for", "ab")

        self.assertIn(" borrowed ", self.status_line("1"))
        output = self.wt("status").stdout
        self.assertIn("for ab since", output)
        self.assertNotIn("release --for ab", output)

        record.rmdir()
        self.assertIn("release --for ab", self.wt("status").stdout)

    def test_the_task_defaults_to_the_branch_of_the_slot(self):
        self.assert_exit(self.wt("borrow", "main"), 1, "--for")
        self.assert_exit(self.wt("release"), 1, "--for")
        slot = self.take("feat-a")

        borrowed = self.borrow("HEAD", cwd=slot)

        output = self.wt("status").stdout
        self.assertIn("for feat-a since", output)
        self.assertNotIn("release --for feat-a", output)
        self.assert_ok(self.wt("release", cwd=slot))
        self.assertFalse(borrowed.exists())

    def test_borrow_refuses_what_is_not_a_commit(self):
        self.assert_exit(self.wt("borrow", "nope", "--for", "ab"), 1, "not a commit")
        self.assertFalse(self.slots.exists())

    def test_release_with_nothing_borrowed_does_nothing(self):
        self.add()

        self.assert_ok(self.wt("release", "--for", "ab"))

        self.assertIn(" idle ", self.status_line("1"))

    def test_merge_releases_what_the_task_borrowed(self):
        self.add("spare")
        slot = self.take("feat-a")
        self.commit(slot, "feat(a): add b", {"b.txt": "b\n"})
        reused = self.add("other")
        self.borrow("main", cwd=slot)
        temporary = self.borrow("main", cwd=slot)
        kept = self.borrow("main", "--for", "ab")

        self.assert_ok(self.wt("merge", "-m", "merge(a): add b", cwd=slot))

        self.assertIn(" idle ", self.status_line(reused.name))
        self.assertFalse(temporary.exists())
        self.assertIn(" borrowed ", self.status_line(kept.name))

    def test_unsaved_work_in_a_borrowed_slot_does_not_fail_the_merge(self):
        slot = self.take("feat-a")
        self.commit(slot, "feat(a): add b", {"b.txt": "b\n"})
        borrowed = self.borrow("main", cwd=slot)
        self.write(borrowed / "a.txt", "patched\n")

        result = self.wt("merge", "-m", "merge(a): add b", cwd=slot)

        self.assert_ok(result)
        self.assertIn("a.txt", result.stderr)
        self.assertIn("release --for feat-a", result.stderr)
        self.assertTrue((self.main / "b.txt").is_file())
        self.assertTrue(borrowed.exists())

    def test_release_keeps_unsaved_work_unless_discarded(self):
        def change(slot):
            self.write(slot / "a.txt", "patched\n")

        def add_file(slot):
            self.write(slot / "notes.txt", "x\n")

        def commit(slot):
            self.commit(slot, "try something", {"c.txt": "c\n"})

        for reuse in (True, False):
            for make, shown in ((change, "a.txt"), (add_file, "notes.txt"), (commit, "try")):
                with self.subTest(reuse=reuse, unsaved=shown):
                    if reuse:
                        self.add()
                    slot = self.borrow("main", "--for", "ab")
                    make(slot)

                    self.assert_exit(self.wt("release", "--for", "ab"), 1, shown)
                    self.assertIn(" borrowed ", self.status_line("1"))

                    self.assert_ok(self.wt("release", "--for", "ab", "--discard"))
                    if reuse:
                        self.assertIn(" idle ", self.status_line("1"))
                        self.assertEqual(self.head(slot), self.head(self.main, "main"))
                        self.git(self.main, "worktree", "remove", str(slot))
                    else:
                        self.assertFalse(slot.exists())

    def test_work_on_a_branch_is_not_unsaved(self):
        slot = self.borrow("main", "--for", "ab")
        self.git(slot, "switch", "--quiet", "-c", "keep-me")
        tip = self.commit(slot, "try something", {"c.txt": "c\n"})

        self.assert_ok(self.wt("release", "--for", "ab"))

        self.assertFalse(slot.exists())
        self.assertEqual(self.head(self.main, "keep-me"), tip)

    def test_deleting_a_slot_leaves_the_targets_of_its_links_alone(self):
        self.commit(self.main, "chore: ignore data", {".gitignore": "/scratch/\n/data/\n"})
        data = self.shared_data()
        slot = self.borrow("main", "--for", "ab")
        link_dir(slot / "data", data)
        (slot / "scratch").mkdir()
        link_dir(slot / "scratch" / "nested", data)

        self.assert_ok(self.wt("release", "--for", "ab"))

        self.assertFalse(slot.exists())
        self.assert_shared_data_intact()

    def test_a_link_in_the_way_of_main_is_not_followed(self):
        # 基线还没有 data/：把主检出的链接过去用，而 main 已经跟踪了它
        old = self.second_commit({"data/real.csv": "committed\n"})
        self.write(self.main / "data" / "real.csv", "precious\n")
        self.add()
        slot = self.borrow(old, "--for", "ab")
        self.write(self.main / ".git" / "info" / "exclude", "/data\n")
        link_dir(slot / "data", self.main / "data")

        self.assert_exit(self.wt("release", "--for", "ab"), 1, "in the way")
        self.assert_shared_data_intact()

        self.assert_ok(self.wt("release", "--for", "ab", "--discard"))
        self.assert_shared_data_intact()
        self.assertEqual((slot / "data" / "real.csv").read_text("utf-8"), "committed\n")
        self.assertIn(" idle ", self.status_line("1"))

    def test_a_link_replacing_a_tracked_folder_is_not_written_through(self):
        # 让基线用主检出的那份数据：把已跟踪的目录换成链接
        self.commit(self.main, "feat: track data", {"data/real.csv": "old\n"})
        old = self.second_commit({"data/real.csv": "committed\n"})
        data = self.shared_data()
        self.write(data / "extra.csv", "untracked\n")
        self.add()
        slot = self.borrow(old, "--for", "ab")
        rmtree(slot / "data")
        link_dir(slot / "data", data)

        self.assertEqual(self.wt("release", "--for", "ab").returncode, 1)
        self.assert_ok(self.wt("release", "--for", "ab", "--discard"))

        self.assert_shared_data_intact()
        self.assertTrue((data / "extra.csv").is_file())
        self.assertEqual((slot / "data" / "real.csv").read_text("utf-8"), "committed\n")
        self.assertIn(" idle ", self.status_line("1"))

    def test_borrow_leaves_a_slot_alone_with_a_link_over_a_tracked_folder(self):
        old = self.commit(self.main, "feat: track data", {"data/real.csv": "old\n"})
        self.commit(self.main, "feat: new data", {"data/real.csv": "precious\n"})
        slot = self.add()
        rmtree(slot / "data")
        link_dir(slot / "data", self.main / "data")

        borrowed = self.borrow(old, "--for", "ab")

        self.assertFalse(same_path(borrowed, slot))
        self.assert_shared_data_intact()

    def test_borrow_leaves_a_slot_alone_whose_ignored_files_it_would_overwrite(self):
        old = self.commit(self.main, "feat: track data", {"data/real.csv": "old\n"})
        self.git(self.main, "rm", "--quiet", "-r", "data")
        self.commit(self.main, "chore: ignore data", {".gitignore": "/scratch/\n/data/\n"})
        data = self.shared_data()
        slot = self.add()
        link_dir(slot / "data", data)

        borrowed = self.borrow(old, "--for", "ab")

        self.assertFalse(same_path(borrowed, slot))
        self.assert_shared_data_intact()
        self.assertIn(" idle ", self.status_line("1"))

    def test_files_only_newer_versions_ignore_are_not_unsaved_work(self):
        self.git(self.main, "rm", "--quiet", ".gitignore")
        self.git(self.main, "commit", "--quiet", "-m", "chore: drop gitignore")
        old = self.second_commit({".gitignore": "/scratch/\n/build/\n"})
        slot = self.add()
        record = slot / "scratch" / "tasks" / "earlier" / "task.md"
        self.write(record, "x\n")
        self.borrow(old, "--for", "ab")
        self.write(slot / "build" / "out.txt", "x\n")

        self.assert_ok(self.wt("release", "--for", "ab"))
        self.assertIn(" idle ", self.status_line("1"))

        self.borrow(old, "--for", "ab")
        self.write(slot / "notes.txt", "x\n")
        self.assert_ok(self.wt("release", "--for", "ab", "--discard"))
        self.assertFalse((slot / "notes.txt").exists())
        self.assertTrue(record.is_file())

    def test_borrow_across_a_change_of_submodules(self):
        before = self.head(self.main)
        self.add_submodule()
        slot = self.add()

        self.borrow(before, "--for", "ab")
        temporary = self.borrow("main", "--for", "ab")
        self.assertTrue((temporary / "sub" / "lib.txt").is_file())

        self.assert_ok(self.wt("release", "--for", "ab"))

        self.assertIn(" idle ", self.status_line("1"))
        self.assertTrue((slot / "sub" / "lib.txt").is_file())
        self.assertFalse(temporary.exists())

    def test_unsaved_work_in_a_submodule_counts(self):
        self.add_submodule()
        slot = self.add()
        self.borrow("main", "--for", "ab")
        self.write(slot / "sub" / "lib.txt", "patched\n")

        self.assert_exit(self.wt("release", "--for", "ab"), 1, "sub")

        self.assert_ok(self.wt("release", "--for", "ab", "--discard"))
        self.assertIn(" idle ", self.status_line("1"))
        self.assertEqual((slot / "sub" / "lib.txt").read_text("utf-8"), "lib\n")

    @unittest.skipUnless(sys.platform == "win32", "only Windows locks open files")
    def test_a_slot_in_use_is_left_whole_and_can_be_released_later(self):
        slot = self.borrow("main", "--for", "ab")
        self.write(slot / "scratch" / "app.log", "x\n")

        with open(slot / "scratch" / "app.log", encoding="utf-8"):
            self.assert_exit(self.wt("release", "--for", "ab"), 1, "in use")
            self.assertTrue((slot / "a.txt").is_file())
            self.assertIn(" borrowed ", self.status_line("1"))

        self.assert_ok(self.wt("release", "--for", "ab"))
        self.assertFalse(slot.exists())

    def test_release_does_not_trust_a_removal_prefix(self):
        file = self.slots / ".removing-7-1" / "keep.txt"
        self.write(file, "mine\n")
        self.assert_ok(self.wt("release", "--for", "not-borrowed"))
        self.assertEqual(file.read_text("utf-8"), "mine\n")

    def marker(self, slot):
        return self.state_dir(slot).parent / worktree.BORROW_FILE

    def test_release_finishes_an_interrupted_removal(self):
        slot = self.borrow("HEAD", "--for", "ab")
        record = worktree.read_borrow(slot)
        repo = worktree.Repo(self.main, self.main, self.main / ".git")
        with mock.patch.dict(os.environ, self.env, clear=True):
            with mock.patch.object(worktree, "delete_path", side_effect=worktree.Die("busy")):
                self.assertTrue(worktree.release_task(repo, "ab"))
        self.assertFalse(slot.exists())
        trash = self.slots / (worktree.REMOVING_PREFIX + record.borrow_id)
        self.assertTrue(trash.is_dir())
        self.assertIn("unfinished removal", self.wt("status").stdout)
        self.assert_ok(self.wt("release", "--for", "other"))
        self.assertTrue(trash.exists())
        self.assert_ok(self.wt("release", "--for", "ab"))
        self.assertFalse(trash.exists())

    def test_locked_slot_is_not_renamed_and_can_be_released_after_unlock(self):
        slot = self.borrow("HEAD", "--for", "ab")
        self.git(self.main, "worktree", "lock", str(slot))
        for _ in range(2):
            self.assert_exit(self.wt("release", "--for", "ab"), 1, "locked")
            self.assertTrue(self.marker(slot).is_file())
            self.assertEqual(list(self.slots.iterdir()), [slot])
        self.git(self.main, "worktree", "unlock", str(slot))
        self.assert_ok(self.wt("release", "--for", "ab"))
        self.assertEqual(self.borrow("HEAD", "--for", "other"), slot)

    def test_failed_unregister_restores_the_checkout_and_registration(self):
        slot = self.borrow("HEAD", "--for", "ab")
        repo = worktree.Repo(self.main, self.main, self.main / ".git")
        run_git = worktree.git

        def refuse_remove(path, *args):
            if args[:2] == ("worktree", "remove"):
                raise worktree.Die("cannot unregister")
            return run_git(path, *args)

        with mock.patch.dict(os.environ, self.env, clear=True):
            with mock.patch.object(worktree, "git", refuse_remove):
                self.assertIn("cannot unregister", str(worktree.release_task(repo, "ab")))
        self.assertTrue(self.marker(slot).is_file())
        self.assertEqual(self.head(slot), self.head(self.main))
        self.assert_ok(self.wt("release", "--for", "ab"))

    def test_truncated_or_invalid_markers_never_authorize_removal(self):
        slot = self.add()
        self.borrow("HEAD", "--for", "ab")
        marker = self.marker(slot)
        data = json.loads(marker.read_text("utf-8"))
        for invalid in (
            "{", "null", json.dumps(dict(data, temporary="false")),
            json.dumps(dict(data, temporary=True)), json.dumps(dict(data, slot="another")),
            json.dumps(dict(data, borrow_id="..")),
        ):
            with self.subTest(value=invalid[:20]):
                self.write(marker, invalid)
                result = self.wt("release", "--for", "ab", "--discard")
                self.assert_exit(result, 1, "invalid borrow")
                self.assertNotIn("Traceback", result.stderr)
                self.assertTrue(slot.exists())
                self.assertIn("invalid borrow", self.wt("status").stdout)
        self.write(marker, json.dumps(data))
        self.assert_ok(self.wt("release", "--for", "ab"))
        self.assertIn(" idle ", self.status_line(slot.name))

    def test_missing_borrow_marker_does_not_free_the_slot(self):
        slot = self.borrow("main", "--for", "ab")
        marker = self.marker(slot)
        original = marker.read_bytes()
        marker.unlink()
        self.assertIn("missing", self.status_line(slot.name))
        self.assert_exit(self.wt("release", "--for", "ab"), 1, "invalid borrow")
        self.assert_exit(self.wt("take", "new-task"), 1, "invalid borrow")
        self.assertTrue(slot.is_dir())
        marker.write_bytes(original)
        self.assert_ok(self.wt("release", "--for", "ab"))

    def test_corrupt_unrelated_marker_is_only_a_warning_after_merge(self):
        task = self.take("tenant")
        self.commit(task, "feat(a): add b", {"b.txt": "b\n"})
        broken = self.borrow("main", "--for", "other")
        valid = self.borrow("main", cwd=task)
        self.write(self.marker(broken), "{")
        result = self.wt("merge", "-m", "merge(a): add b", cwd=task)
        self.assert_ok(result)
        self.assertIn("warning:", result.stderr)
        self.assertIn("invalid borrow", result.stderr)
        self.assertTrue(broken.exists())
        self.assertFalse(valid.exists())
        self.assertTrue((self.main / "b.txt").exists())

    def test_borrow_uses_the_branch_when_a_tag_has_its_name(self):
        old = self.second_commit()
        self.git(self.main, "tag", "main", old)
        self.assertEqual(self.head(self.borrow("main", "--for", "ab")), self.head(self.main))
        for rev in ("main~1", "HEAD^", "refs/tags/main"):
            self.assertEqual(self.head(self.borrow(rev, "--for", "ab")), old)

    def test_a_later_task_cannot_inherit_leftover_borrows(self):
        slot = self.take("tenant")
        self.commit(slot, "feat(a): add b", {"b.txt": "b\n"})
        old = self.borrow("HEAD", cwd=slot)
        self.write(old / "a.txt", "keep\n")
        self.assert_ok(self.wt("merge", "-m", "merge(a): add b", cwd=slot))
        self.assert_exit(self.wt("take", "tenant"), 1, "still borrowed")
        self.assert_exit(self.wt("borrow", "HEAD", "--for", "tenant"), 1, "still borrowed")
        self.assertEqual((old / "a.txt").read_text("utf-8"), "keep\n")
        self.assert_ok(self.wt("release", "--for", "tenant", "--discard"))
        self.take("tenant")

    def test_release_reads_ownership_after_locking(self):
        slot = self.borrow("HEAD", "--for", "ab")
        repo = worktree.Repo(self.main, self.main, self.main / ".git")
        acquire = worktree.acquire_lock

        def interleave(*args, **kwargs):
            self.assert_ok(self.wt("release", "--for", "ab"))
            self.assertEqual(self.borrow("HEAD", "--for", "other"), slot)
            self.write(slot / "other.patch", "keep\n")
            acquire(*args, **kwargs)

        with mock.patch.dict(os.environ, self.env, clear=True):
            with mock.patch.object(worktree, "acquire_lock", interleave):
                self.assertEqual(worktree.release_task(repo, "ab"), [])
        self.assertEqual((slot / "other.patch").read_text("utf-8"), "keep\n")
        self.assertEqual(worktree.read_borrow(slot).task, "other")

    def test_new_file_under_a_preexisting_directory_is_unsaved(self):
        self.second_commit({".gitignore": "/scratch/\n/build/\n"})
        slot = self.add()
        cache = slot / "build/cache"
        self.write(cache, "keep\n")
        self.second_commit({".gitignore": "/scratch/\n"})
        self.assertEqual(self.borrow("main", "--for", "ab"), slot)
        patch = slot / "build/new.patch"
        self.write(patch, "unsaved\n")
        self.assert_exit(self.wt("release", "--for", "ab"), 1, "new.patch")
        self.assertEqual(patch.read_text("utf-8"), "unsaved\n")
        self.assertEqual(cache.read_text("utf-8"), "keep\n")
        self.assertNotEqual(self.wt("release", "--for", "ab", "--discard").returncode, 0)
        self.assertTrue(cache.is_file())
        self.assertFalse(patch.exists())
        self.assertTrue(self.marker(slot).exists())

    def test_submodule_ignore_cannot_hide_local_work(self):
        self.add_submodule()
        slot = self.borrow("HEAD", "--for", "ab")
        self.git(slot, "config", "submodule.sub.ignore", "all")
        self.write(slot / "sub/lib.txt", "patch\n")
        self.assertEqual(self.git(slot, "status", "--porcelain"), "")
        self.assert_exit(self.wt("release", "--for", "ab"), 1, "sub")
        self.assertEqual((slot / "sub/lib.txt").read_text("utf-8"), "patch\n")

    def test_submodule_checkout_cannot_overwrite_ignored_files_or_link_targets(self):
        remote = self.root / "sub"
        remote.mkdir()
        self.git(remote, "init", "--quiet")
        self.commit(remote, "init", {"data/file": "tracked\n", "lib.txt": "lib\n"})
        self.git(self.main, "submodule", "--quiet", "add", str(remote), "sub")
        old = self.commit(self.main, "feat: pin old")
        self.git(remote, "rm", "-r", "data")
        new = self.commit(remote, "feat: ignore data", {".gitignore": "/data/\n"})
        self.git(self.main / "sub", "fetch", "origin", "main")
        self.git(self.main / "sub", "switch", "--detach", new)
        self.commit(self.main, "feat: pin new")
        first, second = self.add(), self.add()
        self.write(first / "sub/data/file", "local\n")
        data = self.main / "scratch/data"
        self.write(data / "file", "precious\n")
        link_dir(second / "sub/data", data)

        borrowed = self.borrow(old, "--for", "ab")

        self.assertNotIn(borrowed, (first, second))
        self.assertEqual((borrowed / "sub/data/file").read_text("utf-8"), "tracked\n")
        self.assertEqual((first / "sub/data/file").read_text("utf-8"), "local\n")
        self.assertEqual((data / "file").read_text("utf-8"), "precious\n")
        self.assert_ok(self.wt("release", "--for", "ab"))

    def test_replaced_pending_directory_is_never_deleted(self):
        slot = self.borrow("HEAD", "--for", "ab")
        record = worktree.read_borrow(slot)
        repo = worktree.Repo(self.main, self.main, self.main / ".git")
        with mock.patch.dict(os.environ, self.env, clear=True):
            with mock.patch.object(worktree, "delete_path", side_effect=worktree.Die("busy")):
                self.assertTrue(worktree.release_task(repo, "ab"))
        trash = worktree.removal_dir(repo, record)
        trash.rename(self.root / "original")
        self.write(trash / "other.txt", "keep\n")
        self.assert_exit(self.wt("release", "--for", "ab"), 1, "different directory")
        self.assertEqual((trash / "other.txt").read_text("utf-8"), "keep\n")

    def test_record_replacement_does_not_inherit_the_previous_task(self):
        folder = self.main / "scratch/tasks/ab"
        folder.mkdir(parents=True)
        slot = self.borrow("HEAD", "--for", "ab")
        self.write(slot / "patch.txt", "keep\n")
        folder.rename(folder.with_name("previous"))
        folder.mkdir()
        self.assert_exit(self.wt("release", "--for", "ab", "--discard"), 1, "different task")
        self.assert_exit(self.wt("borrow", "main", "--for", "ab"), 1, "still borrowed")
        self.assertEqual((slot / "patch.txt").read_text("utf-8"), "keep\n")

    def test_a_git_locked_slot_is_not_lent_or_taken(self):
        locked = self.add()
        self.git(self.main, "worktree", "lock", str(locked))
        self.assertNotEqual(self.borrow("main", "--for", "ab"), locked)
        self.assertNotEqual(self.take("other"), locked)

    def test_take_skips_a_link_over_a_tracked_folder(self):
        self.commit(self.main, "feat: data", {"data/file": "old\n"})
        slot = self.add()
        self.commit(self.main, "feat: change", {"data/file": "new\n"})
        data = self.main / "scratch/data"
        self.write(data / "file", "old\n")
        rmtree(slot / "data")
        link_dir(slot / "data", data)
        self.assertNotEqual(self.take("other"), slot)
        self.assertEqual((data / "file").read_text("utf-8"), "old\n")

    def test_nested_submodule_local_work_survives_release(self):
        self.add_submodule()
        child = self.root / "child"
        child.mkdir()
        self.git(child, "init", "--quiet")
        self.commit(child, "init", {"nested.txt": "old\n"})
        remote = self.root / "sub"
        self.git(remote, "submodule", "--quiet", "add", str(child), "child")
        new = self.commit(remote, "feat: add child")
        self.git(self.main / "sub", "fetch", "origin", "main")
        self.git(self.main / "sub", "switch", "--detach", new)
        self.commit(self.main, "feat: pin nested")
        slot = self.borrow("main", "--for", "ab")
        nested = slot / "sub/child"
        self.git(slot / "sub", "config", "submodule.child.ignore", "all")
        self.write(nested / "nested.txt", "unsaved\n")
        self.assert_exit(self.wt("release", "--for", "ab"), 1, "sub")
        self.assertEqual((nested / "nested.txt").read_text("utf-8"), "unsaved\n")
        self.git(nested, "switch", "-c", "private")
        self.commit(nested, "private patch")
        self.git(nested, "switch", "--detach", "HEAD^")
        self.assert_exit(self.wt("release", "--for", "ab"), 1, "private patch")
        self.assertTrue(nested.is_dir())

    def test_main_borrows_share_only_the_same_task_id(self):
        first = self.borrow("main", "--for", "ab")
        other = self.borrow("main", "--for", "ab")
        first_marker = worktree.read_borrow(first)
        other_marker = worktree.read_borrow(other)
        self.assertEqual(first_marker.task_id, other_marker.task_id)
        self.assertNotEqual(first_marker.borrow_id, other_marker.borrow_id)
        self.commit(self.main, "feat: main task", {"b": "done\n"})
        self.assertTrue(first.exists())
        self.assert_ok(self.wt("release", "--for", "ab"))
        self.assertFalse(first.exists())
        new = self.borrow("main", "--for", "ab")
        self.assertNotEqual(first_marker.task_id, worktree.read_borrow(new).task_id)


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

    def test_merge_refuses_a_junction_before_switching_to_main(self):
        self.commit(self.main, "feat: data", {"data/file": "old\n"})
        slot = self.start_task()
        old_tip = self.commit(self.main, "feat: update data", {"data/file": "new\n"})
        target = self.main / "scratch/data"
        self.write(target / "file", "old\n")
        rmtree(slot / "data")
        link_dir(slot / "data", target)

        result = self.wt("merge", "-m", "merge(a): add b", cwd=slot)

        expected = "unsafe checkout" if sys.platform == "win32" else "commit or remove"
        self.assert_exit(result, 1, expected)
        self.assertEqual(self.head(self.main), old_tip)
        self.assertEqual((target / "file").read_text("utf-8"), "old\n")
        self.assertFalse(self.merge_lock().exists())
        self.assertEqual(self.branch_of(slot), "feat-a")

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
        self.add_submodule()
        sub = self.root / "sub"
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
