> 中文译文，仅供阅读，不部署。源文件：[skills/dev-task/reference.md](../../../../skills/dev-task/reference.md)，以源文件为准。

# 开发任务参考

引擎是本 skill 目录下的 `scripts/worktree.py`；`--help` 列出它的命令。

## 槽位状态

`status` 依次打印 `main`、合并锁的持有者，然后是每个槽位：状态、干净或脏、分支、领先和落后 `main` 的提交数，以及被谁借用。

- **idle（空闲）**：detached HEAD、干净、未锁定、不在合并中、没被借用。新槽位、合并成功后和归还后的槽位都是空闲的；`take` 和 `borrow` 只复用这种槽位。
- **borrowed（借用中）**：为某个任务检出着另一个版本（见下）。
- **busy（占用）**：在某个分支上，或有改动。
- **merging（合并中）**：这里有一个合并正在进行或已暂停。

它还会标出磁盘上已不存在的 worktree（`git worktree prune`）以及位于槽位目录之外的 worktree。

## 借用槽位

`borrow <revision>` 检出指定提交并分离 HEAD。短名优先指向同名本地分支，`main~1` 也遵循此规则。指定标签用 `refs/tags/<name>`，固定比较基线用提交 SHA。

- 在所属任务槽位里借用，主检出用 `--for <name>`。一个任务可以借多个槽位。有未归还的借用时，`take` 会拒绝同名新任务。只给同一任务沿用相同名字。
- 引擎会跳过无法安全切换的槽位，例如检出可能穿过目录链接、覆盖忽略文件，或本地缺少预检所需的子模块版本。没有合适的槽位时自动新增临时槽位，不占常驻名额。
- `release` 让任务借用的常驻槽位回到 `main`，删除临时槽位及其中的所有文件，包括忽略的数据和 `scratch/`。常驻槽位保留缓存。新忽略规则让旧缓存变成未跟踪文件时，先移走缓存再重试。
- 归还失败时退出码为 1，按提示处理。先保存改动、未忽略的新文件和本地提交，子模块也要检查。`--discard` 对这个任务的全部借用生效。Git 已锁定、记录损坏或目录身份变化时仍会拒绝删除。
- Windows 下先关闭占用槽位的程序。遇到 Git 锁先核对是谁为何锁定，再决定是否解锁。处理后重试原归还命令，脚本会继续该任务有记录的中断清理。来历不明的 `.removing-*` 目录需人工核对。
- `status` 会提示任务分支和主检出任务记录都不存在的借用。任务已结束时，核对文件并运行 `release --for <name>` 后再复用名字。借用记录缺项、不匹配或版本过旧会阻止自动复用。先保留目录、核对内容和 Git 登记，再恢复成对的 `worktree-borrow.json` 和 `worktree-borrow.owner`。

## 合并

1. **任何东西改变之前**（在这里以退出码 1 结束会让一切保持原样）：要求在槽位里运行、位于其任务分支上、干净、有 `main` 缺少的提交；标题符合 `merge(<scope>): <text>`，scope 是分支某个提交用过的（分支提交都没有 scope 时任意）；文档通过文档门禁（见下）；主检出在 `main` 上且已跟踪文件没有未提交的改动；每个选中的检查都能找到它需要的工具。
2. 获取合并锁，把槽位 detach 到 `main`，运行 `git merge --no-ff --no-commit <branch>`。
3. **暂停**，以退出码 3 结束，工作留在槽位里，当：文件冲突；解决冲突后仍有未暂存的改动或未跟踪的文件；或者分支在它改动的某个 `CHANGELOG.md`（根目录的或某个应用自己的）的 `## [Unreleased]` 下添加的行，落到了分支开始之后 `main` 才发布的某个版本下面（把它们移回 `[Unreleased]` 下，然后 `git add`）。进程退出后合并锁仍归暂停的槽位所有，其他合并要等待。如果合并开始后 `main` 移动过，或者正在进行的合并已不是把本分支合入那个 `main`，`--continue` 会拒绝：先 `--abort`，再重新合并。
4. 提交合并，带上 trailer `Merge-Check:`（运行了哪些检查）、`Conflicts:`（如果有冲突），以及每个 `--docs-unchanged` 一条的 `Docs-Unchanged:`，然后针对这个提交运行检查。
5. **失败**，以退出码 1 结束，当某个检查失败或留下了改动、主检出取不到合并需要的某个子模块提交（在槽位里提交、还没推送的会从槽位取），或者 fast-forward 会覆盖主检出忽略的文件：`main` 不变，槽位回到它的分支，锁被释放。槽位里有东西挡住、回不到分支时，槽位保持合并中：清理掉（看 `git status`），再 `--abort`。
6. 主检出快进到合并提交即为**成功**。引擎会归还借用、释放任务槽位、删除分支。归还警告不影响合入结果，按提示恢复，清理成功后再删除任务记录。

