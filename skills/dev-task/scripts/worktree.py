"""worktree 槽位引擎：并行或跨会话的任务在仓库旁的 <主检出目录名>.worktrees/<N>/ 里做，再合入 main。

本文件随 dev-task skill 部署在各 agent 工具的 skills 目录里，不在被操作的仓库里：
仓库按当前目录定位。用法见同 skill 的 SKILL.md 与 reference.md，命令见 USAGE。
仓库唯一能定制的是合入检查：被操作仓库的 tools/worktree_config.py 里的 select_project_checks，
本文件保持语言无关；槽位上限、标题格式、CHANGELOG 规则对所有仓库一样。

引用一律写全名（refs/heads/<分支>）或用提交 SHA：短名遇到同名标签时 git 优先解析成标签。

槽位「空闲」= HEAD 分离、工作区干净、不在合入中、没被借用：只有刚加的、合入成功后的和归还后的槽位处在这个状态，
take 和 borrow 只取这样的槽位。

借用（borrow）给任务临时检出另一个版本，如 A/B 比较的基线。借出的槽位同样是 HEAD 分离、工作区干净，
靠槽位 git 目录里的标记与空闲槽位区分。

取槽位锁和合入锁都在 git 公共目录下，各工作树看到同一份；内容为「pid|开始时间|附注」，附注是持有者的槽位。
合入停在冲突上时脚本已经退出，锁仍归那个槽位：它的 git 目录里留着 worktree-merge/，直到 --continue 或 --abort。
所以合入锁要等持有者的进程不在了、它的槽位里也没有 worktree-merge/ 时才算失效。
"""

import argparse
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import types
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

# 引擎不在仓库里，提示要给出能照抄运行的完整命令
CLI = f'python "{Path(__file__).resolve().as_posix()}"'

USAGE = """\
usage: python worktree.py <command>    (run it inside the main checkout or a slot)

  status                          list slots (state, branch, commits vs main) and the merge lock
  add [NAME] [--force]            add a slot detached at main (default name: next number)
  take BRANCH                     take an idle slot (adding one if needed), create BRANCH there
                                  from main, print the slot path
  borrow REV [--for TASK]         check REV out in an idle slot for TASK, print the slot path;
                                  adds a temporary slot when none is idle. TASK defaults to the
                                  current branch, the main checkout must name it
  release [--for TASK] [--discard]
                                  give back every slot TASK borrowed: temporary ones are deleted,
                                  the others turn idle; unsaved work keeps a slot borrowed
                                  unless --discard
  merge -m TITLE [-m BODY]...     in a slot: merge its branch into main ("merge(scope): ...")
        [--docs-unchanged "DOC: WHY"]...
                                  DOC describes code the branch changes and still holds
  merge --continue [-m BODY]...   after resolving conflicts (git add) or moving CHANGELOG lines
  merge --abort                   give up this merge; the slot goes back to its branch
"""

CONFIG_REL_PATH = Path("tools") / "worktree_config.py"

# 每个槽位都是一份独立的工作树和构建缓存；超过时由用户确认后 add --force
MAX_SLOTS = 3
MAIN_REF = "refs/heads/main"
# 发版只在 main 上做，任务分支只往 [Unreleased] 下加条目；多应用仓库每个应用一份，任何目录下的都算
CHANGELOG_NAME = "CHANGELOG.md"
MERGE_TITLE_PATTERN = re.compile(r"merge\(([^)]+)\): \S")
COMMIT_SCOPE_PATTERN = re.compile(r"[a-z]+\(([^)]+)\)!?: ")
FRONT_MATTER = re.compile(r"---\n(.*?)^---$", re.DOTALL | re.MULTILINE)
# 后面直接跟着一个值的 code: 是别的系统的字段，不是路径列表
CODE_KEY = re.compile(r"^code:[ \t]*(?:\[|$)", re.MULTILINE)
CODE_LIST = re.compile(r"^code:[ \t]*\n((?:[ \t]*- .+\n)+)", re.MULTILINE)

TAKE_LOCK = "worktree-take.lock"
MERGE_LOCK = "worktree-merge.lock"
# 合入状态目录，放在槽位自己的 git 目录里
MERGE_STATE = "worktree-merge"
# 借用标记，放在槽位自己的 git 目录里，槽位删除时随登记信息一起消失
BORROW_FILE = "worktree-borrow.json"
BORROW_CLAIM = "worktree-borrow.owner"
TASK_FILE = "worktree-task-id"
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# 临时槽位删除前先改成以此开头的名字
REMOVING_PREFIX = ".removing-"
# Windows 目录链接（Junction）的重解析标记；Path.is_junction 要到 Python 3.12 才有
JUNCTION_TAG = 0xA0000003
# 建锁文件和写入内容之间有一瞬间内容为空；空了这么久还没写进去，就是持有者在这中间崩溃了
UNREADABLE_LOCK_AGE = 10.0
EXIT_PAUSED = 3

TAKE_LOCK_HINT = "if pid {pid} is gone, delete {path}"
MERGE_LOCK_HINT = (
    "a paused merge keeps it after its process exits: delete {path} only if pid {pid}"
    " is gone and status does not show {note} as merging"
)


class Die(Exception):
    """出错退出，退出码 1。"""


class Paused(Exception):
    """合入有意停下等人处理，退出码 3：合入锁和状态目录留给 --continue / --abort。"""


@dataclass(frozen=True)
class Check:
    """合入检查项：check_env 在提交合并前运行，commands 在提交合并后按序执行。

    commands 可以是命令序列（如 [["pytest"]]），也可以是接收 (here, main_tip, commit)
    并返回命令序列的可调用对象。
    """

    name: str
    commands: Any
    check_env: Any = None


def no_project_checks(_here: Path, _paths: list[str]) -> list[Check]:
    return []


def load_project_checks(here: Path):
    """从工作树的 tools/worktree_config.py 取 select_project_checks(here, paths) -> [Check]。

    paths 是合并相对 main 改动的路径；文件或函数不存在时仓库没有自己的检查。
    """
    config_path = here / CONFIG_REL_PATH
    if not config_path.is_file():
        return no_project_checks
    # 脚本以 __main__ 运行时先注册自身为 worktree 模块，免得 worktree_config.py
    # 执行 `from worktree import Check, Die` 时把本文件二次加载成另一份类对象
    sys.modules.setdefault("worktree", sys.modules[__name__])
    # 直接编译源码而不走 import：import 会在被操作仓库的 tools/ 下写 __pycache__（没被忽略时合入停在
    # 未跟踪文件上），而且同一秒内改成同样长度的配置会读到旧缓存
    module = types.ModuleType("_worktree_project_config")
    module.__file__ = str(config_path)
    try:
        code = compile(
            config_path.read_bytes(), str(config_path), "exec", dont_inherit=True
        )
        exec(code, module.__dict__)
    except Die:
        raise
    except Exception as e:
        raise Die(f"failed to load {config_path}: {e}") from e

    selector = getattr(module, "select_project_checks", no_project_checks)
    if not callable(selector):
        raise Die(f"select_project_checks in {CONFIG_REL_PATH} must be callable")
    return selector


# ---- 命令执行 ----


def run(cmd, cwd):
    """运行命令并取回输出；git 输出一律按 UTF-8 解码，不受 Windows 本地代码页影响。"""
    return subprocess.run(
        cmd,
        cwd=cwd,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )


def show(cmd, cwd):
    """运行命令，输出直接给用户看。stdout 也转到 stderr：本脚本的 stdout 只放 add / take 打印的槽位路径。"""
    sys.stdout.flush()
    sys.stderr.flush()
    return subprocess.run(cmd, cwd=cwd, check=False, stdout=sys.stderr).returncode == 0


