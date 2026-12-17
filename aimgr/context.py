"""一次同步所面对的机器：仓库位置、家目录、操作系统，以及各工具目录的解析规则。"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

# 模板 @if 条件只认这些取值，拼错会报错而不是静默不输出。
TOOLS = ("claude", "codex", "antigravity")
OSES = ("windows", "macos", "linux")


def current_os() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    raise SystemExit(f"unsupported platform: {sys.platform}")


@dataclass(frozen=True)
class Context:
    repo: Path
    home: Path
    os: str
    env: Mapping[str, str]
    # 本机私有、不提交的数据：machine.toml（探测出的机器参数）、machine.md（本机知识）、state.json（上次部署的基线）和 retro/。
    local_dir: Path
    # 为 False 时不碰操作系统本身（CPU 探测、计划任务、VS Code 设置检查），供测试使用。
    system: bool = True

    @classmethod
    def current(cls, repo: Path) -> Context:
        return cls(repo=repo, home=Path.home(), os=current_os(), env=dict(os.environ), local_dir=repo / "local")

    # 环境变量覆盖规则取自各工具官方文档：CLAUDE_CONFIG_DIR、CODEX_HOME。
    @property
    def claude_dir(self) -> Path:
        return Path(self.env["CLAUDE_CONFIG_DIR"]) if self.env.get("CLAUDE_CONFIG_DIR") else self.home / ".claude"

    @property
    def codex_dir(self) -> Path:
        return Path(self.env["CODEX_HOME"]) if self.env.get("CODEX_HOME") else self.home / ".codex"

    @property
    def gemini_dir(self) -> Path:
        return self.home / ".gemini"

    # 单独成目录：Codex 沙箱只放行它，别的项目里的会话才能记候选，又碰不到部署基线。
    @property
    def retro_dir(self) -> Path:
        return self.local_dir / "retro"

    @property
    def localappdata(self) -> Path:
        return Path(self.env["LOCALAPPDATA"]) if self.env.get("LOCALAPPDATA") else self.home / "AppData" / "Local"

    @property
    def appdata(self) -> Path:
        return Path(self.env["APPDATA"]) if self.env.get("APPDATA") else self.home / "AppData" / "Roaming"