## 文档门禁

管的是每个已跟踪、front matter 里有 `code:` 列表的 `.md` 文件，列表一行一个路径或 glob（git 的 `:(glob)` 路径规则：`**` 跨目录，写目录就包含其下全部）。分支改动了列表里的路径（移动和删除也算）、却没改这篇文档时，`merge` 打印这篇文档和那些路径，以退出码 1 结束。要么更新文档并提交到分支，要么对每篇仍然成立的文档传 `--docs-unchanged "<doc>: <reason>"`，路径照打印的写。

它只比较分支自己的改动，而且只在槽位合并时运行：直接提交到 `main` 的改动不检查，没有任何文档列出的代码也不检查。

## 合并检查

根据合并相对 `main` 改动的路径来选择，重命名算作删除加新增（把文件移出某个受检路径仍会触发该检查），按以下顺序运行：

1. `pre-commit run --from-ref <main> --to-ref <merge>`，当仓库有 `.pre-commit-config.yaml` 时。
2. 仓库自己的检查，当它定义了时（见下）。

## 仓库检查

这是仓库唯一能定制的地方。可选：仓库中的 `tools/worktree_config.py` 定义 `select_project_checks(here, paths)`，它接收槽位根目录和改动的路径，返回要运行的 `Check` 列表。`check_env` 在合并开始前运行，所以缺少工具会在任何东西改变之前失败；`commands` 在合并提交之后于槽位中运行，可以是 argv 列表的列表，也可以是一个接收 `(here, main_tip, commit)` 并返回这样一个列表的可调用对象：

```python
import shutil

from worktree import Check, Die


def require_cargo():
    if not shutil.which("cargo"):
        raise Die("cargo is not installed")


def select_project_checks(here, paths):
    if not any(p.startswith("src/") or p == "Cargo.toml" for p in paths):
        return []
    return [Check(name="cargo test", commands=[["cargo", "test"]], check_env=require_cargo)]
```

`merge` 从合并结果中读取这个文件，因此分支对它的修改会作用于该分支自己的合并；文件加载失败会让合并立即以退出码 1 失败。

## 锁

`worktree-take.lock` 和 `worktree-merge.lock` 位于 git 公共目录，内容是 `pid|since|slot`。等待锁的命令会打印持有者以及何时可以安全删除它。只有当合并锁的 pid 已经不存在、且 `status` 没有显示它的槽位处于合并中时，才能删除合并锁；pid 被复用可能让已死的持有者看起来还活着。

## 限制

- 仓库需要一个本地 `main` 分支：槽位从它分出，也合回它。
- 槽位路径比主检出的路径长出 `.worktrees/<N>`：对有路径长度限制的工具链，主检出的路径要短。
- 任务记录只留在本机：交接到另一台机器时要手动复制 `scratch/tasks/<name>/`。
- 槽位里有目录 Junction 时，绝不要用 `git worktree remove` 删除它：在 Windows 上，git 会把 Junction 目标里的文件删掉，带不带 `--force` 都一样（2026-12-23 实测，git 2.51.2.windows.1）。先删掉 Junction（`cmd /c rmdir <junction>`）。`release` 只删链接本身。
- 新槽位（包括临时槽位）从远端克隆子模块；`take`、`borrow`、`release` 和 `merge` 会让子模块保持同步。主检出没有初始化的子模块在合并后从它的远端克隆，所以它的新提交要先推送。
- `take`、`add`、`borrow`、`release` 和 `merge` 会写工作目录之外的地方（仓库旁边的槽位目录、git 目录），所以沙箱化的客户端可能需要批准才能运行它们（推断，未测试）。
- Claude Code（2026-12-15 观察，2.1.346，headless）：从主检出用 `EnterWorktree` 的 `path` 进入槽位时会要求确认。已经在某个 worktree 里的会话只能切换到 `.claude/worktrees/` 下的 worktree，所以换到另一个槽位需要在那里新开一个会话。
- Claude Code（2026-12-18 实测，2.1.352，headless）：只要目标路径在仓库的 `.claude/worktrees/` 之外，这次确认就一定会弹，这是把槽位放在仓库旁的代价。PreToolUse hook 返回 `allow` 跳不过它，在 `.claude/worktrees/` 下建 junction 指向槽位也不行（路径会先被解析成真实位置）。按[文档](https://code.claude.com/docs/en/worktrees)，权限规则和 "don't ask again" 同样跳不过，只有 `bypassPermissions` 模式可以。
