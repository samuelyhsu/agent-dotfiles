"""仓库资产的静态一致性：只读文件、不部署，整组一秒内跑完。规则本身写在 AGENTS.md 和 docs/features/ 里。"""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from aimgr.context import OSES, TOOLS, Context
from aimgr.targets import PROMPT, desired_items, variables
from aimgr.template import render

REPO = Path(__file__).resolve().parent.parent
SETUP_ASSETS = REPO / "skills" / "ai-project-setup" / "assets"
# 原因见 AGENTS.md「容易踩的坑」
BOM_FILES = {"machine/windows/claude-hooks/notify.ps1"}
MACHINE = {"perf_cores": "0-3", "perf_core_kind": "cores"}


def repo_files() -> list[str]:
    """已跟踪和未被忽略的新文件，去掉已删除的。"""
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPO,
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout
    return sorted({p for p in out.split("\0") if p and (REPO / p).is_file()})


def markdown_links(text: str) -> list[str]:
    """正文里的相对链接目标；代码块和行内代码里的方括号不算链接。"""
    text = re.sub(r"^```.*?^```", "", text, flags=re.MULTILINE | re.DOTALL)
    text = re.sub(r"`[^`\n]*`", "", text)
    targets = []
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if re.match(r"[a-z]+:|#|<", target):
            continue
        targets.append(target.split("#", 1)[0])
    return targets


def hook_block(config: str, hook_id: str) -> str:
    """pre-commit 配置里一个钩子的文本，从它的 "- id:" 到下一个钩子或 repo 之前。"""
    match = re.search(rf"^\s*- id: {re.escape(hook_id)}\n(.*?)(?=^\s*- (?:id|repo):|\Z)", config, re.MULTILINE | re.DOTALL)
    assert match, hook_id
    return match.group(0)


class RepoFilesTest(unittest.TestCase):
    def test_workflow_docs_do_not_pin_project_sources(self):
        # 工具依赖的仓库地址由配置和语言包资产声明。正文中的项目来源应由使用者提供。
        fixed_source = re.compile(
            r"\b(?:https?|ssh|git|file)://[^\s<>]+\.git\b"
            r"|\bgit@[\w.-]+:[\w.-]+/"
            r"|(?:[a-z]:[/\\]users[/\\]|/(?:home|users)/)[\w.-]+[/\\]"
            r"|\bgit\s+(?:clone|remote\s+(?:add|set-url))\b[^`]*?\s[\"']?"
            r"(?:[a-z]+://|(?:[a-z]:|~|\.{1,2})?[/\\])",
            re.IGNORECASE,
        )
        for rel in repo_files():
            if not rel.endswith(".md") or rel.startswith("vendor/"):
                continue
            for number, line in enumerate((REPO / rel).read_text("utf-8").splitlines(), 1):
                if fixed_source.search(line):
                    self.fail(f"{rel}:{number}: use a placeholder for the project source or user path")

    def test_lf_only_and_bom_only_where_required(self):
        for rel in repo_files():
            data = (REPO / rel).read_bytes()
            if b"\0" in data:
                continue  # 二进制文件
            self.assertNotIn(b"\r\n", data, rel)
            self.assertEqual(data.startswith(b"\xef\xbb\xbf"), rel in BOM_FILES, rel)

    def test_relative_markdown_links_resolve(self):
        for rel in repo_files():
            if not rel.endswith(".md") or rel.startswith("vendor/"):
                continue
            path = REPO / rel
            for target in markdown_links(path.read_text("utf-8")):
                if target:
                    self.assertTrue((path.parent / target).exists(), f"{rel}: {target}")

    def test_guard_tests_named_in_feature_docs_exist(self):
        defined = set()
        for path in (REPO / "tests").glob("test_*.py"):
            defined |= set(re.findall(r"^\s*def (test_\w+)", path.read_text("utf-8"), re.MULTILINE))
        for doc in (REPO / "docs" / "features").glob("*.md"):
            for name in re.findall(r"`(test_\w+)`", doc.read_text("utf-8")):
                self.assertIn(name, defined, f"{doc.name}: {name}")


