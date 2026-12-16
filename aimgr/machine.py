"""本机参数：首次同步时探测并写入 local/machine.toml（不提交），之后一直沿用；探测不准就手改该文件。"""

from __future__ import annotations

import tomllib
from typing import Callable

from . import windows
from .context import Context

_KEYS = ("perf_cores", "perf_core_kind")


def machine_values(ctx: Context, persist: bool, out: Callable[[str], None]) -> dict[str, str]:
    if ctx.os != "windows":
        return {}
    path = ctx.local_dir / "machine.toml"
    if path.is_file():
        section = tomllib.loads(path.read_text("utf-8")).get("windows", {})
        missing = [k for k in _KEYS if k not in section]
        if missing:
            raise SystemExit(f"{path}: [windows] is missing {missing}; delete the file to re-detect")
        return {k: str(section[k]) for k in _KEYS}
    if not ctx.system:
        raise SystemExit(f"{path} is missing and system probing is disabled")
    cores, kind = windows.choose_perf_cores(windows.read_cpu_sets())
    values = {"perf_cores": cores, "perf_core_kind": kind}
    if persist:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "# Detected by sync.py on first run; edit to override. Not committed.\n"
            "[windows]\n"
            f'perf_cores = "{cores}"  # logical processors perfrun pins to\n'
            f'perf_core_kind = "{kind}"\n',
            encoding="utf-8",
        )
        out(f"detected perfrun cores: {kind} {cores} -> {path.as_posix()}")
    else:
        out(f"detected perfrun cores: {kind} {cores} (would be saved to {path.as_posix()})")
    return values
