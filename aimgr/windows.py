"""Windows 专属：CPU 核分类探测、agent-governor 计划任务、notify hook 依赖的 VS Code 设置检查。"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .context import Context

GOVERNOR_TASK_SCRIPT = Path("machine") / "windows" / "register-governor-task.ps1"


@dataclass(frozen=True)
class CpuSet:
    group: int
    logical: int
    core: int
    efficiency: int


def read_cpu_sets() -> list[CpuSet]:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    size = wintypes.ULONG(0)
    kernel32.GetSystemCpuSetInformation(None, 0, ctypes.byref(size), None, 0)
    buf = ctypes.create_string_buffer(size.value)
    if not kernel32.GetSystemCpuSetInformation(buf, size, ctypes.byref(size), None, 0):
        raise OSError(ctypes.get_last_error(), "GetSystemCpuSetInformation failed")
    raw, sets, offset = buf.raw, [], 0
    # SYSTEM_CPU_SET_INFORMATION：Size@0 Type@4 Id@8 Group@12(WORD) LogicalProcessorIndex@14 CoreIndex@15 EfficiencyClass@18
    while offset < size.value:
        entry_size = int.from_bytes(raw[offset : offset + 4], "little")
        group = int.from_bytes(raw[offset + 12 : offset + 14], "little")
        sets.append(CpuSet(group, raw[offset + 14], raw[offset + 15], raw[offset + 18]))
        offset += entry_size
    return sets


def format_ranges(numbers: list[int]) -> str:
    parts, start = [], None
    for i, n in enumerate(numbers):
        if start is None:
            start = n
        if i + 1 == len(numbers) or numbers[i + 1] != n + 1:
            parts.append(str(start) if start == n else f"{start}-{n}")
            start = None
    return ",".join(parts)


def choose_perf_cores(sets: list[CpuSet]) -> tuple[list[int], str]:
    """返回 (perfrun 绑定的逻辑处理器, 核类别描述)。

    只在性能最高的一类核（EfficiencyClass 最大）里选：测试核同属一类，计时才稳，不混入慢核。
    其他类还有至少 2 个物理核时（混合架构）绑全部快核：perfrun 只限制自己的进程树，快核被测试占满时
    前台还有这些核可用。否则在快核里留出最后 2 个物理核给前台，但至少绑一半。
    只看处理器组 0，因为 perfrun 的亲和性掩码只覆盖组 0。
    """
    sets = [s for s in sets if s.group == 0]
    top = max(s.efficiency for s in sets)
    fast = [s for s in sets if s.efficiency == top]
    cores = sorted({s.core for s in fast}, key=lambda c: min(s.logical for s in fast if s.core == c))
    others = len({s.core for s in sets if s.efficiency != top})
    keep = set(cores if others >= 2 else cores[: max(len(cores) - 2, (len(cores) + 1) // 2)])
    chosen = sorted(s.logical for s in fast if s.core in keep)
    return chosen, "P-cores" if others else "cores"


def ensure_governor_task(ctx: Context, script: Path, restart: bool) -> str:
    pwsh = shutil.which("pwsh")
    if pwsh is None:
        return "warning: pwsh (PowerShell 7) not found; agent-governor cannot run. Install it, then rerun sync.py."
    args = [pwsh, "-NoProfile", "-NonInteractive", "-File", str(ctx.repo / GOVERNOR_TASK_SCRIPT), "-ScriptPath", str(script)]
    if restart:
        args.append("-Restart")
    # 输出按本机代码页解码；本地化的错误信息里有解不了的字节时替换掉，免得收尾阶段抛异常
    result = subprocess.run(args, capture_output=True, text=True, errors="replace")
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        return f"warning: registering scheduled task agent-governor failed:\n{output}"
    return output


_TITLE_SETTING = re.compile(r'"window\.title"\s*:\s*"\$\{rootName\}"')


def _strip_jsonc_comments(text: str) -> str:
    """去掉字符串之外的 // 和 /* */ 注释：字符串里也会出现这两种记号（URL、"**/*.pyc" 这类 glob）。"""
    out, i = [], 0
    while i < len(text):
        if text[i] == '"':
            j = i + 1
            while j < len(text) and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i : j + 1])
            i = j + 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = len(text) if end < 0 else end + 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def check_vscode_title(ctx: Context) -> str | None:
    """notify.ps1 靠窗口标题等于工作区目录名来定位会话窗口。VS Code 设置是 JSONC，只做文本匹配、不写入。"""
    settings = ctx.appdata / "Code" / "User" / "settings.json"
    text = settings.read_text("utf-8", errors="replace") if settings.is_file() else ""
    if _TITLE_SETTING.search(_strip_jsonc_comments(text)):
        return None
    return f'warning: Claude notify hook needs "window.title": "${{rootName}}" in {settings.as_posix()}'
