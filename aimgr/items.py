"""部署项：目标机器上的一个文件、一个目录，或一个配置文件里的若干键。

漂移的统一判定：目标当前状态既不等于期望，也不等于上次部署记录的基线，就说明它在仓库之外被改过（含被删）。
期望为"不存在"（源已从仓库删除）时，同一套判定决定能否安全删除。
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
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import tomli
import tomlkit

_IGNORED_NAMES = {"__pycache__", ".DS_Store"}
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


def _lines(data: bytes | None) -> list[str]:
    if data is None:
        return []
    lines = data.decode("utf-8", "replace").splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    return lines


def _text_diff(old: bytes | None, new: bytes | None, label: str) -> str:
    # 新文件只报行数：内容就是仓库里的源文件，整份打出来会淹没真正要看的改动。
    if old is None and new is not None:
        return f"+++ {label} (new file, {len(_lines(new))} lines)\n"
    return "".join(difflib.unified_diff(_lines(old), _lines(new), f"{label} (target)", f"{label} (repo)"))


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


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
            _write_bytes(self.target, self.content)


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
        # 先复制到旁边的临时目录再换进去：复制中途失败时目标保持原样，不会留下半个 skill。
        staging = None
        if self.source is not None:
            self.target.parent.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(dir=self.target.parent, prefix=f".{self.target.name}.", suffix=".tmp"))
        try:
            if staging is not None:
                shutil.copytree(self.source, staging, ignore=shutil.ignore_patterns(*_IGNORED_NAMES), dirs_exist_ok=True)
            if self.target.exists():
                _rmtree(self.target)
            if staging is not None:
                staging.rename(self.target)
        finally:
            if staging is not None and staging.exists():
                _rmtree(staging)


def flatten(data: dict[str, Any], prefix: KeyPath = ()) -> dict[KeyPath, Any]:
    """嵌套表展开到叶子；列表整体算一个叶子。仓库只拥有这些叶子键，同一张表里的其他键不受影响。"""
    out: dict[KeyPath, Any] = {}
    for key, value in data.items():
        path = prefix + (key,)
        if isinstance(value, dict) and value:
            out.update(flatten(value, path))
        else:
            out[path] = value
    return out


def _unwrap(value: Any) -> Any:
    return value.unwrap() if hasattr(value, "unwrap") else value


def _same(a: Any, b: Any) -> bool:
    if a is _MISSING or b is _MISSING:
        return a is b
    return json.dumps(_unwrap(a), sort_keys=True) == json.dumps(_unwrap(b), sort_keys=True)


def _show(value: Any) -> str:
    return "<absent>" if value is _MISSING else json.dumps(_unwrap(value), ensure_ascii=False)


class KeysItem:
    """配置文件里仓库声明的叶子键。按 JSON/TOML 合并写入，其余键（工具运行时写入的状态）原样保留。"""

    kind = "keys"

    def __init__(self, tool: str, target: Path, values: dict[KeyPath, Any]):
        self.tool, self.target, self.values = tool, target, values
        self.toml = target.suffix == ".toml"

    def _load(self) -> Any:
        if not self.target.is_file():
            return None
        text = self.target.read_text("utf-8")
        if self.toml:
            tomli.loads(text)  # tomlkit 对部分非法 TOML 较宽容，先用 tomli 严格校验
            return tomlkit.parse(text)
        return json.loads(text)

    def _dump(self, doc: Any) -> bytes:
        text = tomlkit.dumps(doc) if self.toml else json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
        return text.encode("utf-8")

    @staticmethod
    def _get(doc: Any, path: KeyPath) -> Any:
        node = doc
        for key in path:
            if not hasattr(node, "keys") or key not in node:
                return _MISSING
            node = node[key]
        return _unwrap(node)

    def _set(self, doc: Any, path: KeyPath, value: Any) -> None:
        node = doc
        for depth, key in enumerate(path[:-1]):
            if key not in node:
                if self.toml:
                    # 中间层下面还是表时用 super table，避免写出空的 [a] 表头
                    node[key] = tomlkit.table(is_super_table=depth < len(path) - 2)
                else:
                    node[key] = {}
            node = node[key]
        node[path[-1]] = value

    @staticmethod
    def _delete(doc: Any, path: KeyPath) -> None:
        chain = [doc]
        for key in path[:-1]:
            if key not in chain[-1]:
                return
            chain.append(chain[-1][key])
        chain[-1].pop(path[-1], None)
        # 删掉因此变空的父表，避免留下空壳
        for depth in range(len(path) - 1, 0, -1):
            if len(chain[depth]) == 0:
                del chain[depth - 1][path[depth - 1]]
            else:
                break

    def plan(self, baseline: dict[KeyPath, Any] | None) -> Plan:
        baseline = baseline or {}
        doc = self._load()
        sets: dict[KeyPath, Any] = {}
        deletes: list[KeyPath] = []
        lines: list[str] = []
        drift = False
        for path in list(self.values) + [p for p in baseline if p not in self.values]:
            current = _MISSING if doc is None else self._get(doc, path)
            wanted = self.values.get(path, _MISSING)
            if _same(current, wanted):
                continue
            if wanted is _MISSING:
                deletes.append(path)
            else:
                sets[path] = wanted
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
            for path in deletes:
                self._delete(target_doc, path)
            _write_bytes(self.target, self._dump(target_doc))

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
    """为已从仓库删除的项构造"期望不存在"的部署项，删除也走同一套漂移判定。"""
    tool, target, kind = entry["tool"], Path(entry["target"]), entry["kind"]
    if kind == "file":
        return FileItem(tool, target, None)
    if kind == "tree":
        return TreeItem(tool, target, None)
    return KeysItem(tool, target, {})
