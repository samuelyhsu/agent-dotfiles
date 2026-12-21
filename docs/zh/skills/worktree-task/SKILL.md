> 中文译文，仅供阅读，不部署。源文件：[skills/worktree-task/SKILL.md](../../../../skills/worktree-task/SKILL.md)，以源文件为准。

- **name**：worktree-task
- **description**：小改动以外的开发任务；通过讨论把任务写成任务记录，按用户的选择在主检出或仓库旁边的 worktree 槽位里进行，槽位任务经过检查后合回 main。用于开始任何开发任务时（小改动除外）；用户说"合入"或要求完成或放弃某个槽位任务时；或者某个槽位或它的合并卡住时。

# Worktree 任务

**槽位**是位于 `<主检出>.worktrees/<N>/` 的长期存在的 git worktree，一个任务接一个任务地复用。任务的分支和它的记录同名。

小改动（定义见全局指令）直接在主检出的 `main` 上做，不写记录。其他任务都有记录，在用户选定的地方进行：主检出或槽位。

引擎在本 skill 的目录里。以仓库（主检出或槽位）为工作目录运行它：

```sh
python <this skill's directory>/scripts/worktree.py <command>
```

`--help` 列出所有命令。退出码：0 完成；1 出错，`main` 未改变；3 暂停，按打印出的说明操作。当命令失败或在等锁、合并暂停、槽位状态看起来不对，或仓库需要自己的合并检查时，读 [reference.md](reference.md)。

## 任务记录

`scratch/tasks/<name>/` 存放任务的所有过程文件：支撑结论的日志、临时脚本及其输出，以及 `task.md`。它从讨论任务的那个 worktree 开始，随任务移进它的槽位。仓库的 `.gitignore` 忽略 `scratch/`，所以记录永远不会被提交或推送；不要把凭据放进去。合并后它仍留在槽位里，经过后续任务也一直保留，直到你删除它。

## 开始

1. **命名**任务，一旦讨论表明它不止是小改动就命名：ASCII kebab-case，不含 `/`，同时用作分支名和记录目录名。用户没给就提议一个，并等待确认。
2. **边讨论边记录**：把 [assets/TASK.md](../../../../skills/worktree-task/assets/TASK.md) 复制到当前 worktree 的 `scratch/tasks/<name>/task.md`，用户每定下一条目标、验收标准、范围限制或决策，就写进去，连同它所依据事实的出处。不另写规格或计划：回写和清理只覆盖这份记录。从 `docs/todo/` 开始的任务，只摘它要达成的目标和标准，其余链接到那份待办文档。它的"审查"一行保持"不审"，除非用户在开始时要求审查本任务的改动；那时写上 `/code-review` 的级别（`low` 到 `max`），用户没说级别就写 `high`。
3. **定位置**，在讨论定下要做什么之后。用户还没选的话，问用户放主检出还是槽位。主检出干净（在 `main` 上，`git status --porcelain` 为空）时建议主检出，否则建议槽位，并说明主检出哪里不干净。放在主检出的，接着做第 6 步。
4. **占用**槽位，在主检出里运行：`worktree.py take <name>` 会打印槽位路径。遇到 `no idle slot` 时问用户；同意后运行 `add --force`，再重新 `take`。每个新槽位都是另一棵完整的工作树，有自己的构建和缓存。遇到 `scratch/ is not ignored` 时问用户要不要在主检出的 `.gitignore` 里加上 `/scratch/` 并提交到 `main`；同意后两件都做，再重新 `take`。
5. **移动**记录，再**进入**槽位：把 `scratch/tasks/<name>/` 移到槽位里的同一路径，然后进入槽位。Claude Code：用 `EnterWorktree`，把 `path` 设为槽位（用 `name` 会创建另一个 worktree）。其他客户端：在槽位里开一个新会话，先读 task.md。
6. **确认**：报告任务在哪里进行、它的分支和 task.md 的位置，把"目标与验收标准"和"范围与限制"两节以及"审查"一行给用户看，等用户确认后才写代码。确认后在"基准提交"一行填上当前的 `HEAD`，并填写"用户确认"一行：日期和确认了什么。

