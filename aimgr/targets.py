"""部署清单：仓库里的哪份源，写到本机哪里。新增工具、目标或源文件都只改这里。

目标路径取自各工具官方文档（2026-12 核实）：Codex 的用户级 skills 目录是 ~/.agents/skills（~/.codex/skills 已废弃）；
Antigravity 的 IDE 只读 ~/.gemini/config/skills，App 也优先读它。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import tomli

from .context import Context
from .items import FileItem, Item, KeysItem, TreeItem, flatten
from .template import render, substitute

PROMPT = "prompts/global.md"
GOVERNOR_DIR = "agent-governor"
TOOLS_DIR = "agent-tools"
# 每个会话都加载本机知识，越长越稀释其他规则；到上限时先根治或合并旧条目
MACHINE_NOTES_MAX_LINES = 15


def variables(ctx: Context, machine: dict[str, str]) -> dict[str, str]:
    values = {"home": ctx.home.as_posix(), "repo": ctx.repo.as_posix(), "claude_dir": ctx.claude_dir.as_posix()}
    values["retro_dir"] = ctx.retro_dir.as_posix()
    values["python"] = "python" if ctx.os == "windows" else "python3"
    if ctx.os == "windows":
        values["perfrun"] = (ctx.localappdata / GOVERNOR_DIR / "perfrun.ps1").as_posix()
        values["vsrun"] = (ctx.localappdata / TOOLS_DIR / "vsrun.py").as_posix()
    return values | machine


def _prompt(ctx: Context, tool: str, variables: dict[str, str]) -> bytes:
    body = render((ctx.repo / PROMPT).read_text("utf-8"), {"tool": tool, "os": ctx.os}, variables, PROMPT)
    # 可见正文而非 HTML 注释：Claude Code 注入 CLAUDE.md 前会删掉块级 HTML 注释，agent 就看不到这句了。
    header = (
        f"> Generated from {ctx.repo.as_posix()}/{PROMPT} by sync.py; "
        "edit that source and rerun sync.py instead of editing this file.\n\n"
    )
    return (header + body + _machine_notes(ctx)).encode("utf-8")


def _machine_notes(ctx: Context) -> str:
    path = ctx.local_dir / "machine.md"
    if not path.is_file():
        return ""
    lines = [line for line in path.read_text("utf-8").splitlines() if line.strip()]
    if len(lines) > MACHINE_NOTES_MAX_LINES:
        raise SystemExit(
            f"{path}: {len(lines)} lines, at most {MACHINE_NOTES_MAX_LINES}; fix or merge old entries first, "
            "or move details to another file and point to it"
        )
    return "\n".join(["", "## This machine", "", f"From `{path.as_posix()}`; only a retro changes it.", "", *lines, ""]) if lines else ""


def _parse(path: Path) -> dict[str, Any]:
    text = path.read_text("utf-8")
    return tomli.loads(text) if path.suffix == ".toml" else json.loads(text)


def _merge(base: dict[str, Any], overlay: dict[str, Any]) -> None:
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value


def _substitute_all(value: Any, variables: dict[str, str], where: str) -> Any:
    if isinstance(value, str):
        return substitute(value, variables, where)
    if isinstance(value, list):
        return [_substitute_all(v, variables, where) for v in value]
    if isinstance(value, dict):
        return {k: _substitute_all(v, variables, where) for k, v in value.items()}
    return value


def _config(ctx: Context, tool: str, name: str, variables: dict[str, str]) -> dict[tuple[str, ...], Any]:
    """config/<tool>/<name> 加上可选的 OS 叠加文件 <stem>.<os><suffix>，深度合并后展开成叶子键。"""
    base = ctx.repo / "config" / tool / name
    data = _parse(base)
    where = f"config/{tool}/{name}"
    overlay = base.with_name(f"{base.stem}.{ctx.os}{base.suffix}")
    if overlay.is_file():
        _merge(data, _parse(overlay))
        where += f" or {overlay.name}"
    # 合并之后才替换：被叠加文件覆盖掉的基础值可能引用只在某些 OS 上才有的变量
    return flatten(_substitute_all(data, variables, where))


def _skills(ctx: Context, tool: str, target_dir: Path) -> list[Item]:
    sources = sorted(p for p in (ctx.repo / "skills").iterdir() if p.is_dir())
    return [TreeItem(tool, target_dir / s.name, s) for s in sources]


def desired_items(ctx: Context, variables: dict[str, str]) -> tuple[list[Item], dict[str, str]]:
    """返回期望的部署项，以及因工具目录不存在而跳过的工具 -> 说明。

    工具目录不存在就整体跳过：在工具首次启动前写入只含部分键的配置，可能让它误以为已初始化。
    """
    items: list[Item] = []
    skipped: dict[str, str] = {}

    def installed(tool: str, home: Path) -> bool:
        if home.is_dir():
            return True
        skipped[tool] = f"{home.as_posix()} not found; install and start the tool once, then rerun"
        return False

    if installed("claude", ctx.claude_dir):
        d = ctx.claude_dir
        items.append(FileItem("claude", d / "CLAUDE.md", _prompt(ctx, "claude", variables)))
        items += _skills(ctx, "claude", d / "skills")
        items.append(KeysItem("claude", d / "settings.json", _config(ctx, "claude", "settings.json", variables)))
        if ctx.os == "windows":
            hook = ctx.repo / "machine" / "windows" / "claude-hooks" / "notify.ps1"
            items.append(FileItem("claude", d / "hooks" / "notify.ps1", hook.read_bytes()))

    if installed("codex", ctx.codex_dir):
        d = ctx.codex_dir
        items.append(FileItem("codex", d / "AGENTS.md", _prompt(ctx, "codex", variables)))
        items += _skills(ctx, "codex", ctx.home / ".agents" / "skills")
        items.append(KeysItem("codex", d / "config.toml", _config(ctx, "codex", "config.toml", variables)))
        if ctx.os == "windows":
            notifier = ctx.repo / "machine" / "windows" / "codex-question-notify.ps1"
            items.append(FileItem("codex", ctx.localappdata / TOOLS_DIR / notifier.name, notifier.read_bytes()))

    if installed("antigravity", ctx.gemini_dir):
        d = ctx.gemini_dir
        items.append(FileItem("antigravity", d / "GEMINI.md", _prompt(ctx, "antigravity", variables)))
        items += _skills(ctx, "antigravity", d / "config" / "skills")
        items.append(KeysItem("antigravity", d / "config" / "config.json", _config(ctx, "antigravity", "config.json", variables)))

    if ctx.os == "windows":
        src = ctx.repo / "machine" / "windows" / GOVERNOR_DIR
        dst = ctx.localappdata / GOVERNOR_DIR
        for name in ("agent-governor.ps1", "perfrun.ps1"):
            items.append(FileItem("windows", dst / name, (src / name).read_bytes()))
        perfrun_config = json.dumps({"cores": variables["perf_cores"]}, indent=2) + "\n"
        items.append(FileItem("windows", dst / "perfrun.json", perfrun_config.encode("utf-8")))
        vsrun = ctx.repo / "machine" / "windows" / "vsrun.py"
        items.append(FileItem("windows", ctx.localappdata / TOOLS_DIR / "vsrun.py", vsrun.read_bytes()))

    return items, skipped


def governor_script(ctx: Context) -> Path:
    return ctx.localappdata / GOVERNOR_DIR / "agent-governor.ps1"
