"""本机参数：首次同步时探测并写入 local/machine.toml（不提交），之后一直沿用；探测不准就手改该文件。"""

from __future__ import annotations

from typing import Callable

import tomli

from . import windows
from .context import Context
from .items import write_atomic

_KEYS = ("perf_cores", "perf_core_kind")
# 绑定的逻辑处理器少于这个数时，多线程测试离实际负载太远，提示用户确认或手改。
_FEW_PERF_CPUS = 4


def machine_values(ctx: Context, out: Callable[[str], None]) -> tuple[dict[str, str], Callable[[], None] | None]:
    """返回本机参数，以及首次探测时把结果写入 machine.toml 的函数（已有该文件时为 None）。

    写入交给引擎在确定要部署之后调用：dry-run 和因漂移停下时一个文件都不写。
    """
    if ctx.os != "windows":
        return {}, None
    path = ctx.local_dir / "machine.toml"
    if path.is_file():
        try:
            section = tomli.loads(path.read_text("utf-8")).get("windows", {})
        except ValueError as e:
            raise SystemExit(f"{path}: cannot parse: {e}") from e
        missing = [k for k in _KEYS if k not in section]
        if missing:
            raise SystemExit(f"{path}: [windows] is missing {missing}; delete the file to re-detect")
        return {k: str(section[k]) for k in _KEYS}, None
    if not ctx.system:
        raise SystemExit(f"{path} is missing and system probing is disabled")
    chosen, kind = windows.choose_perf_cores(windows.read_cpu_sets())
    cores = windows.format_ranges(chosen)
    text = (
        "# Detected by sync.py on first run; edit to override. Not committed.\n"
        "[windows]\n"
        f'perf_cores = "{cores}"  # logical processors perfrun pins to\n'
        f'perf_core_kind = "{kind}"\n'
    )
    out(f"detected perfrun cores: {kind} {cores} (saved to {path.as_posix()} when deploying)")
    if len(chosen) < _FEW_PERF_CPUS:
        out(f"note: perfrun gets only {len(chosen)} logical processor(s); edit perf_cores in {path.as_posix()} to override")
    return {"perf_cores": cores, "perf_core_kind": kind}, lambda: write_atomic(path, text.encode("utf-8"))