完成标准：会话在任务进行的地方工作（在槽位里则在新分支上），task.md 记下了讨论定下的全部内容，且用户已确认目标、验收标准、范围和审查。

## 工作

- 提交放在任务分支上；主检出里的任务提交到 `main`。发布和版本号提升只在 `main` 上进行；任务分支只在它影响到的 changelog 的 `## [Unreleased]` 下添加条目。
- 在槽位里看 `main` 就地看（`git log main`）：槽位与主检出共用引用，而会话在槽位里时，Claude Code 会拒绝针对主检出或其他 worktree 的 git 命令。
- 边做边更新 task.md：进度、决策、失败的尝试，以及每个验证结果及其对应的提交，或者提交加上未提交的改动。
- 目标、验收标准或范围需要改时，先经用户确认，再改 task.md（包括"用户确认"一行）和代码。

## 收尾

1. **验证**：在任务进行的地方对照 task.md 的验收标准和仓库的完成标准（它的 AGENTS.md）验证。每个结果记入 task.md；没跑的检查要写明原因。
2. **回写**：task.md 里每条比任务活得更久的约束、附原因的决策和坑，按文档分层写进仓库的文档、注释或测试，并从 `docs/todo/` 里删掉这个任务完成的项。完成标准：删掉 `scratch/tasks/<name>/` 不会丢失任何仍然需要的东西。
3. **审查**，在 task.md 的"审查"一行写了级别时进行，对象是任务自基准提交以来的全部改动：已提交的、未提交的和未跟踪的。先对任务的未跟踪文件运行 `git add -N`，让 diff 能看到它们；审查跑完后用 `git reset -- <这些文件>` 把它们退回未跟踪。
   - Claude Code：调用 code-review skill，传入该级别和目标 `<base commit>...HEAD`，不加 `--fix`。
   - Codex：开一个子 agent，让它用 `$review-agent` 审自基准提交以来的改动。
   - 两者都没有的客户端（Antigravity）：跳过这一步，在没有验证的部分里写明没有审查。

   每条发现都自己对照代码核实。真问题在任务范围内的就修，然后重跑受它影响的验证、重做受它影响的回写；范围外的记进 `docs/todo/`；误报写下证据。只审一轮：修复不再审。完成标准：task.md 记下了每条发现及其处置。
4. **报告**给用户，用户只凭这份报告决定要不要合入：
   - 每条验收标准的结果和证据；
   - 每条审查发现及其处置，判为误报的附证据；
   - 哪些行为和以前不同；
   - 改了哪些文档；描述了被改代码、自己却没改的文档，逐篇说明为什么仍然成立；
   - 与"用户确认"的内容不一致的每一处；
   - 没有验证的部分和风险。
5. **合并**槽位任务，在用户说"合入"时：先把还没提交的改动提交到任务分支，然后在槽位里运行 `worktree.py merge -m "merge(<scope>): <what this task achieved>" -m "<acceptance results and what was not verified>"`，scope 取分支提交里用过的一个。分支改了某篇文档 front matter 里 `code:` 所列的代码，就必须也改这篇文档，否则合并在开始之前就拒绝；文档仍然成立的，加上 `--docs-unchanged "<doc>: <why it still holds>"`。退出码为 3 时，解决它打印出的问题，然后 `merge --continue -m "<how you resolved it>"`，或者 `merge --abort`。
6. **清理**：合并成功后，或主检出里的任务已提交后，删除 `scratch/tasks/<name>/`。如果要放弃槽位任务，先问用户，因为它的工作通常还没提交，会一起丢掉；然后在槽位里运行 `git switch --discard-changes --detach main`、`git clean -fd`（被忽略的 `scratch/` 会保留）和 `git branch -D <name>`，删除记录，再用 `worktree.py status` 确认槽位已空闲。
