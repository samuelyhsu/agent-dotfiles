"""部署项：目标机器上的一个文件、一个目录，或一个配置文件里的若干键。

漂移的统一判定：目标当前状态既不等于期望，也不等于上次部署记录的基线，就说明它在仓库之外被改过（含被删）。
文件或目录的源从仓库删除后期望为"不存在"，同一套判定决定能否安全删除；配置键不删，见 KeysItem。
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import tomli
import tomlkit

# ruff 把 skill 资产里的 ruff.toml 当成项目配置，会在它旁边建缓存
_IGNORED_NAMES = {"__pycache__", ".DS_Store", ".ruff_cache"}
_MISSING: Any = object()

KeyPath = tuple[str, ...]


@dataclass
class Plan:
    action: str  # ok | create | update | delete
    drift: bool
    diff: str
    # 应用后写入 state.json 的基线；None 表示从状态中移除。
    baseline: Any
    apply: Callable[[], None]


def _classify(current: Any, wanted: Any, baseline: Any) -> tuple[str, bool]:
    if current == wanted:
        return "ok", False
    action = "delete" if wanted is None else "create" if current is None else "update"
    return action, current != baseline


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_NO_EOL = "\\ No newline at end of file\n"


def _lines(data: bytes | None) -> list[str]:
    if data is None:
        return []
    lines = data.decode("utf-8", "replace").splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        # 和 git diff 一样标出缺少的末尾换行：只差这一处时 diff 才不是空的
        lines[-1] += "\n"
        lines.append(_NO_EOL)
    return lines


def _text_diff(old: bytes | None, new: bytes | None, label: str) -> str:
    # 新文件只报行数：内容就是仓库里的源文件，整份打出来会淹没真正要看的改动。
    if old is None and new is not None:
        count = len([line for line in _lines(new) if line != _NO_EOL])
        return f"+++ {label} (new file, {count} lines)\n"
    return "".join(difflib.unified_diff(_lines(old), _lines(new), f"{label} (target)", f"{label} (repo)"))


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        _replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# Windows 上替换正被别的进程短暂占用的目标会报 PermissionError，稍后就能成功：
# 2026-12-21 部署 ~/.claude/CLAUDE.md 时遇到过，原样重试即成功。
_REPLACE_RETRY_DELAYS = (0.1, 0.25, 0.5, 1.0)


def _replace(src: str, dst: Path) -> None:
    for delay in _REPLACE_RETRY_DELAYS:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            time.sleep(delay)
    os.replace(src, dst)


def _rmtree(path: Path) -> None:
    # Windows 上 git 检出的只读文件会让 rmtree 失败，去掉只读位后重试。
    def retry(func: Callable[[str], Any], p: str, _exc: Any) -> None:
        os.chmod(p, stat.S_IWRITE)
        func(p)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry)
    else:
        shutil.rmtree(path, onerror=retry)


class FileItem:
    kind = "file"

    def __init__(self, tool: str, target: Path, content: bytes | None):
        self.tool, self.target, self.content = tool, target, content

    def plan(self, baseline: str | None) -> Plan:
        current_bytes = self.target.read_bytes() if self.target.is_file() else None
        current = None if current_bytes is None else _sha(current_bytes)
        wanted = None if self.content is None else _sha(self.content)
        action, drift = _classify(current, wanted, baseline)
        diff = "" if action == "ok" else _text_diff(current_bytes, self.content, self.target.as_posix())
        return Plan(action, drift, diff, wanted, self._apply)

    def _apply(self) -> None:
        if self.content is None:
            self.target.unlink(missing_ok=True)
        else:
            write_atomic(self.target, self.content)


def _tree_files(root: Path) -> dict[str, bytes] | None:
    if not root.is_dir():
        return None
    files = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if p.is_file() and not _IGNORED_NAMES & set(rel.parts):
            files[rel.as_posix()] = p.read_bytes()
    return files


def _tree_hash(files: dict[str, bytes] | None) -> str | None:
    if files is None:
        return None
    h = hashlib.sha256()
    for rel, data in sorted(files.items()):
        h.update(f"{rel}\0{_sha(data)}\n".encode())
    return h.hexdigest()


class TreeItem:
    """整个目录原样复制（skill）。目标里多出或少了文件都算漂移。"""

    kind = "tree"

    def __init__(self, tool: str, target: Path, source: Path | None):
        self.tool, self.target, self.source = tool, target, source

    def plan(self, baseline: str | None) -> Plan:
        current_files = _tree_files(self.target)
        wanted_files = None if self.source is None else _tree_files(self.source)
        current, wanted = _tree_hash(current_files), _tree_hash(wanted_files)
        action, drift = _classify(current, wanted, baseline)
        diff = ""
        if action != "ok":
            old, new = current_files or {}, wanted_files or {}
            diff = "".join(
                _text_diff(old.get(rel), new.get(rel), f"{self.target.as_posix()}/{rel}")
                for rel in sorted(old.keys() | new.keys())
                if old.get(rel) != new.get(rel)
            )
        return Plan(action, drift, diff, wanted, self._apply)

    def _apply(self) -> None:
        # 先复制到旁边的临时目录，再把旧目录整体改名挪开、新目录改名换入：复制失败时目标不动；
        # 改名要么成功要么不动（Windows 上目录里有文件被占用时改名失败），不会像边删边失败那样留下半个 skill。
        parent, name = self.target.parent, self.target.name
        staging = backup = None
        if self.source is not None:
            parent.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(dir=parent, prefix=f".{name}.", suffix=".tmp"))
        try:
            if staging is not None:
                shutil.copytree(self.source, staging, ignore=shutil.ignore_patterns(*_IGNORED_NAMES), dirs_exist_ok=True)
            if self.target.exists():
                # 挪进一个新建的空目录里：改名的目标名不会已存在
                backup = Path(tempfile.mkdtemp(dir=parent, prefix=f".{name}.", suffix=".old"))
                self.target.rename(backup / name)
            if staging is not None:
                try:
                    staging.rename(self.target)
                except BaseException:
                    if backup is not None:
                        (backup / name).rename(self.target)
                    raise
        finally:
            if staging is not None and staging.exists():
                _rmtree(staging)
            # 旧目录换回也失败时，它只剩 backup 里这一份，不能删（换回的异常里有它的路径）。
            # 删 backup 失败时异常照常抛出，报告里有残留的路径
            if backup is not None and (self.source is None or self.target.exists()):
                _rmtree(backup)


def flatten(data: dict[str, Any], prefix: KeyPath = ()) -> dict[KeyPath, Any]:
    """嵌套表展开到叶子；列表整体算一个叶子。仓库只拥有这些叶子键，同一张表里的其他键不受影响。

    空表不声明任何键：若当成叶子，会用空表整个替换目标里的同名表，连带清掉不归仓库管的键。
    """
    out: dict[KeyPath, Any] = {}
    for key, value in data.items():
        path = prefix + (key,)
        if isinstance(value, dict):
            out.update(flatten(value, path))
        else:
            out[path] = value
    return out


def _unwrap(value: Any) -> Any:
    return value.unwrap() if hasattr(value, "unwrap") else value


@dataclass(frozen=True)
class _Blocked:
    """路径上的某个上层键是标量或列表而不是表（如目标有 a = 1，仓库要 a.b）：写入要先换掉它。"""

    prefix: KeyPath
    value: Any


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, _Blocked) or isinstance(b, _Blocked):
        return False
    if a is _MISSING or b is _MISSING:
        return a is b
    return json.dumps(_unwrap(a), sort_keys=True) == json.dumps(_unwrap(b), sort_keys=True)


def _show(value: Any) -> str:
    if isinstance(value, _Blocked):
        return f"<{'.'.join(value.prefix)} is {_show(value.value)}>"
    return "<absent>" if value is _MISSING else json.dumps(_unwrap(value), ensure_ascii=False)


class KeysItem:
    """配置文件里仓库声明的叶子键。按 JSON/TOML 合并写入，其余键（工具运行时写入的状态）原样保留。

    config/ 是用户逐项同意的管理清单：从清单里删掉的键只是不再管理，目标里的值留着，不删。
    """

    kind = "keys"

    def __init__(self, tool: str, target: Path, values: dict[KeyPath, Any]):
        self.tool, self.target, self.values = tool, target, values
        self.toml = target.suffix == ".toml"

    def _load(self) -> Any:
        if not self.target.is_file():
            return None
        try:
            # 有的工具写配置时带 UTF-8 BOM；写回时不带
            text = self.target.read_text("utf-8-sig")
            if self.toml:
                tomli.loads(text)  # tomlkit 对部分非法 TOML 较宽容，先用 tomli 严格校验
                return tomlkit.parse(text)
            doc = json.loads(text)
        except ValueError as e:
            raise SystemExit(f"{self.target.as_posix()}: cannot parse: {e}") from e
        if not isinstance(doc, dict):
            raise SystemExit(f"{self.target.as_posix()}: top level is not an object")
        return doc

    def _dump(self, doc: Any) -> bytes:
        text = tomlkit.dumps(doc) if self.toml else json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
        return text.encode("utf-8")

    @staticmethod
    def _get(doc: Any, path: KeyPath) -> Any:
        node = doc
        for depth, key in enumerate(path):
            if not hasattr(node, "keys"):
                return _Blocked(path[:depth], _unwrap(node))
            if key not in node:
                return _MISSING
            node = node[key]
        return _unwrap(node)

    def _set(self, doc: Any, path: KeyPath, value: Any) -> None:
        node = doc
        for depth, key in enumerate(path[:-1]):
            # 不是表的上层键（plan 已报为漂移）整个换成表
            if key not in node or not hasattr(node[key], "keys"):
                if self.toml:
                    # 中间层下面还是表时用 super table，避免写出空的 [a] 表头
                    node[key] = tomlkit.table(is_super_table=depth < len(path) - 2)
                else:
                    node[key] = {}
            node = node[key]
        node[path[-1]] = value

    def plan(self, baseline: dict[KeyPath, Any] | None) -> Plan:
        baseline = baseline or {}
        doc = self._load()
        sets: dict[KeyPath, Any] = {}
        lines: list[str] = []
        drift = False
        # 只看仓库声明的键；基线里多出来的键已退出管理清单，丢掉即可。
        for path, wanted in self.values.items():
            current = _MISSING if doc is None else self._get(doc, path)
            if _same(current, wanted):
                continue
            sets[path] = wanted
            if isinstance(current, _Blocked):
                # 挡路的正是仓库上次部署的值（仓库自己把这个键从标量改成了表）时不算漂移
                drifted = not _same(current.value, baseline.get(current.prefix, _MISSING))
            else:
                drifted = not _same(current, baseline.get(path, _MISSING))
            drift |= drifted
            mark = "!" if drifted else " "
            lines.append(f"{mark} {'.'.join(path)}: {_show(current)} -> {_show(wanted)}\n")
        if not lines:
            action = "ok"
        else:
            action = "create" if doc is None else "update"

        def apply() -> None:
            target_doc = self._load()
            if target_doc is None:
                target_doc = tomlkit.document() if self.toml else {}
            for path, value in sets.items():
                self._set(target_doc, path, value)
            write_atomic(self.target, self._dump(target_doc))

        diff = "".join([f"--- {self.target.as_posix()} (keys; '!' = changed outside this repo)\n", *lines]) if lines else ""
        return Plan(action, drift, diff, dict(self.values) or None, apply)


Item = FileItem | TreeItem | KeysItem


def state_key(item: Item) -> str:
    return f"{item.kind}:{item.target.as_posix()}"


def encode_baseline(item: Item, baseline: Any) -> Any:
    if isinstance(item, KeysItem):
        return [[list(path), value] for path, value in baseline.items()]
    return baseline


def decode_baseline(kind: str, raw: Any) -> Any:
    if kind == "keys":
        return {tuple(path): value for path, value in raw}
    return raw


def removal_item(entry: dict[str, Any]) -> Item:
    """为已从仓库删除的项构造"期望不存在"的部署项：文件和目录的删除也走同一套漂移判定，配置文件只是退出管理。"""
    tool, target, kind = entry["tool"], Path(entry["target"]), entry["kind"]
    if kind == "file":
        return FileItem(tool, target, None)
    if kind == "tree":
        return TreeItem(tool, target, None)
    return KeysItem(tool, target, {})