def git(cwd, *args):
    result = run(["git", "-c", "core.quotepath=off", *args], cwd)
    if result.returncode != 0:
        raise Die(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def git_ok(cwd, *args):
    return run(["git", *args], cwd).returncode == 0


def rev(cwd, name):
    return git(cwd, "rev-parse", "--verify", "--quiet", name).strip()


def lines(text):
    return [line for line in text.splitlines() if line]


def nul_separated(text):
    return [item for item in text.split("\0") if item]


def is_junction(path):
    return (
        os.path.lexists(path)
        and getattr(os.lstat(path), "st_reparse_tag", 0) == JUNCTION_TAG
    )


def is_link(path):
    return os.path.islink(path) or is_junction(path)


def delete_path(path):
    """删除文件或整个目录；遇到符号链接和 Junction 只删链接本身，不碰链接目标。"""

    def make_writable_and_retry(func, p, _):
        # 只读文件（如 git 的对象文件）在 Windows 上要先去掉只读属性才删得掉
        os.chmod(p, stat.S_IRWXU)
        func(p)

    try:
        if is_link(path):
            os.unlink(path)
        elif not path.is_dir():
            try:
                os.unlink(path)
            except PermissionError:
                make_writable_and_retry(os.unlink, path, None)
        elif sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=make_writable_and_retry)
        else:
            shutil.rmtree(path, onerror=make_writable_and_retry)
    except OSError as e:
        raise Die(f"could not delete {path}: {e}") from e


def same_path(a, b):
    def norm(p):
        return os.path.normcase(os.path.realpath(p))

    return norm(a) == norm(b)


# ---- 仓库与槽位 ----


@dataclass(frozen=True)
class Repo:
    here: Path  # 本脚本所在的工作树
    main: Path  # 主检出
    common: Path  # git 公共目录

    @property
    def slots_dir(self):
        return self.main.parent / f"{self.main.name}.worktrees"

    @property
    def take_lock(self):
        return self.common / TAKE_LOCK

    @property
    def merge_lock(self):
        return self.common / MERGE_LOCK


def worktrees(cwd):
    """所有工作树的路径，第一个是主检出。"""
    prefix = "worktree "
    out = git(cwd, "worktree", "list", "--porcelain")
    return [
        Path(line[len(prefix) :])
        for line in out.splitlines()
        if line.startswith(prefix)
    ]


def load_repo():
    here = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    common = git(
        here, "rev-parse", "--path-format=absolute", "--git-common-dir"
    ).strip()
    if not git_ok(here, "show-ref", "--verify", "--quiet", "refs/heads/main"):
        raise Die(f"{here} has no local main branch: slots branch from and merge into main")
    repo = Repo(here=here, main=worktrees(here)[0], common=Path(common))
    if is_link(repo.slots_dir):
        raise Die(f"slots directory is a link: {repo.slots_dir}")
    return repo


def slots(repo):
    return [
        path
        for path in worktrees(repo.here)[1:]
        if same_path(path.parent, repo.slots_dir) and path.is_dir()
    ]


def current_branch(path):
    return git(path, "branch", "--show-current").strip()


def is_clean(path):
    return not slot_status(path)


def slot_status(path):
    return git(path, "status", "--porcelain", "--ignore-submodules=none", "--untracked-files=normal")


def git_dir(path):
    return Path(git(path, "rev-parse", "--absolute-git-dir").strip())


def state_dir(path):
    return git_dir(path) / MERGE_STATE


def is_merging(path):
    try:
        return state_dir(path).is_dir()
    except Die:
        return False


@dataclass(frozen=True)
class Borrow:
    task: str
    task_id: str
    borrow_id: str
    since: str
    commit: str
    temporary: bool
    slot: str
    device: int
    inode: int
    leftovers: list[str]

    @property
    def claim(self):
        # 标记丢失或临时属性被改写时，保留独立的归属信息，防止二次借出、错误删除。
        return f"{self.task} {self.task_id} {self.borrow_id} {self.temporary}"

    def identifies(self, path):
        info = path.lstat()
        return (self.device, self.inode) == (info.st_dev, info.st_ino) and not is_link(path)


def write_atomic(path, text):
    staging = path.with_name(f"{path.name}.{uuid4().hex}.new")
    try:
        staging.write_text(text, encoding="utf-8")
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)


def parse_borrow(path):
    # 损坏的标记不能把常驻槽位变成可删除的临时槽位。
    try:
        if is_link(path):
            raise ValueError("unexpected link")
        data = json.loads(path.read_text("utf-8"))
        record = Borrow(**data)
        if not (
            SAFE_NAME.fullmatch(record.task)
            and re.fullmatch(r"(?:slot|named)-[0-9a-f]{32}|record-[0-9a-f]+-[0-9a-f]+", record.task_id)
            and re.fullmatch(r"[0-9a-f]{32}", record.borrow_id)
            and SAFE_NAME.fullmatch(record.slot)
            and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", record.commit)
            and type(record.temporary) is bool
            and type(record.device) is int and type(record.inode) is int
            and isinstance(record.leftovers, list)
            and all(isinstance(name, str) for name in record.leftovers)
        ):
            raise ValueError("unexpected fields")
        datetime.fromisoformat(record.since)
    except (TypeError, ValueError) as error:
        raise Die(f"invalid borrow record in {path}: {error}") from error
    return record


def read_borrow(slot):
    if is_link(slot):
        raise Die(f"invalid borrow directory: {slot}")
    admin = git_dir(slot)
    claim = admin / BORROW_CLAIM
    try:
        record = parse_borrow(admin / BORROW_FILE)
    except FileNotFoundError:
        if os.path.lexists(claim):
            raise Die(f"invalid borrow record for {slot}: missing {BORROW_FILE}")
        return None
    if record.slot != slot.name or not record.identifies(slot):
        raise Die(f"invalid borrow record for {slot}: directory identity changed")
    if is_link(claim) or not claim.is_file() or claim.read_bytes() != record.claim.encode("ascii"):
        raise Die(f"invalid borrow record for {slot}: owner mismatch")
    return record


def is_idle(path):
    return (
        not current_branch(path)
        and is_clean(path)
        and not is_merging(path)
        and not (git_dir(path) / "locked").exists()
        and read_borrow(path) is None
    )


def permanent_slots(repo):
    """计入槽位上限的槽位：临时槽位随任务删除，不占名额。"""
    out = []
    for slot in slots(repo):
        borrowed = read_borrow(slot)
        if borrowed is None or not borrowed.temporary:
            out.append(slot)
    return out


def sync_submodules(path):
    """子模块检出跟上当前提交记录的版本。无 .gitmodules 时跳过，避免无子模块仓库多余调用 git。"""
    if not (path / ".gitmodules").is_file():
        return True
    return show(["git", "submodule", "update", "--init", "--recursive"], path)


# ---- 锁 ----


@dataclass(frozen=True)
class Holder:
    pid: int
    since: str
    note: str


def parse_holder(text):
    parts = text.split("|", 2)
    if len(parts) != 3 or not parts[0].isdigit():
        return None
    return Holder(pid=int(parts[0]), since=parts[1], note=parts[2])


def read_text(path):
    try:
        return path.read_text("utf-8")
    except FileNotFoundError:
        return None


def process_alive(pid):
    if sys.platform == "win32":
        return _windows_process_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _windows_process_alive(pid):
    # Windows 上 os.kill(pid, 0) 的 0 是 CTRL_C_EVENT，会向对方发信号；只能打开进程句柄查退出码
    import ctypes
    from ctypes import wintypes

    process_query_limited_information = 0x1000
    error_access_denied = 5
    still_active = 259

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    if not 0 < pid <= 0xFFFFFFFF:
        return False
    handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
    if not handle:
        # 拒绝访问说明进程在（属于别的用户或权限更高）；其余错误是进程不存在
        return ctypes.get_last_error() == error_access_denied
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == still_active
    finally:
        kernel32.CloseHandle(handle)


