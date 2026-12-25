import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aimgr.context import Context
from aimgr.engine import _aliases, _same_target, run
from aimgr.items import FileItem, KeysItem, TreeItem, flatten, write_atomic
from aimgr.machine import machine_values
from aimgr.targets import _config

import tomli  # 要排在 aimgr 之后：导入 aimgr 时才把 vendor/ 加进 sys.path

REPO = Path(__file__).resolve().parent.parent
SKILLS = sorted(p.name for p in (REPO / "skills").iterdir() if p.is_dir())


class EngineTest(unittest.TestCase):
    """用仓库里真实的源文件，部署到临时 HOME。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        for d in (".claude", ".codex", ".gemini"):
            (self.home / d).mkdir(parents=True)
        self.out: list[str] = []

    def ctx(self, os_name="linux", **env):
        return Context(repo=REPO, home=self.home, os=os_name, env=env, local_dir=self.tmp / "local", system=False)

    def sync(self, ctx=None, **kwargs) -> int:
        self.out.clear()
        return run(ctx or self.ctx(), out=self.out.append, **kwargs)

    def test_fresh_deploy_then_idempotent(self):
        self.assertEqual(self.sync(), 0)
        claude = (self.home / ".claude" / "CLAUDE.md").read_text("utf-8")
        codex = (self.home / ".codex" / "AGENTS.md").read_text("utf-8")
        self.assertTrue(claude.startswith("> Generated from "))
        self.assertIn("Diagrams: ASCII", claude)
        self.assertIn("Diagrams: Mermaid in chat replies", codex)
        self.assertNotIn("Machine load", codex)
        self.assertNotIn("<!-- @", claude)
        for base in (".claude/skills", ".agents/skills", ".gemini/config/skills"):
            for name in SKILLS:
                self.assertTrue((self.home / base / name / "SKILL.md").is_file(), f"{base}/{name}")
        codex_config = tomli.loads((self.home / ".codex" / "config.toml").read_text("utf-8"))
        self.assertEqual(codex_config["marketplaces"]["mattpocock"]["source_type"], "git")
        self.assertNotIn("windows", codex_config)

        self.assertEqual(self.sync(), 0)
        self.assertEqual(self.out, ["everything up to date"])

    def test_missing_tool_is_skipped(self):
        shutil.rmtree(self.home / ".codex")
        self.assertEqual(self.sync(), 0)
        self.assertFalse((self.home / ".codex").exists())
        self.assertFalse((self.home / ".agents").exists())
        self.assertTrue(any(line.startswith("skip    codex:") for line in self.out))

    def test_unmanaged_keys_survive_and_managed_keys_merge(self):
        config = self.home / ".codex" / "config.toml"
        config.write_text(
            "model = \"mine\"\n\n[features]\nmemories = false\n\n[projects.'d:\\x']\ntrust_level = \"trusted\"\n",
            encoding="utf-8",
        )
        # 首次运行时目标里已有不同的值且没有基线：按漂移处理
        self.assertEqual(self.sync(), 1)
        self.assertEqual(self.sync(force=True), 0)
        data = tomli.loads(config.read_text("utf-8"))
        self.assertEqual(data["projects"]["d:\\x"]["trust_level"], "trusted")
        self.assertEqual(data["model"], "mine")
        self.assertTrue(data["features"]["memories"])

    def test_drift_stops_without_writing_and_force_overwrites(self):
        self.sync()
        prompt = self.home / ".gemini" / "GEMINI.md"
        skill = self.home / ".claude" / "skills" / SKILLS[0] / "SKILL.md"
        settings = self.home / ".claude" / "settings.json"
        prompt.write_text("edited\n", encoding="utf-8")
        data = json.loads(settings.read_text("utf-8"))
        data["attribution"]["commit"] = "edited"
        data["enabledPlugins"]["other@x"] = True  # 非托管键：改动不算漂移
        settings.write_text(json.dumps(data), encoding="utf-8")
        original_skill = skill.read_bytes()
        skill.write_bytes(b"edited\n")

        self.assertEqual(self.sync(), 1)
        self.assertEqual(prompt.read_text("utf-8"), "edited\n")
        self.assertTrue(any("[modified outside repo]" in line and "GEMINI.md" in line for line in self.out))
        self.assertTrue(any('! attribution.commit: "edited" -> ""' in line for line in self.out))

        self.assertEqual(self.sync(force=True), 0)
        self.assertTrue(prompt.read_text("utf-8").startswith("> Generated from "))
        self.assertEqual(skill.read_bytes(), original_skill)
        data = json.loads(settings.read_text("utf-8"))
        self.assertEqual(data["attribution"]["commit"], "")
        self.assertTrue(data["enabledPlugins"]["other@x"])

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.sync(dry_run=True), 0)
        self.assertFalse((self.home / ".claude" / "CLAUDE.md").exists())
        self.assertFalse((self.tmp / "local" / "state.json").exists())

    def test_removed_files_are_pruned_and_removed_keys_released(self):
        self.sync()
        state_path = self.tmp / "local" / "state.json"
        state = json.loads(state_path.read_text("utf-8"))
        # 伪造"上次部署过、仓库里已删除"的一个文件、一个 skill 和一个配置键；配置键只退出管理，值留着
        stale_file = self.home / ".claude" / "old.md"
        stale_file.write_bytes(b"x\n")
        stale_dir = self.home / ".claude" / "skills" / "old-skill"
        stale_dir.mkdir()
        (stale_dir / "SKILL.md").write_text("x\n", encoding="utf-8")
        settings = self.home / ".claude" / "settings.json"
        data = json.loads(settings.read_text("utf-8"))
        data["oldKey"] = {"nested": 1}
        settings.write_text(json.dumps(data), encoding="utf-8")

        state["items"]["file:" + stale_file.as_posix()] = {
            "kind": "file", "tool": "claude", "target": stale_file.as_posix(),
            "baseline": FileItem("claude", stale_file, b"x\n").plan(None).baseline,
        }
        state["items"]["tree:" + stale_dir.as_posix()] = {
            "kind": "tree", "tool": "claude", "target": stale_dir.as_posix(),
            "baseline": TreeItem("claude", stale_dir, stale_dir).plan(None).baseline,
        }
        key = "keys:" + settings.as_posix()
        state["items"][key]["baseline"].append([["oldKey", "nested"], 1])
        state_path.write_text(json.dumps(state), encoding="utf-8")

        self.assertEqual(self.sync(), 0)
        self.assertFalse(stale_file.exists())
        self.assertFalse(stale_dir.exists())
        self.assertEqual(json.loads(settings.read_text("utf-8"))["oldKey"], {"nested": 1})
        self.assertEqual(self.sync(), 0)
        self.assertEqual(self.out, ["everything up to date"])
        # 退出管理之后，在工具里改它不算漂移
        data = json.loads(settings.read_text("utf-8"))
        data["oldKey"]["nested"] = 2
        settings.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.sync(), 0)
        self.assertEqual(self.out, ["everything up to date"])

    def test_skipped_tool_keeps_its_deployed_items(self):
        self.sync()
        codex, parked = self.home / ".codex", self.tmp / "codex-parked"
        # 工具目录暂时不在（或这个 shell 的 CODEX_HOME 指向别处）：~/.agents/skills 在工具目录之外，不能被当成已删除
        codex.rename(parked)
        self.assertEqual(self.sync(), 0)
        self.assertTrue(any(line.startswith("skip    codex:") for line in self.out))
        self.assertFalse(any(line.startswith("delete") for line in self.out))
        for name in SKILLS:
            self.assertTrue((self.home / ".agents" / "skills" / name / "SKILL.md").is_file(), name)
        parked.rename(codex)
        self.assertEqual(self.sync(), 0)
        self.assertEqual(self.out, ["everything up to date"])

    def test_dry_run_shows_drift_first_summarizes_new_files_and_dedupes(self):
        self.assertEqual(self.sync(dry_run=True), 0)
        lines = "\n".join(self.out).splitlines()
        new_file = f"+++ {(self.home / '.claude' / 'skills' / 'dev-task').as_posix()}/SKILL.md (new file, "
        self.assertTrue(any(line.startswith(new_file) for line in lines))
        self.assertFalse(any(line.startswith("+name: ") for line in lines))
        self.assertIn("~/.agents/skills/dev-task: same changes as ~/.claude/skills/dev-task", lines)

        self.sync()
        state_path = self.tmp / "local" / "state.json"
        state = json.loads(state_path.read_text("utf-8"))
        # CLAUDE.md 等于上次部署的旧内容：正常更新；GEMINI.md 在仓库外被改过：漂移，diff 要排在前面
        claude = self.home / ".claude" / "CLAUDE.md"
        claude.write_bytes(b"old\n")
        state["items"]["file:" + claude.as_posix()]["baseline"] = FileItem("claude", claude, b"old\n").plan(None).baseline
        state_path.write_text(json.dumps(state), encoding="utf-8")
        gemini = self.home / ".gemini" / "GEMINI.md"
        gemini.write_text("edited\n", encoding="utf-8")
        self.assertEqual(self.sync(dry_run=True), 1)
        lines = "\n".join(self.out).splitlines()
        first_diff = next(line for line in lines if line.startswith("--- "))
        self.assertIn("GEMINI.md", first_diff)

    def test_same_target_spelled_differently_keeps_its_baseline(self):
        self.sync()
        agents = self.home / ".codex" / "AGENTS.md"
        alias = self.ctx(CODEX_HOME=str(self.home / ".codex" / ".." / ".codex"))
        self.assertEqual(self.sync(alias), 0)
        self.assertEqual(self.out, ["everything up to date"])
        self.assertTrue(agents.is_file())
        state = json.loads((self.tmp / "local" / "state.json").read_text("utf-8"))
        self.assertFalse(any(key.endswith(".codex/AGENTS.md") and "/../" not in key for key in state["items"]))
        self.assertEqual(self.sync(alias), 0)
        self.assertEqual(self.out, ["everything up to date"])

    def test_aliases_stay_within_one_tool(self):
        target = self.home / ".agents" / "skills" / "x"
        target.mkdir(parents=True)
        other = (target.parent / ".." / "skills" / "x").as_posix()
        state = {f"tree:{other}": {"kind": "tree", "tool": "codex", "target": other, "baseline": None}}
        self.assertEqual(_aliases([TreeItem("claude", target, target)], state), {})
        self.assertEqual(_aliases([TreeItem("codex", target, target)], state), {f"tree:{other}": f"tree:{target.as_posix()}"})

    def test_zero_inode_does_not_make_files_the_same(self):
        a, b = self.tmp / "a", self.tmp / "b"
        a.write_bytes(b"a")
        b.write_bytes(b"b")
        real_stat = os.stat

        def zero_inode(path, *args, **kwargs):
            st = real_stat(path, *args, **kwargs)
            if Path(path) in (a, b):
                return os.stat_result((st.st_mode, 0, 0, st.st_nlink, st.st_uid, st.st_gid, st.st_size, 0, 0, 0))
            return st

        with mock.patch("aimgr.engine.os.stat", zero_inode):
            self.assertFalse(_same_target(a, b))
            self.assertTrue(_same_target(a, a.parent / ".." / a.parent.name / "a"))

    def test_malformed_state_names_the_file(self):
        state = self.tmp / "local" / "state.json"
        state.parent.mkdir()
        for text in ('{"version": 1}', '{"version": 1, "items": {"k": {"kind": "file"}}}', "[]"):
            state.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "state.json: not a version 1 state file"):
                self.sync()

    def test_overlay_may_replace_a_value_that_needs_another_os(self):
        repo = self.tmp / "repo"
        (repo / "config" / "claude").mkdir(parents=True)
        (repo / "config" / "claude" / "settings.json").write_text('{"x": "{{perfrun}}", "y": 1}', encoding="utf-8")
        (repo / "config" / "claude" / "settings.linux.json").write_text('{"x": "plain"}', encoding="utf-8")
        ctx = Context(repo=repo, home=self.home, os="linux", env={}, local_dir=self.tmp / "local", system=False)
        self.assertEqual(_config(ctx, "claude", "settings.json", {}), {("x",): "plain", ("y",): 1})

    def test_unchanged_state_is_not_rewritten(self):
        self.sync()
        with mock.patch("aimgr.engine.write_atomic") as write:
            self.assertEqual(self.sync(), 0)
        write.assert_not_called()

    def test_first_detection_is_saved_only_when_deploying(self):
        self.sync()
        (self.home / ".gemini" / "GEMINI.md").write_text("edited\n", encoding="utf-8")
        save = mock.Mock()
        with mock.patch("aimgr.engine.machine_values", return_value=({}, save)):
            self.assertEqual(self.sync(dry_run=True), 1)
            self.assertEqual(self.sync(), 1)
            save.assert_not_called()
            self.assertEqual(self.sync(force=True), 0)
        save.assert_called_once()

    def test_machine_values_defer_the_write(self):
        ctx = Context(repo=REPO, home=self.home, os="windows", env={}, local_dir=self.tmp / "local")
        with mock.patch("aimgr.machine.windows.read_cpu_sets", return_value=[]), mock.patch(
            "aimgr.machine.windows.choose_perf_cores", return_value=([0, 1, 2, 3], "cores")
        ):
            values, save = machine_values(ctx, out=self.out.append)
        self.assertEqual(values, {"perf_cores": "0-3", "perf_core_kind": "cores"})
        self.assertFalse(any(line.startswith("note:") for line in self.out))
        self.assertFalse((self.tmp / "local" / "machine.toml").exists())
        save()
        self.assertEqual(machine_values(ctx, out=self.out.append), (values, None))

    def test_machine_values_note_few_perf_cores(self):
        ctx = Context(repo=REPO, home=self.home, os="windows", env={}, local_dir=self.tmp / "local")
        with mock.patch("aimgr.machine.windows.read_cpu_sets", return_value=[]), mock.patch(
            "aimgr.machine.windows.choose_perf_cores", return_value=([0, 1], "P-cores")
        ):
            machine_values(ctx, out=self.out.append)
        self.assertTrue(any(line.startswith("note:") and "machine.toml" in line for line in self.out))

    def test_windows_adds_machine_section_governor_and_hook(self):
        local = self.tmp / "local"
        local.mkdir()
        (local / "machine.toml").write_text('[windows]\nperf_cores = "0-11"\nperf_core_kind = "P-cores"\n', encoding="utf-8")
        lad = self.tmp / "lad"
        ctx = self.ctx("windows", LOCALAPPDATA=str(lad))
        self.assertEqual(self.sync(ctx), 0)
        claude = (self.home / ".claude" / "CLAUDE.md").read_text("utf-8")
        self.assertIn(f"pwsh -NoProfile -File \"{(lad / 'agent-governor' / 'perfrun.ps1').as_posix()}\" --", claude)
        self.assertIn("pinned to P-cores 0-11;", claude)
        self.assertEqual(json.loads((lad / "agent-governor" / "perfrun.json").read_text("utf-8")), {"cores": "0-11"})
        self.assertTrue((self.home / ".claude" / "hooks" / "notify.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))
        notifier = "codex-question-notify.ps1"
        self.assertEqual((lad / "agent-tools" / notifier).read_bytes(), (REPO / "machine" / "windows" / notifier).read_bytes())
        settings = json.loads((self.home / ".claude" / "settings.json").read_text("utf-8"))
        command = settings["hooks"]["Notification"][0]["hooks"][0]["command"]
        self.assertTrue(command.endswith(f'-File "{(self.home / ".claude").as_posix()}/hooks/notify.ps1"'))

    def test_machine_notes_reach_every_prompt_and_are_capped(self):
        notes = self.tmp / "local" / "machine.md"
        self.sync()
        prompts = [self.home / p for p in (".claude/CLAUDE.md", ".codex/AGENTS.md", ".gemini/GEMINI.md")]
        self.assertNotIn("## This machine", prompts[0].read_text("utf-8"))
        notes.write_text("- a\n\n" * 15, encoding="utf-8")
        self.assertEqual(self.sync(), 0)
        before = [p.read_text("utf-8") for p in prompts]
        for text in before:
            self.assertTrue(text.endswith("- a\n"))
            self.assertIn("## This machine", text)
        notes.write_text("- a\n" * 16, encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "16 lines, at most 15"):
            self.sync()
        self.assertEqual([p.read_text("utf-8") for p in prompts], before)

    def test_every_session_can_reach_the_retro_folder(self):
        self.sync()
        folder = self.tmp / "local" / "retro"
        self.assertTrue(folder.is_dir())
        codex = tomli.loads((self.home / ".codex" / "config.toml").read_text("utf-8"))
        self.assertEqual(codex["sandbox_workspace_write"]["writable_roots"], [folder.as_posix()])
        settings = json.loads((self.home / ".claude" / "settings.json").read_text("utf-8"))
        hook = settings["hooks"]["SessionStart"][0]["hooks"][0]
        self.assertTrue(Path(hook["args"][0]).is_file())
        self.assertEqual(hook["args"][1:], ["due", folder.as_posix()])
        for prompt in (".claude/CLAUDE.md", ".codex/AGENTS.md", ".gemini/GEMINI.md"):
            self.assertIn(f"{folder.as_posix()}/inbox.md", (self.home / prompt).read_text("utf-8"))


class KeysTest(unittest.TestCase):
    def test_empty_table_declares_no_keys(self):
        self.assertEqual(flatten({"a": {}, "b": {"c": 1, "d": {}}, "e": []}), {("b", "c"): 1, ("e",): []})
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        target = tmp / "config.json"
        target.write_text(json.dumps({"userSettings": {"grants": ["x"], "preset": "turbo"}}), encoding="utf-8")
        plan = KeysItem("antigravity", target, flatten({"userSettings": {}})).plan(None)
        self.assertEqual(plan.action, "ok")

    def test_scalar_in_the_way_is_drift_and_gets_replaced(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for name, text, load in (
            ("c.json", json.dumps({"a": "s", "z": 1}), json.loads),
            ("c.toml", 'a = "s"\nz = 1\n', tomli.loads),
        ):
            target = tmp / name
            target.write_text(text, encoding="utf-8")
            plan = KeysItem("codex", target, {("a", "b"): 1}).plan(None)
            self.assertEqual((plan.action, plan.drift), ("update", True))
            self.assertIn('! a.b: <a is "s"> -> 1', plan.diff)
            plan.apply()
            self.assertEqual(load(target.read_text("utf-8")), {"a": {"b": 1}, "z": 1})

    def test_scalar_the_repo_deployed_is_not_drift(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        target = tmp / "c.json"
        target.write_text(json.dumps({"a": "s"}), encoding="utf-8")
        plan = KeysItem("claude", target, {("a", "b"): 1}).plan({("a",): "s"})
        self.assertEqual((plan.action, plan.drift), ("update", False))

    def test_bom_is_accepted(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        target = tmp / "c.json"
        target.write_bytes(b'\xef\xbb\xbf{"a": 1}')
        self.assertEqual(KeysItem("claude", target, {("a",): 1}).plan(None).action, "ok")

    def test_unparsable_target_names_the_file(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for name, data in (("c.json", b"{"), ("d.json", b"[1]"), ("c.toml", b"a = "), ("e.json", b'{"a": "\xd6\xd0"}')):
            target = tmp / name
            target.write_bytes(data)
            with self.assertRaisesRegex(SystemExit, name):
                KeysItem("codex", target, {("a",): 1}).plan(None)


class FileItemTest(unittest.TestCase):
    def test_missing_final_newline_shows_in_the_diff(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        target = tmp / "a.md"
        target.write_bytes(b"x")
        plan = FileItem("claude", target, b"x\n").plan(None)
        self.assertEqual(plan.action, "update")
        self.assertIn("-\\ No newline at end of file", plan.diff)
        target.unlink()
        self.assertIn("(new file, 1 lines)", FileItem("claude", target, b"x").plan(None).diff)


class WriteAtomicTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.target = self.tmp / "CLAUDE.md"
        self.target.write_bytes(b"old")
        sleep = mock.patch("aimgr.items.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def test_a_briefly_locked_target_is_replaced_on_retry(self):
        real_replace, calls = os.replace, []

        def locked_once(src, dst):
            calls.append(dst)
            if len(calls) == 1:
                raise PermissionError(13, "denied")
            real_replace(src, dst)

        with mock.patch("aimgr.items.os.replace", side_effect=locked_once):
            write_atomic(self.target, b"new")
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.target.read_bytes(), b"new")

    def test_a_target_that_stays_locked_fails_without_leaving_the_temp_file(self):
        with mock.patch("aimgr.items.os.replace", side_effect=PermissionError(13, "denied")):
            with self.assertRaises(PermissionError):
                write_atomic(self.target, b"new")
        self.assertEqual(self.target.read_bytes(), b"old")
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["CLAUDE.md"])


class TreeItemTest(unittest.TestCase):
    def test_caches_in_the_source_are_not_deployed(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "src", Path(tmp) / "dst"
            for rel in ("SKILL.md", "assets/.ruff_cache/CACHEDIR.TAG", "scripts/__pycache__/a.pyc"):
                path = source / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"x\n")
            TreeItem("claude", target, source).plan(None).apply()
            self.assertEqual([p.name for p in target.rglob("*") if p.is_file()], ["SKILL.md"])

    def test_failed_copy_leaves_target_intact(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        source, target = tmp / "src", tmp / "skills" / "x"
        for root, text in ((source, "new\n"), (target, "old\n")):
            root.mkdir(parents=True)
            (root / "SKILL.md").write_text(text, encoding="utf-8")

        def copy_then_fail(src, dst, **kwargs):
            shutil.copy2(Path(src) / "SKILL.md", Path(dst) / "SKILL.md")
            raise OSError("disk full")

        plan = TreeItem("claude", target, source).plan(None)
        with mock.patch("aimgr.items.shutil.copytree", copy_then_fail):
            with self.assertRaises(OSError):
                plan.apply()
        self.assertEqual((target / "SKILL.md").read_text("utf-8"), "old\n")
        self.assertEqual(sorted(p.name for p in target.parent.iterdir()), ["x"])

        plan.apply()
        self.assertEqual((target / "SKILL.md").read_text("utf-8"), "new\n")
        self.assertEqual(sorted(p.name for p in target.parent.iterdir()), ["x"])

    def test_failed_swap_puts_the_old_directory_back(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        source, target = tmp / "src", tmp / "skills" / "x"
        for root, text in ((source, "new\n"), (target, "old\n")):
            root.mkdir(parents=True)
            (root / "SKILL.md").write_text(text, encoding="utf-8")
        real_rename = Path.rename

        def refuse_install(self, dst):
            if self.name.endswith(".tmp"):
                raise PermissionError("in use")
            return real_rename(self, dst)

        plan = TreeItem("claude", target, source).plan(None)
        with mock.patch.object(Path, "rename", refuse_install):
            with self.assertRaises(PermissionError):
                plan.apply()
        self.assertEqual((target / "SKILL.md").read_text("utf-8"), "old\n")
        self.assertEqual(sorted(p.name for p in target.parent.iterdir()), ["x"])

    def test_leftover_old_copy_is_reported(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        source, target = tmp / "src", tmp / "skills" / "x"
        for root, text in ((source, "new\n"), (target, "old\n")):
            root.mkdir(parents=True)
            (root / "SKILL.md").write_text(text, encoding="utf-8")
        real_rmtree = shutil.rmtree

        def locked(path, *args, **kwargs):
            if str(path).endswith(".old"):
                raise PermissionError(f"in use: {path}")
            return real_rmtree(path, *args, **kwargs)

        plan = TreeItem("claude", target, source).plan(None)
        with mock.patch("aimgr.items.shutil.rmtree", locked):
            with self.assertRaisesRegex(PermissionError, r"\.x\..*\.old"):
                plan.apply()
        self.assertEqual((target / "SKILL.md").read_text("utf-8"), "new\n")


if __name__ == "__main__":
    unittest.main()
