"""每台机器都该具备、但不由本仓库安装的条件：缺了就在同步时给出安装命令，不代为安装。"""

from __future__ import annotations

import shutil
from pathlib import Path

from .context import Context

_POPPLER = {
    "windows": "winget install --id oschwartz10612.Poppler -e",
    "macos": "brew install poppler",
    "linux": "sudo apt-get install poppler-utils",
}


def missing_prereqs(ctx: Context) -> list[str]:
    """按当前进程的 PATH 判断：刚改过 PATH 时，要在新开的终端里运行才看得到。"""
    path = ctx.env.get("PATH", "")
    out = []
    if shutil.which("pdftoppm", path=path) is None:
        out.append(f"missing: pdftoppm (Claude Code renders PDF pages with it); run: {_POPPLER[ctx.os]}")
    if ctx.os == "macos":
        zshenv = ctx.home / ".zshenv"
        if not zshenv.is_file() or "nomatch" not in zshenv.read_text("utf-8"):
            # 只在 Claude Code 里改：它用 zsh 执行命令，而模型按 bash 的习惯写通配符
            command = "echo '[[ -n $CLAUDECODE ]] && setopt no_nomatch' >> ~/.zshenv"
            out.append(f"missing: no_nomatch in ~/.zshenv (zsh refuses commands whose glob matches no file); run: {command}")
    if ctx.os == "windows":
        # os.environ 在 Windows 上把变量名统一成大写
        installer = Path(ctx.env["PROGRAMFILES(X86)"]) / "Microsoft Visual Studio" / "Installer"
        if (installer / "vswhere.exe").is_file() and shutil.which("vswhere", path=path) is None:
            # 直接写注册表：SetEnvironmentVariable 会把已有条目里的 %USERPROFILE% 之类展开写死
            command = (
                "$k = Get-Item HKCU:\\Environment; Set-ItemProperty HKCU:\\Environment Path -Type ExpandString "
                f"($k.GetValue('Path', '', 'DoNotExpandEnvironmentNames').TrimEnd(';') + ';{installer}')"
            )
            out.append(f"missing: vswhere on PATH (vcvars64.bat prints an error without it); run in PowerShell, then sign in again: {command}")
    return out
