"""一次同步：生成期望项 → 对照基线判定漂移 → 列出计划 → 写入并更新基线 → Windows 收尾。

不变量：有任何漂移且没给 --force 时，一个文件都不写。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

from . import windows
from .context import Context
from .items import Item, Plan, decode_baseline, encode_baseline, removal_item, state_key, write_atomic
from .machine import machine_values
from .prereqs import missing_prereqs
from .targets import desired_items, governor_script, variables

STATE_VERSION = 1
Out = Callable[[str], None]


def _load_state(ctx: Context) -> dict[str, Any]:
    path = ctx.local_dir / "state.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text("utf-8"))
    except ValueError as e:
        raise SystemExit(f"{path}: cannot parse: {e}") from e
    items = data.get("items") if isinstance(data, dict) and data.get("version") == STATE_VERSION else None
    if not isinstance(items, dict) or not all(_valid_entry(e) for e in items.values()):
        raise SystemExit(f"{path}: not a version {STATE_VERSION} state file")
    return items


def _valid_entry(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and entry.get("kind") in ("file", "tree", "keys")
        and isinstance(entry.get("tool"), str)
        and isinstance(entry.get("target"), str)
        and "baseline" in entry
    )


def _save_state(ctx: Context, items: dict[str, Any], old: dict[str, Any]) -> None:
    if items == old:
        return
    text = json.dumps({"version": STATE_VERSION, "items": items}, indent=2, ensure_ascii=False) + "\n"
    # 原子替换：写到一半出错不会毁掉整份基线
    write_atomic(ctx.local_dir / "state.json", text.encode("utf-8"))


def _same_target(a: Path, b: Path) -> bool:
    if os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b)):
        return True
    try:
        sa, sb = os.stat(a), os.stat(b)
    except OSError:
        return False
    # 有的网络盘、虚拟盘对所有文件都报 st_ino 为 0（bpo-33935），这时 samestat 对任意两个文件都成立
    return sa.st_ino != 0 and os.path.samestat(sa, sb)


def _aliases(items: list[Item], state: dict[str, Any]) -> dict[str, str]:
    """基线里换了写法、实际是同一目标的条目（Windows 上 CODEX_HOME 大小写不同、经符号链接的路径）：旧键 -> 新键。

    按字符串比对时它们会被当成一删一增，删除恰好删掉刚确认无需改动的目标。
    """
    wanted = {state_key(item): item for item in items}
    out: dict[str, str] = {}
    for old, entry in state.items():
        if old in wanted:
            continue
        for key, item in wanted.items():
            # 只在同一工具内找：不同工具共用一个目录（经符号链接）时，各自的基线要分开留着
            if entry["tool"] == item.tool and entry["kind"] == item.kind and _same_target(Path(entry["target"]), item.target):
                out[old] = key
                break
    return out


def _display(ctx: Context, path: Path) -> str:
    try:
        return "~/" + path.relative_to(ctx.home).as_posix()
    except ValueError:
        return path.as_posix()


def _show_diffs(ctx: Context, changes: list[tuple[Item, Plan]], out: Out) -> None:
    # 同一份源部署到三个工具，diff 除目标路径外往往一样，只打印第一份。
    shown: dict[str, Path] = {}
    for item, plan in changes:
        body = plan.diff.replace(item.target.as_posix(), "<target>")
        if body in shown:
            out(f"{_display(ctx, item.target)}: same changes as {_display(ctx, shown[body])}")
        else:
            shown[body] = item.target
            out(plan.diff.rstrip("\n"))


def run(ctx: Context, dry_run: bool = False, force: bool = False, out: Out = print) -> int:
    machine, save_machine = machine_values(ctx, out=out)
    items, skipped = desired_items(ctx, variables(ctx, machine))
    state = _load_state(ctx)
    aliases = _aliases(items, state)

    plans: list[tuple[Item, Plan]] = []
    for item in items:
        key = state_key(item)
        entry = state.get(key) or next((state[old] for old, new in aliases.items() if new == key), None)
        plans.append((item, item.plan(decode_baseline(item.kind, entry["baseline"]) if entry else None)))
    wanted_keys = {state_key(item) for item in items}
    for key, entry in state.items():
        # 被跳过的工具不等于从仓库删除：它的部署项（含工具目录之外的 ~/.agents/skills）和基线都原样留着。
        if key not in wanted_keys and key not in aliases and entry["tool"] not in skipped:
            item = removal_item(entry)
            plans.append((item, item.plan(decode_baseline(item.kind, entry["baseline"]))))

    for tool, note in skipped.items():
        out(f"skip    {tool}: {note}")
    if ctx.system:
        for line in missing_prereqs(ctx):
            out(line)
    changes = [(item, plan) for item, plan in plans if plan.action != "ok"]
    for item, plan in changes:
        out(f"{plan.action:<7} {item.tool:<12} {_display(ctx, item.target)}{'  [modified outside repo]' if plan.drift else ''}")
    drifted = [(item, plan) for item, plan in changes if plan.drift]

    if dry_run:
        _show_diffs(ctx, drifted + [(item, plan) for item, plan in changes if not plan.drift], out)
        out(f"dry run: {len(changes)} change(s), {len(drifted)} modified outside repo; nothing written")
        return 1 if drifted else 0
    if drifted and not force:
        _show_diffs(ctx, drifted, out)
        out(
            f"stopped: {len(drifted)} target(s) were modified outside this repo (diff: target -> repo). "
            "Port the changes you want to keep into the repo sources and rerun, or rerun with --force to overwrite. "
            "Nothing was written."
        )
        return 1

    if save_machine:
        save_machine()
    new_state: dict[str, Any] = {}
    processed: set[str] = set()
    written: set[Path] = set()
    try:
        for item, plan in plans:
            key = state_key(item)
            if plan.action != "ok":
                plan.apply()
                written.add(item.target)
            if plan.baseline is not None:
                new_state[key] = {
                    "kind": item.kind,
                    "tool": item.tool,
                    "target": item.target.as_posix(),
                    "baseline": encode_baseline(item, plan.baseline),
                }
            processed.add(key)
            processed.update(old for old, new in aliases.items() if new == key)
    finally:
        # 中途失败时，已处理的项也要更新基线，否则下次会被误判为漂移；没处理到的项保留旧基线。
        _save_state(ctx, new_state | {k: v for k, v in state.items() if k not in processed}, state)

    ctx.retro_dir.mkdir(parents=True, exist_ok=True)
    out(f"{len(changes)} change(s) applied" if changes else "everything up to date")
    if ctx.os == "windows" and ctx.system:
        _windows_finish(ctx, restart_governor=governor_script(ctx) in written, out=out)
    return 0


def _windows_finish(ctx: Context, restart_governor: bool, out: Out) -> None:
    message = windows.ensure_governor_task(ctx, governor_script(ctx), restart=restart_governor)
    if message:
        out(message)
    if ctx.claude_dir.is_dir():
        warning = windows.check_vscode_title(ctx)
        if warning:
            out(warning)