class SkillsTest(unittest.TestCase):
    def test_frontmatter_name_matches_the_directory(self):
        for skill in sorted(p for p in (REPO / "skills").iterdir() if p.is_dir()):
            text = (skill / "SKILL.md").read_text("utf-8")
            match = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
            self.assertIsNotNone(match, skill.name)
            fields = dict(re.findall(r"^(\w+):\s*(.*)$", match.group(1), re.MULTILINE))
            self.assertEqual(fields.get("name"), skill.name)
            self.assertTrue(fields.get("description"), skill.name)

    def test_every_prompt_and_skill_doc_has_a_translation(self):
        sources = {PROMPT} | {
            p.relative_to(REPO).as_posix()
            for p in (REPO / "skills").rglob("*.md")
            if "assets" not in p.relative_to(REPO / "skills").parts
        }
        zh = REPO / "docs" / "zh"
        translations = {p.relative_to(zh).as_posix() for p in zh.rglob("*.md")}
        self.assertEqual(translations, sources)


class TemplateMatrixTest(unittest.TestCase):
    def test_every_tool_and_os_renders_and_resolves_its_config(self):
        source = (REPO / PROMPT).read_text("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for d in (".claude", ".codex", ".gemini"):
                (home / d).mkdir()
            for os_name in OSES:
                ctx = Context(repo=REPO, home=home, os=os_name, env={}, local_dir=home / "local", system=False)
                values = variables(ctx, MACHINE if os_name == "windows" else {})
                for tool in TOOLS:
                    text = render(source, {"tool": tool, "os": os_name}, values, PROMPT)
                    self.assertNotIn("<!-- @", text, (tool, os_name))
                    self.assertNotIn("{{", text, (tool, os_name))
                items, skipped = desired_items(ctx, values)
                self.assertEqual(skipped, {})
                self.assertTrue(items)


class ProjectSetupAssetsTest(unittest.TestCase):
    def test_asset_paths_drop_the_leading_dot(self):
        prefix = SETUP_ASSETS.relative_to(REPO).as_posix() + "/"
        assets = [p.removeprefix(prefix) for p in repo_files() if p.startswith(prefix)]
        self.assertTrue(assets)
        for path in assets:
            self.assertFalse(any(part.startswith(".") for part in path.split("/")), path)

    def test_biome_schema_moves_with_the_hook(self):
        rev = re.search(r"rev: v([\d.]+)", (SETUP_ASSETS / "packs" / "js" / "pre-commit-config.yaml").read_text("utf-8"))
        schema = re.search(r"schemas/([\d.]+)/schema\.json", (SETUP_ASSETS / "packs" / "js" / "biome.jsonc").read_text("utf-8"))
        self.assertEqual(schema.group(1), rev.group(1))

    def test_ruff_fixes_before_it_formats(self):
        config = (SETUP_ASSETS / "packs" / "python" / "pre-commit-config.yaml").read_text("utf-8")
        self.assertLess(config.index("- id: ruff-check"), config.index("- id: ruff-format"))
        self.assertIn("--fix", hook_block(config, "ruff-check"))

    def test_hooks_still_check_after_the_merge_commit(self):
        config = (SETUP_ASSETS / "base" / "pre-commit-config.yaml").read_text("utf-8")
        self.assertIn("--assume-in-merge", hook_block(config, "check-merge-conflict"))
        self.assertIn("--enforce-all", hook_block(config, "check-added-large-files"))

    def test_batch_files_stay_crlf(self):
        base = SETUP_ASSETS / "base"
        attributes = (base / "gitattributes").read_text("utf-8")
        for ext in ("bat", "cmd"):
            self.assertRegex(attributes, rf"(?m)^\*\.{ext} text eol=crlf$")
        editorconfig = (base / "editorconfig").read_text("utf-8")
        self.assertRegex(editorconfig, r"(?m)^\[\*\.\{bat,cmd,BAT,CMD\}\]\nend_of_line = crlf$")
        block = hook_block((base / "pre-commit-config.yaml").read_text("utf-8"), "mixed-line-ending")
        exclude = re.search(r"exclude: (.+)", block).group(1)
        for path, excluded in (("run.bat", True), ("tools/x.cmd", True), ("BUILD.BAT", True), ("a.py", False)):
            self.assertEqual(bool(re.search(exclude, path)), excluded, path)


if __name__ == "__main__":
    unittest.main()