def take_lock_stale(holder):
    return not process_alive(holder.pid)


def merge_lock_stale(holder):
    if process_alive(holder.pid):
        return False
    slot = Path(holder.note) if holder.note else None
    return not (slot and slot.is_dir() and is_merging(slot))


def lock_io(operation, *args, **kwargs):
    # Windows 上并发关句柄时，创建、读取和删除锁都可能短暂拒绝访问。
    for _ in range(20):
        try:
            return operation(*args, **kwargs)
        except PermissionError:
            time.sleep(0.05)
    return operation(*args, **kwargs)


@contextmanager
def slot_lock(repo):
    acquire_lock(repo.take_lock, "", take_lock_stale, TAKE_LOCK_HINT)
    try:
        yield
    finally:
        release_lock(repo.take_lock)


def acquire_lock(path, note, is_stale, hint="", poll=5.0):
    """O_CREAT|O_EXCL 建文件是原子的，建成的人拿到锁；拿不到时清掉失效的锁，否则等。"""
    content = f"{os.getpid()}|{datetime.now().isoformat(timespec='seconds')}|{note}"
    announced = False
    while True:
        try:
            fd = lock_io(os.open, path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(content)
            return
        held = lock_io(read_text, path)
        if held is None:
            continue
        holder = parse_holder(held)
        if holder is None:
            try:
                stale = time.time() - lock_io(path.stat).st_mtime > UNREADABLE_LOCK_AGE
            except FileNotFoundError:
                continue
            if not stale:
                time.sleep(min(poll, 0.1))
                continue
        elif not is_stale(holder):
            if not announced:
                advice = hint.format(pid=holder.pid, path=path, note=holder.note)
                print(
                    f"waiting for {path.name}: held by {holder.note or '(no slot)'}"
                    f" (pid {holder.pid}, since {holder.since}); {advice}",
                    file=sys.stderr,
                )
                announced = True
            time.sleep(poll)
            continue
        print(f"removing stale lock {path.name} ({held})", file=sys.stderr)
        # 再读一次：刚才那一刻之后它可能已被别人清掉并重新拿到
        if lock_io(read_text, path) == held:
            try:
                path.unlink()
            except OSError:
                pass


def release_lock(path):
    lock_io(path.unlink, missing_ok=True)


# ---- status / add / take / borrow / release ----


def cmd_status(repo):
    print(
        "main: " + git(repo.here, "log", "-1", "--format=%h %s", MAIN_REF, "--").strip()
    )
    held = read_text(repo.merge_lock)
    holder = parse_holder(held) if held is not None else None
    if held is None:
        print("merge lock: free")
    elif holder is None:
        print(f"merge lock: unreadable ({repo.merge_lock})")
    else:
        print(
            f"merge lock: held by {holder.note} since {holder.since} (pid {holder.pid})"
        )
    for slot in slots(repo):
        try:
            borrowed = read_borrow(slot)
        except (Die, OSError) as error:
            print(f"{slot.name:<8} unavailable: {error}")
            continue
        if is_merging(slot):
            state = "merging"
        elif borrowed is not None:
            state = "borrowed"
        elif is_idle(slot):
            state = "idle"
        else:
            state = "busy"
        tree = "clean" if is_clean(slot) else "dirty"
        branch = current_branch(slot) or "(detached)"
        ahead = git(slot, "rev-list", "--count", f"{MAIN_REF}..HEAD").strip()
        behind = git(slot, "rev-list", "--count", f"HEAD..{MAIN_REF}").strip()
        print(
            f"{slot.name:<8} {state:<8} {tree:<6} {branch:<28} +{ahead} -{behind} vs main"
        )
        if borrowed is not None:
            kind = "temporary, " if borrowed.temporary else ""
            print(f"         {kind}for {borrowed.task} since {borrowed.since}")
            if not task_exists(repo, borrowed.task):
                print(
                    f"         no branch or task record is named {borrowed.task}: if that"
                    f" task is over, run {CLI} release --for {borrowed.task}"
                )
    for record in pending_removals(repo):
        print(f"unfinished removal: {removal_dir(repo, record)}; run {CLI} release --for {record.task}")
    for path in worktrees(repo.here)[1:]:
        if not path.is_dir():
            print(f"missing worktree: {path} (git worktree prune)")
        elif not same_path(path.parent, repo.slots_dir):
            print(f"not a slot: {path}")


def scratch_ignored(path):
    """任务记录写在工作树的 scratch/tasks/<分支名>/：没被忽略时它们是未跟踪文件，
    槽位不再空闲，合入也会停在未跟踪文件上。

    查询路径带结尾斜杠，目录还不存在时也能匹配 /scratch/ 这种只匹配目录的模式。
    """
    return git_ok(path, "check-ignore", "--quiet", "--no-index", "scratch/")


def new_slot(repo, revision, name=None):
    """新增一个 detach 在 revision 的工作树，子模块由调用方同步。"""
    if name is None:
        numbers = [int(p.name) for p in slots(repo) if p.name.isdigit()]
        name = str(max(numbers, default=0) + 1)
    path = repo.slots_dir / name
    if path.exists():
        raise Die(f"{path} already exists")
    repo.slots_dir.mkdir(parents=True, exist_ok=True)
    git(repo.here, "worktree", "add", "--quiet", "--detach", str(path), revision)
    return path


def add_slot(repo, name=None, force=False):
    count = len(permanent_slots(repo))
    if count >= MAX_SLOTS and not force:
        raise Die(
            f"there are already {count} slots (limit {MAX_SLOTS});"
            " each new slot creates a separate working tree and build/cache"
            f" directory: ask the user, then run {CLI} add --force"
        )
    if name is not None and not SAFE_NAME.fullmatch(name):
        raise Die(f"invalid slot name: {name}")
    path = new_slot(repo, MAIN_REF, name)
    if not sync_submodules(path):
        raise Die(
            f"slot {path} was added but its submodules failed to update;"
            f" fix that, then run: git -C {path} submodule update --init --recursive"
        )
    return path


def cmd_add(repo, name, force):
    with slot_lock(repo):
        path = add_slot(repo, name, force)
    print(os.path.normpath(path))


def check_branch_name(repo, branch):
    # 分支名同时是任务记录的目录名
    if "/" in branch:
        raise Die(f"branch name may not contain '/': {branch}")
    if not SAFE_NAME.fullmatch(branch) or not git_ok(
        repo.here, "check-ref-format", "--branch", branch
    ):
        raise Die(f"invalid branch name: {branch}")
    if git_ok(repo.here, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"):
        raise Die(f"branch {branch} already exists")


def cmd_take(repo, branch):
    with slot_lock(repo):
        check_branch_name(repo, branch)
        if existing_task_id(repo, branch):
            raise Die(f"slots are still borrowed for {branch}: run {CLI} release --for {branch}")
        slot = reusable(repo, MAIN_REF)
        if slot is None:
            count = len(permanent_slots(repo))
            if count >= MAX_SLOTS:
                raise Die(
                    f"no idle slot and already {count} slots (limit {MAX_SLOTS}):"
                    f" ask the user, then run {CLI} add --force"
                    " and take again"
                )
            slot = add_slot(repo)
        previous = rev(slot, "HEAD")
        git(slot, "switch", "--quiet", "--no-overwrite-ignore", "-c", branch, MAIN_REF)
        # 切到 main 之后才查：这时槽位里的 .gitignore 才是 main 上提交的那份
        if not scratch_ignored(slot):
            git_ok(slot, "switch", "--quiet", "--detach", previous)
            git_ok(slot, "branch", "--quiet", "-D", branch)
            raise Die(
                "scratch/ is not ignored on main, so task records there would be"
                " untracked files: ask the user, then add /scratch/ to .gitignore,"
                " commit it on main and take again"
            )
        write_atomic(git_dir(slot) / TASK_FILE, f"{branch} slot-{uuid4().hex}")
    # 复用的槽位还停在上次的合并提交，子模块要跟上 main
    if not sync_submodules(slot):
        raise Die(
            f"{branch} is ready in {slot}, but its submodules failed to update;"
            f" fix that, then run: git -C {slot} submodule update --init --recursive"
        )
    print(os.path.normpath(slot))


def task_name(repo, given):
    task = given if given is not None else current_branch(repo.here)
    if task in ("", "main"):
        raise Die("no task branch is checked out here: name the task with --for TASK")
    if not SAFE_NAME.fullmatch(task):
        raise Die(f"invalid task name: {task}")
    return task


def task_exists(repo, task):
    return (
        git_ok(repo.here, "show-ref", "--verify", "--quiet", f"refs/heads/{task}")
        or (repo.main / "scratch" / "tasks" / task).is_dir()
    )


def owner_id(repo, task):
    # 合入会分离 HEAD；任务标识保留到下一次 take。
    try:
        owner = read_text(git_dir(repo.here) / TASK_FILE)
    except UnicodeDecodeError as error:
        raise Die(f"invalid task identity for {task}") from error
    if owner is not None:
        name, _, token = owner.partition(" ")
        if name == task:
            if not re.fullmatch(r"slot-[0-9a-f]{32}", token):
                raise Die(f"invalid task identity for {task}")
            return token
    folder = repo.main / "scratch" / "tasks" / task
    if folder.is_dir():
        info = folder.stat()
        return f"record-{info.st_dev:x}-{info.st_ino:x}"
    return None


def pending_removals(repo):
    for path in sorted(repo.common.glob("worktree-removal-*.json")):
        record = parse_borrow(path)
        if not record.temporary or path != removal_file(repo, record):
            raise Die(f"invalid borrow removal record: {path}")
        yield record


def removal_file(repo, record):
    return repo.common / f"worktree-removal-{record.borrow_id}.json"


def removal_dir(repo, record):
    return repo.slots_dir / f"{REMOVING_PREFIX}{record.borrow_id}"


def existing_task_id(repo, task):
    ids = {r.task_id for r in pending_removals(repo) if r.task == task}
    for slot in slots(repo):
        r = read_borrow(slot)
        if r is not None and r.task == task:
            ids.add(r.task_id)
    if len(ids) > 1:
        raise Die(f"multiple outstanding task identities for {task}")
    return next(iter(ids), None)


def untracked(repo, slot):
    # 同一目录里可能既有旧缓存又有新补丁，不能用目录名代替文件清单。
    ignore = repo.main / ".gitignore"
    extra = [f"--exclude-from={ignore}"] if ignore.is_file() else []
    return nul_separated(git(slot, "ls-files", "-z", "--others", "--exclude-standard", *extra))


def tracked_junctions(slot):
    if sys.platform != "win32":
        return []
    seen = set()
    found = []
    for name in nul_separated(git(slot, "ls-files", "-z")):
        parts = name.split("/")
        for i in range(1, len(parts) + 1):
            parent = "/".join(parts[:i])
            if parent not in seen:
                seen.add(parent)
                if is_junction(slot / parent):
                    found.append(parent)
            if parent in found:
                break
    return found


def check_module(parent, child):
    if not git_dir(child).resolve().is_relative_to(git_dir(parent).resolve() / "modules"):
        raise Die(f"unexpected submodule repository: {child}")


def modules(slot):
    for entry in nul_separated(git(slot, "ls-files", "--stage", "-z")):
        meta, path = entry.split("\t", 1)
        if meta.startswith("160000 "):
            child = slot / path
            if (child / ".git").exists():
                check_module(slot, child)
                yield child, meta.split()[1]


def blockers(slot, commit):
    """Return paths Git might overwrite, including those inside initialized gitlinks."""
    junctions = tracked_junctions(slot)
    if junctions:
        return junctions
    others = {
        os.path.normcase(path.rstrip("/"))
        for path in nul_separated(git(slot, "ls-files", "-z", "--others", "--directory"))
    }
    found = []
    for entry in nul_separated(git(slot, "ls-tree", "-r", "-z", "--full-tree", commit)):
        meta, path = entry.split("\t", 1)
        mode, _, oid = meta.split()
        parts = path.split("/")
        prefixes = ["/".join(parts[:n]) for n in range(1, len(parts) + 1)]
        while prefixes and os.path.normcase(prefixes[0]) not in others:
            prefixes.pop(0)
        for prefix in prefixes:
            target = slot / prefix
            if not os.path.lexists(target):
                break
            if is_link(target) or not target.is_dir() or (mode != "160000" and prefix == path):
                found.append(prefix)
                break
        else:
            if mode != "160000":
                continue
            child = slot / path
            if not child.is_dir():
                continue
            if not (child / ".git").exists():
                if any(child.iterdir()):
                    raise Die(f"cannot reuse a nonempty submodule directory: {child}")
                continue
            check_module(slot, child)
            found.extend(f"{path}/{name}" for name in blockers(child, oid))
    return list(dict.fromkeys(found))


def reusable(repo, commit):
    for slot in slots(repo):
        if not SAFE_NAME.fullmatch(slot.name) or not is_idle(slot):
            continue
        try:
            if not blockers(slot, commit):
                return slot
        except (Die, OSError) as error:
            # 子模块里可能还没有目标提交，无法预检就另取一个槽位。
            print(f"skipping slot {slot.name}: {error}", file=sys.stderr)
    return None


def resolve_revision(here, revision):
    name = re.split(r"[~^@:]", revision, maxsplit=1)[0]
    if name and name != "HEAD" and not name.startswith("refs/"):
        branch = f"refs/heads/{name}"
        if git_ok(here, "show-ref", "--verify", "--quiet", branch):
            revision = branch + revision[len(name):]
    result = run(
        ["git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{revision}^{{commit}}"],
        here,
    )
    if result.returncode:
        raise Die(f"not a commit: {revision}")
    return result.stdout.strip()


def cmd_borrow(repo, revision, task):
    commit = resolve_revision(repo.here, revision)
    with slot_lock(repo):
        owner = owner_id(repo, task)
        existing = existing_task_id(repo, task)
        if existing and existing != owner and (owner or not existing.startswith("named-")):
            raise Die(f"slots are still borrowed by a different task named {task}")
        if not owner and git_ok(repo.main, "show-ref", "--verify", "--quiet", f"refs/heads/{task}"):
            raise Die(f"borrow from the task slot for {task}")
        slot = reusable(repo, commit)
        temporary = slot is None
        if temporary:
            slot = new_slot(repo, commit)
        else:
            git(slot, "switch", "--quiet", "--no-overwrite-ignore", "--detach", commit)
        info = slot.lstat()
        borrowed = Borrow(
            task=task,
            task_id=owner or existing or f"named-{uuid4().hex}",
            borrow_id=uuid4().hex,
            since=datetime.now().isoformat(timespec="seconds"),
            commit=commit,
            temporary=temporary,
            slot=slot.name,
            device=info.st_dev,
            inode=info.st_ino,
            leftovers=untracked(repo, slot),
        )
        admin = git_dir(slot)
        write_atomic(admin / BORROW_CLAIM, borrowed.claim)
        write_atomic(admin / BORROW_FILE, json.dumps(asdict(borrowed)))
        if not sync_submodules(slot):
            raise Die(
                f"slot {slot} is borrowed for {task}, but its submodules failed to update;"
                f" fix that, then run: git -C {slot} submodule update --init --recursive"
            )
    kind = "temporary slot" if temporary else "idle slot, with its old build files"
    print(f"borrowed for {task}: {kind}", file=sys.stderr)
    print(os.path.normpath(slot))


def module_changes(slot, temporary):
    for child, pinned in modules(slot):
        if not is_clean(child):
            yield f"modified submodule {child}"
        if temporary:
            # 临时槽位注销时子模块的本地分支也会被删掉，即使 HEAD 已经切回原提交。
            log = git(
                child, "log", "--format=%h %s", "HEAD", "--branches", "--not", pinned, "--remotes"
            )
            for line in lines(log):
                yield f"local submodule commit {child}: {line}"
        yield from module_changes(child, temporary)


def unsaved(repo, slot, borrowed):
    out = [line for line in lines(slot_status(slot)) if not line.startswith("??")]
    out.extend(module_changes(slot, borrowed.temporary))
    known = set(borrowed.leftovers)
    out += [f"?? {p}" for p in untracked(repo, slot) if p not in known]
    refs = ["--branches", "--tags", "--remotes"]
    log = ["log", "--format=commit %h %s", "HEAD", "--not", borrowed.commit, *refs]
    return out + lines(git(slot, *log))


def finish_removal(repo, record):
    # Git 注销工作树会删掉它的标记，删除凭据在公共目录里保留到整个目录删完。
    trash = removal_dir(repo, record)
    slot = repo.slots_dir / record.slot
    if os.path.lexists(trash):
        if not record.identifies(trash):
            raise Die(f"refusing to remove a different directory: {trash}")
        if not os.path.lexists(slot) and slot in worktrees(repo.main):
            # 改名后中断，登记仍在。复原后重新检查未保存的工作。
            trash.rename(slot)
        else:
            delete_path(trash)
    removal_file(repo, record).unlink()


def remove_slot(repo, slot, borrowed):
    trash = removal_dir(repo, borrowed)
    receipt = removal_file(repo, borrowed)
    if os.path.lexists(trash) or receipt.exists():
        raise Die(f"unfinished removal for {slot}")
    write_atomic(receipt, json.dumps(asdict(borrowed)))
    try:
        slot.rename(trash)
    except OSError as error:
        receipt.unlink()
        raise Die(
            f"it is in use and nothing was deleted ({error.strerror}): close the programs"
            f" and terminals working in {slot}"
        ) from error
    try:
        git(repo.main, "worktree", "remove", "--force", str(slot))
    except (Die, OSError):
        finish_removal(repo, borrowed)
        raise
    finish_removal(repo, borrowed)


def discard_changes(slot, paths):
    # 路径可能在链接目标内，沿途遇到的第一个链接就是删除边界。
    for name in paths:
        target = slot
        for part in Path(name).parts:
            target /= part
            if is_link(target):
                delete_path(target)
                break
        else:
            if target.is_file():
                delete_path(target)
    for name in tracked_junctions(slot):
        delete_path(slot / name)
    git(slot, "-c", "submodule.recurse=false", "reset", "--quiet", "--hard")
    for child, _ in modules(slot):
        others = git(child, "ls-files", "-z", "--others", "--exclude-standard")
        discard_changes(child, nul_separated(others))


def release_slot(repo, slot, borrowed, discard):
    if (git_dir(slot) / "locked").exists():
        raise Die("worktree is locked; unlock it before release")
    left = [] if discard else unsaved(repo, slot, borrowed)
    if left:
        shown = left[:10] + ([f"... {len(left) - 10} more"] if len(left) > 10 else [])
        raise Die("it has unsaved work:" + "".join(f"\n    {line}" for line in shown))
    if borrowed.temporary:
        remove_slot(repo, slot, borrowed)
        print(f"slot {slot.name}: temporary, deleted")
        return
    if discard:
        discard_changes(slot, set(untracked(repo, slot)) - set(borrowed.leftovers))
    commit = rev(repo.main, MAIN_REF)
    while in_the_way := blockers(slot, commit):
        if not discard or any(
            not is_link(slot / name) or name in borrowed.leftovers for name in in_the_way
        ):
            raise Die(f"these are in the way of files on main: {', '.join(in_the_way)}")
        for name in in_the_way:
            delete_path(slot / name)
    git(slot, "switch", "--quiet", "--no-overwrite-ignore", "--detach", commit)
    if not sync_submodules(slot):
        raise Die("its submodules failed to update")
    # 忽略规则可能已变，留下原缓存供用户处理。
    if not is_clean(slot):
        raise Die(f"it is not clean on main: see git -C {slot} status")
    admin = git_dir(slot)
    (admin / BORROW_FILE).unlink()
    (admin / BORROW_CLAIM).unlink()
    print(f"slot {slot.name}: idle")


def release_task(repo, task, discard=False):
    problems = []
    try:
        with slot_lock(repo):
            owner = owner_id(repo, task)
            removed = False
            for record in pending_removals(repo):
                if record.task == task and (owner is None or record.task_id == owner):
                    try:
                        finish_removal(repo, record)
                        removed = True
                    except (Die, OSError) as error:
                        problems.append(str(error))
            for slot in slots(repo):
                try:
                    borrowed = read_borrow(slot)
                    if borrowed is None or borrowed.task != task:
                        continue
                    if owner and borrowed.task_id != owner:
                        raise Die("borrowed by a different task instance")
                    if not owner and borrowed.task_id.startswith("slot-") and git_ok(
                        repo.main, "show-ref", "--verify", "--quiet", f"refs/heads/{task}"
                    ):
                        raise Die("release from the owning task slot")
                    release_slot(repo, slot, borrowed, discard)
                    removed |= borrowed.temporary
                except (Die, OSError) as error:
                    problems.append(f"slot {slot.name} could not be released: {error}")
            if removed and repo.slots_dir.is_dir() and not any(repo.slots_dir.iterdir()):
                repo.slots_dir.rmdir()
    except (Die, OSError) as error:
        problems.append(str(error))
    if problems:
        problems.append(
            f"deal with that, then run {CLI} release --for {task}"
            " (--discard drops unsaved work)"
        )
    return problems


def cmd_release(repo, task, discard):
    problems = release_task(repo, task, discard)
    if problems:
        raise Die("\n".join(problems))


# ---- merge ----


def changed_paths(here, *revs, under=()):
    """revs 之间改动的路径，给了 under 时只取这些 git 路径模式下的。

    重命名按删除加新增列出：挪出检查路径的文件也要触发检查。
    """
    return lines(git(here, "diff", "--name-only", "--no-renames", *revs, "--", *under))


def has_precommit(path):
    return (path / ".pre-commit-config.yaml").is_file()


def require_precommit():
    if not shutil.which("pre-commit"):
        raise Die("pre-commit is not installed: pip install pre-commit")


def select_checks(here, paths, project_checks=no_project_checks):
    checks = []
    if has_precommit(here):
        checks.append(
            Check(
                name="pre-commit",
                commands=lambda _here, main_tip, commit: [
                    ["pre-commit", "run", "--from-ref", main_tip, "--to-ref", commit]
                ],
                check_env=require_precommit,
            )
        )
    try:
        selected = project_checks(here, list(paths))
    except Die:
        raise
    except Exception as e:
        raise Die(f"select_project_checks in {CONFIG_REL_PATH} failed: {e}") from e
    for item in selected:
        if not isinstance(item, Check):
            raise Die(
                f"select_project_checks in {CONFIG_REL_PATH} must return Check items"
            )
        checks.append(item)
    return checks


def check_environment(checks):
    """合入检查要的工具和环境先查好，免得提交合并之后才失败、把已解决的冲突一并回退。"""
    for check in checks:
        if check.check_env is None:
            continue
        try:
            check.check_env()
        except Die:
            raise
        except RuntimeError as e:
            raise Die(str(e)) from e


def run_check(check, here, main_tip, commit):
    cmds = (
        check.commands(here, main_tip, commit)
        if callable(check.commands)
        else check.commands
    )
    for cmd in cmds:
        if not show(cmd, here):
            raise Die(f"merge check failed: {check.name} ({' '.join(cmd)})")


def unreleased(text):
    """CHANGELOG 中 Unreleased 一节的行。Unreleased 是唯一不以数字开头的「## [」标题。"""
    out = set()
    on = False
    for line in text.splitlines():
        if line.startswith("## ["):
            on = not line[4:5].isdigit()
        elif on:
            out.add(line)
    return out


def added_lines(here, base, branch, path):
    out = []
    in_hunk = False
    for line in git(here, "diff", "-U0", base, branch, "--", path).splitlines():
        if line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            out.append(line[1:])
    return out


def changelog_misplaced(here, main_tip, task):
    """任务分支（提交 task）改动的每个 CHANGELOG.md 里，加在 Unreleased 下、
    在合并结果（暂存区）里却已不在 Unreleased 下的行，各带上文件路径。

    分支拉出之后 main 发过版时，这些行在三方合并里不冲突，却会落到刚发布的版本下面。
    """

    def show_file(spec):
        result = run(["git", "show", spec], here)
        return result.stdout if result.returncode == 0 else ""

    base = git(here, "merge-base", main_tip, task).strip()
    out = []
    for path in changed_paths(here, base, task):
        if path.rsplit("/", 1)[-1] != CHANGELOG_NAME:
            continue
        theirs = unreleased(show_file(f"{task}:{path}"))
        merged = unreleased(show_file(f":{path}"))
        out += [
            f"{path}: {line}"
            for line in added_lines(here, base, task, path)
            if line.strip() and line in theirs and line not in merged
        ]
    return out


def described_code(doc):
    """文档 front matter 的 code: 列出的路径和 glob；没有这一项时为空。

    标准库没有 YAML 解析器，只认 feature-doc skill 规定的写法：一行一项的列表。
    """
    front = FRONT_MATTER.match(doc.read_text("utf-8-sig", errors="replace"))
    if not front or not CODE_KEY.search(front.group(1)):
        return []
    block = CODE_LIST.search(front.group(1))
    if not block:
        raise Die(f"{doc}: write code: as a list, one '  - <path or glob>' per line")
    items = (line.split("- ", 1)[1] for line in block.group(1).splitlines())
    return [item.split(" #", 1)[0].strip().strip("'\"") for item in items]


def outdated_docs(here, task):
    """任务分支改了它们描述的代码、自己却没改的文档，各带上改到的代码路径。

    只看分支自己的改动，所以拿锁之前就能判断，main 之后怎么动都不影响结论。
    """
    span = f"{MAIN_REF}...{task}"
    changed = set(changed_paths(here, span))
    out = {}
    for doc in lines(git(here, "ls-files", "--", "*.md")):
        if doc in changed:
            continue
        under = [f":(glob){pattern}" for pattern in described_code(here / doc)]
        touched = changed_paths(here, span, under=under) if under else []
        if touched:
            out[doc] = touched
    return out


def check_docs(here, task, reasons):
    """reasons 是用户给出的「文档 -> 为什么不用改」，只能用在确实被列出的文档上。"""
    outdated = outdated_docs(here, task)
    unknown = [doc for doc in reasons if doc not in outdated]
    if unknown:
        raise Die(
            f"--docs-unchanged names {', '.join(unknown)}, but this merge needs no"
            " reason for it: give the doc's path exactly as merge lists it"
        )
    missing = {doc: paths for doc, paths in outdated.items() if doc not in reasons}
    if missing:
        listing = "\n".join(
            f"  {doc}\n" + "\n".join(f"    {p}" for p in paths)
            for doc, paths in missing.items()
        )
        raise Die(
            "this branch changes code these docs describe, but not the docs:\n"
            f"{listing}\n"
            "Update each doc and commit it on the branch, or merge again with, for"
            " each doc that still holds:\n"
            '  --docs-unchanged "<doc>: <why it still holds>"'
        )


def main_checkout_ready(repo):
    if current_branch(repo.main) != "main":
        raise Die(f"the main checkout {repo.main} is not on main")
    changed = lines(git(repo.main, "status", "--porcelain", "--untracked-files=no"))
    if changed:
        raise Die(
            f"the main checkout {repo.main} has uncommitted changes to tracked files"
            f" ({'; '.join(changed[:5])}): commit or stash them first; for a submodule,"
            f" run git -C {repo.main} submodule update --init --recursive instead"
        )


def pause(message):
    print(message, file=sys.stderr)
    print(
        "\nThe merge lock stays with this slot; other merges wait until you finish:\n"
        f"  {CLI} merge --continue [-m BODY]"
        "   (say in BODY how you resolved it)\n"
        f"  {CLI} merge --abort",
        file=sys.stderr,
    )
    raise Paused


def read_state(state, name):
    try:
        return (state / name).read_text("utf-8")
    except FileNotFoundError:
        # 合入停下之后引擎升级过，旧的状态目录缺新加的项
        raise Die(
            f"merge state {name} is missing (started by an older worktree.py):"
            " run merge --abort and merge again"
        ) from None


def validate_merge_title(here, branch, title):
    match = MERGE_TITLE_PATTERN.match(title)
    if not match:
        raise Die("title must look like: merge(scope): what this task achieved")
    scope = match.group(1)
    subjects = git(
        here, "log", "--format=%s", f"{MAIN_REF}..refs/heads/{branch}"
    ).splitlines()
    scopes = sorted(
        {m.group(1) for s in subjects if (m := COMMIT_SCOPE_PATTERN.match(s))}
    )
    if scopes and scope not in scopes:
        raise Die(
            f"scope '{scope}' is not used by any commit on {branch}"
            f" (they use: {' '.join(scopes)})"
        )


def merge_start(repo, title, body, doc_reasons):
    here = repo.here
    if same_path(here, repo.main):
        raise Die("merge runs in a slot, not in the main checkout")
    if is_merging(here):
        raise Die("a merge is already in progress here: use --continue or --abort")
    branch = current_branch(here)
    if not branch:
        raise Die("HEAD is detached: check out the task branch first")
    if branch == "main":
        raise Die("this slot is on main")
    if read_borrow(here) is not None:
        raise Die("cannot merge from a borrowed slot")
    if not is_clean(here):
        raise Die("commit or remove the changes in this slot first")
    task = rev(here, "HEAD")
    if git(here, "rev-list", "--count", f"{MAIN_REF}..{task}").strip() == "0":
        raise Die(f"{branch} has no commits that main lacks")
    validate_merge_title(here, branch, title)
    check_docs(here, task, doc_reasons)
    main_checkout_ready(repo)
    check_environment(
        select_checks(
            here, changed_paths(here, f"{MAIN_REF}...{task}"), load_project_checks(here)
        )
    )

    acquire_lock(repo.merge_lock, str(here), merge_lock_stale, MERGE_LOCK_HINT)
    main_tip = rev(here, MAIN_REF)
    state = state_dir(here)
    try:
        if in_the_way := blockers(here, main_tip):
            raise Die(f"unsafe checkout of main: {', '.join(in_the_way)}")
    except (Die, OSError):
        release_lock(repo.merge_lock)
        raise
    try:
        # 先写在旁边再整个改名就位：进程在写到一半时被杀，不会留下缺项的状态目录，--abort 总能读到分支名
        staging = state.with_name(MERGE_STATE + ".new")
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir()
        # task 记下合入的是哪个提交：--continue 和提交合并后都要核对，不能换成别的合并现场
        values = {
            "branch": branch,
            "task": task,
            "main": main_tip,
            "title": title,
            "body": body,
            "docs_unchanged": "\n".join(f"{d}: {why}" for d, why in doc_reasons.items()),
        }
        for name, value in values.items():
            (staging / name).write_text(value, "utf-8")
        staging.rename(state)
        git(here, "switch", "--quiet", "--no-overwrite-ignore", "--detach", main_tip)
        # 合并全名引用：冲突标记里显示分支名；与 task 的一致性由 merge_finish 核对父提交
        result = run(
            ["git", "merge", "--no-ff", "--no-commit", f"refs/heads/{branch}"], here
        )
        if result.returncode != 0:
            conflicts = lines(git(here, "diff", "--name-only", "--diff-filter=U"))
            if not conflicts:
                raise Die(
                    f"git merge failed: {(result.stdout + result.stderr).strip()}"
                )
            (state / "conflicts").write_text("\n".join(conflicts), "utf-8")
            sync_submodules(here)
            listing = "\n".join(f"  {c}" for c in conflicts)
            pause(
                f"Conflicts merging {branch} into main ({main_tip[:7]}):\n{listing}\n"
                "Resolve them here, then git add the files."
            )
        if not sync_submodules(here):
            raise Die("could not update the submodules to the merge result")
        commit = merge_finish(repo, state, branch, main_tip)
    except Paused:
        raise
    except BaseException:
        merge_failed(repo, state, branch, main_tip)
        raise
    merge_done(repo, state, branch, main_tip, commit)


def merge_continue(repo, body):
    here = repo.here
    state = state_dir(here)
    if not state.is_dir():
        raise Die("no merge in progress in this slot")
    held = read_text(repo.merge_lock)
    holder = parse_holder(held) if held is not None else None
    if holder is None or not same_path(holder.note, here):
        raise Die(
            "this slot no longer holds the merge lock: run merge --abort and merge again"
        )
    branch = read_state(state, "branch")
    task = read_state(state, "task")
    main_tip = read_state(state, "main")
    if rev(here, MAIN_REF) != main_tip:
        raise Die(
            "main moved since this merge started: run merge --abort and merge again"
        )
    if not git_ok(here, "rev-parse", "-q", "--verify", "MERGE_HEAD"):
        raise Die(
            f"git has no merge in progress here (concluded by hand as"
            f" {rev(here, 'HEAD')[:7]}?): run merge --abort and merge again"
        )
    if rev(here, "HEAD") != main_tip or rev(here, "MERGE_HEAD") != task:
        raise Die(
            f"the merge in progress here is not {branch} ({task[:7]}) into main"
            f" ({main_tip[:7]}): run merge --abort and merge again"
        )
    check_environment(
        select_checks(
            here,
            changed_paths(here, "--cached", main_tip),
            load_project_checks(here),
        )
    )
    if body:
        old = read_state(state, "body")
        (state / "body").write_text(f"{old}\n\n{body}" if old else body, "utf-8")
    try:
        commit = merge_finish(repo, state, branch, main_tip)
    except Paused:
        raise
    except BaseException:
        merge_failed(repo, state, branch, main_tip)
        raise
    merge_done(repo, state, branch, main_tip, commit)


def merge_finish(repo, state, branch, main_tip):
    """提交合并、跑合入检查、把 main 快进到合并提交。main 在最后一步才动，之前失败时它不变。"""
    here = repo.here

    unresolved = lines(git(here, "diff", "--name-only", "--diff-filter=U"))
    if unresolved:
        pause("Still unresolved:\n" + "\n".join(f"  {p}" for p in unresolved))
    if not git_ok(here, "diff", "--quiet"):
        pause("Unstaged changes: git add what belongs to the merge, drop the rest.")
    untracked = lines(git(here, "ls-files", "--others", "--exclude-standard"))
    if untracked:
        pause(
            "Untracked files: git add what belongs to the merge, delete the rest:\n"
            + "\n".join(f"  {p}" for p in untracked)
        )
    task = read_state(state, "task")
    misplaced = changelog_misplaced(here, main_tip, task)
    if misplaced:
        pause(
            f"These CHANGELOG lines from {branch} are no longer under [Unreleased]"
            " (main released a version after the branch started).\n"
            "Move them back under it and git add:\n"
            + "\n".join(f"  {line}" for line in misplaced)
        )

    # 从合并结果里重读检查，分支对 worktree_config.py 的修改在本次合入就生效
    checks = select_checks(
        here, changed_paths(here, "--cached", main_tip), load_project_checks(here)
    )
    check_environment(checks)
    names = [c.name for c in checks]
    trailers = ["--trailer", f"Merge-Check: {', '.join(names) or 'none'}"]
    conflicts_file = state / "conflicts"
    if conflicts_file.is_file():
        conflicts = lines(conflicts_file.read_text("utf-8"))
        trailers += ["--trailer", f"Conflicts: {', '.join(conflicts)}"]
    for line in lines(read_state(state, "docs_unchanged")):
        trailers += ["--trailer", f"Docs-Unchanged: {line}"]
    title = read_state(state, "title")
    body = read_state(state, "body")
    message = state / "message"
    message.write_text(f"{title}\n\n{body}\n" if body else f"{title}\n", "utf-8")
    # 跳过提交钩子：下面的合入检查对整个合并范围跑同样的 pre-commit，失败时也说得清是哪一步
    git(here, "commit", "--quiet", "--no-verify", "-F", str(message), *trailers)
    commit = rev(here, "HEAD")
    if [rev(here, f"{commit}^1"), rev(here, f"{commit}^2")] != [main_tip, task]:
        raise Die(
            f"the merge commit {commit[:7]} does not join main ({main_tip[:7]})"
            f" and {branch} ({task[:7]})"
        )
    missing = fetch_submodule_commits(repo.main, here, main_tip, commit)
    if missing:
        raise Die(
            "the main checkout cannot get these submodule commits from this slot"
            f" or the submodules' remotes: {'; '.join(missing)}. Push them, then"
            " merge again"
        )

    print(
        f"==> merge check ({', '.join(names) or 'none'}) on {commit[:7]}",
        file=sys.stderr,
    )
    for check in checks:
        run_check(check, here, main_tip, commit)
    if not is_clean(here):
        changed = lines(git(here, "status", "--porcelain"))[:5]
        raise Die(f"the merge check left changes in the slot: {'; '.join(changed)}")
    if rev(here, MAIN_REF) != main_tip:
        raise Die("main moved during the check: merge again")
    main_checkout_ready(repo)
    # 默认会静默覆盖主检出里被忽略的同名文件（本机配置之类）；--no-overwrite-ignore 时 git 拒绝
    git(repo.main, "merge", "--quiet", "--no-overwrite-ignore", "--ff-only", commit)
    return commit


def gitlinks_changed(cwd, old, new):
    """old 到 new 之间新增或改动的子模块：[(路径, 旧提交, 新提交)]，新增的旧提交为全 0。"""
    out = []
    fields = git(cwd, "diff", "--raw", "-z", "--no-abbrev", "--no-renames", old, new)
    parts = fields.split("\0")
    # -z 的格式：":旧模式 新模式 旧 SHA 新 SHA 状态" 和路径各占一段
    for meta, path in zip(parts[0::2], parts[1::2]):
        _old_mode, new_mode, old_sha, new_sha, _status = meta.lstrip(":").split()
        if new_mode == "160000":
            out.append((path, old_sha, new_sha))
    return out


def fetch_submodule_commits(main_dir, slot_dir, old, new):
    """让主检出的子模块拿到 old..new 改动的子模块提交，逐层递归；返回槽位和远端都取不到的子模块路径。

    槽位的子模块是独立的仓库，在槽位里提交、还没推送的子模块提交，主检出更新子模块时从远端取不到：
    main 快进之后它会停在改过的状态，下一次合入也因主检出不干净被拒绝。所以在推进 main 之前，
    从槽位的子模块直接取过来；取不到就停下。主检出没初始化的子模块不管，照旧由 update --init 从远端克隆。
    """
    missing = []
    for path, old_sha, sha in gitlinks_changed(main_dir, old, new):
        main_sub, slot_sub = main_dir / path, slot_dir / path
        if not (main_sub / ".git").exists():
            continue
        for source in ([str(slot_sub), sha], []):
            # 先从槽位取；槽位里也没有（解决冲突时改指了别的提交）就从子模块自己的远端取
            if git_ok(main_sub, "cat-file", "-e", f"{sha}^{{commit}}"):
                break
            git_ok(main_sub, "fetch", "--quiet", "--no-tags", *source)
        if not git_ok(main_sub, "cat-file", "-e", f"{sha}^{{commit}}"):
            missing.append(f"{path} {sha[:7]}")
        elif set(old_sha) != {"0"}:
            nested = fetch_submodule_commits(main_sub, slot_sub, old_sha, sha)
            missing += [f"{path}/{m}" for m in nested]
    return missing


def merge_done(repo, state, branch, main_tip, commit):
    """main 已经快进，之后的步骤失败也不再回滚。"""
    # 主检出的子模块也要跟上，否则它显得被改过，下一次合入会因主检出不干净被拒绝；
    # 所以在放锁之前做
    raw = git(repo.main, "diff", "--raw", main_tip, commit)
    gitlink_changed = " 160000 " in raw or ":160000 " in raw
    if gitlink_changed and not sync_submodules(repo.main):
        print(
            "warning: could not update the submodules of the main checkout;"
            f" run: git -C {repo.main} submodule update --init --recursive",
            file=sys.stderr,
        )
    # 先放锁再删状态目录：状态目录在，锁就算持有进程已退出也有效，别人不会在这中间把它当失效清掉
    release_lock(repo.merge_lock)
    for problem in release_task(repo, branch):
        print(f"warning: {problem}", file=sys.stderr)
    shutil.rmtree(state)
    if not git_ok(repo.here, "branch", "--quiet", "-d", branch):
        print(f"warning: could not delete branch {branch}", file=sys.stderr)
    print(f"merged {branch} into main as {commit[:7]}; slot {repo.here.name} is idle")


def merge_failed(repo, state, branch, main_tip):
    """合入中途出错时的收尾：main 没有动过，槽位回到任务分支，锁放掉。

    回不到任务分支时（槽位里有东西挡着）锁和状态目录都留着，由人清理后用 --abort 收尾。
    """
    here = repo.here
    print("merge failed: main is unchanged", file=sys.stderr)
    head = run(["git", "rev-parse", "HEAD"], here).stdout.strip()
    if git_ok(here, "rev-parse", "-q", "--verify", "MERGE_HEAD"):
        git_ok(here, "merge", "--abort")
    elif head != main_tip:
        print(f"the merge commit was {head[:7]}", file=sys.stderr)
    if not git_ok(here, "switch", "--quiet", branch):
        # 锁和状态目录留着：status 显示 merging，清理之后用 --abort 回到分支并放锁
        print(
            f"could not switch back to {branch} (git status shows what is in the way):"
            f" clean that up, then run {CLI} merge --abort",
            file=sys.stderr,
        )
        return
    sync_submodules(here)
    print(f"slot is back on {branch}", file=sys.stderr)
    release_lock(repo.merge_lock)
    shutil.rmtree(state, ignore_errors=True)


def merge_abort(repo):
    here = repo.here
    state = state_dir(here)
    if not state.is_dir():
        raise Die("no merge in progress in this slot")
    branch = read_state(state, "branch")
    if git_ok(here, "rev-parse", "-q", "--verify", "MERGE_HEAD"):
        git(here, "merge", "--abort")
    git(here, "switch", "--quiet", branch)
    sync_submodules(here)
    held = read_text(repo.merge_lock)
    holder = parse_holder(held) if held is not None else None
    if holder is not None and same_path(holder.note, here):
        release_lock(repo.merge_lock)
    shutil.rmtree(state)
    print(f"merge aborted; slot is back on {branch}")


# ---- 入口 ----


def doc_reason(text):
    doc, _, reason = (part.strip() for part in text.partition(": "))
    # 理由要写成一行 trailer
    if not doc or not reason or "\n" in text:
        raise argparse.ArgumentTypeError('must be one line, "<doc>: <why it still holds>"')
    return doc, reason


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="worktree.py",
        usage=USAGE,
        add_help=False,
    )
    parser.add_argument("-h", "--help", action="store_true")
    # 不给 prog 时，子命令的报错会把整段 USAGE 当成程序名再印一遍
    sub = parser.add_subparsers(dest="command", prog="worktree.py")
    sub.add_parser("status")
    add = sub.add_parser("add")
    add.add_argument("name", nargs="?")
    add.add_argument("--force", action="store_true")
    take = sub.add_parser("take")
    take.add_argument("branch")
    borrow = sub.add_parser("borrow")
    borrow.add_argument("revision")
    borrow.add_argument("--for", dest="task")
    release = sub.add_parser("release")
    release.add_argument("--for", dest="task")
    release.add_argument("--discard", action="store_true")
    merge = sub.add_parser("merge")
    mode = merge.add_mutually_exclusive_group()
    mode.add_argument("--continue", dest="resume", action="store_true")
    mode.add_argument("--abort", action="store_true")
    merge.add_argument("-m", dest="messages", action="append", default=[])
    merge.add_argument("--docs-unchanged", type=doc_reason, action="append", default=[])
    return parser, parser.parse_args(argv)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    # 被终止时也走 merge 的收尾逻辑，免得 main 之外的现场停在半路
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(
                getattr(signal, name), lambda signum, _: sys.exit(128 + signum)
            )

    parser, args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.help or args.command is None:
        print(USAGE, end="")
        return 0 if args.help else 2
    try:
        repo = load_repo()
        if args.command == "status":
            cmd_status(repo)
        elif args.command == "add":
            cmd_add(repo, args.name, args.force)
        elif args.command == "take":
            cmd_take(repo, args.branch)
        elif args.command == "borrow":
            cmd_borrow(repo, args.revision, task_name(repo, args.task))
        elif args.command == "release":
            cmd_release(repo, task_name(repo, args.task), args.discard)
        elif args.docs_unchanged and (args.resume or args.abort):
            parser.error("--docs-unchanged goes with the merge -m that starts a merge")
        elif args.resume:
            merge_continue(repo, "\n\n".join(args.messages))
        elif args.abort:
            if args.messages:
                parser.error("merge --abort takes no -m")
            merge_abort(repo)
        else:
            if not args.messages:
                parser.error("merge needs -m 'merge(scope): ...'")
            merge_start(
                repo,
                args.messages[0],
                "\n\n".join(args.messages[1:]),
                dict(args.docs_unchanged),
            )
    except (Die, OSError) as e:
        print(f"worktree.py: {e}", file=sys.stderr)
        return 1
    except Paused:
        return EXIT_PAUSED
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
