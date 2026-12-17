> 中文译文，仅供阅读，不部署。源文件：[skills/worktree-task/SKILL.md](../../../../skills/worktree-task/SKILL.md)，以源文件为准。

- **name**：worktree-task
- **description**：小改动以外的开发任务；通过讨论把任务写成任务记录，默认在仓库旁边的 worktree 槽位里进行，经过检查后合回 main。用于开始任何开发任务时（小改动除外）；用户说"合入"或要求完成或放弃某个槽位任务时；或者某个槽位或它的合并卡住时。

# Worktree 任务

**槽位**是位于 `<主检出>.worktrees/<N>/` 的长期存在的 git worktree，一个任务接一个任务地复用。任务的分支和它的记录同名。

小改动（一个提交、本次会话内完成、无需交接）直接在主检出的 `main` 上做，不写记录。其他任务都有记录，在槽位里进行，除非用户要求在主检出里做。

引擎在本 skill 的目录里。以仓库（主检出或槽位）为工作目录运行它：

```sh
python <this skill's directory>/scripts/worktree.py <command>
```

`--help` 列出所有命令。退出码：0 完成；1 出错，`main` 未改变；3 暂停，按打印出的说明操作。当命令失败或在等锁、合并暂停、槽位状态看起来不对，或仓库需要自己的合并检查时，读 [reference.md](reference.md)。

## 任务记录

`scratch/tasks/<name>/` 存放任务的所有过程文件：支撑结论的日志、临时脚本及其输出，以及 `task.md`。它从讨论任务的那个 worktree 开始，随任务移进它的槽位。仓库的 `.gitignore` 忽略 `scratch/`，所以记录永远不会被提交或推送；不要把凭据放进去。合并后它仍留在槽位里，经过后续任务也一直保留，直到你删除它。

## 开始

1. **命名**任务，一旦讨论表明它不止是小改动就命名：ASCII kebab-case，不含 `/`，同时用作分支名和记录目录名。用户没给就提议一个，并等待确认。
2. **边讨论边记录**：把 [assets/TASK.md](../../../../skills/worktree-task/assets/TASK.md) 复制到当前 worktree 的 `scratch/tasks/<name>/task.md`，用户每定下一条目标、验收标准、范围限制或决策，就写进去，连同它所依据事实的出处。不另写规格或计划：回写和清理只覆盖这份记录。
3. **定位置**，在讨论定下要做什么之后：放进槽位，或者用户要求时放在主检出。放在主检出的，接着做第 6 步。
4. **占用**槽位，在主检出里运行：`worktree.py take <name>` 会打印槽位路径。遇到 `no idle slot` 时问用户；同意后运行 `add --force`，再重新 `take`。每个新槽位都是另一棵完整的工作树，有自己的构建和缓存。遇到 `scratch/ is not ignored` 时问用户；同意后在主检出的 `.gitignore` 里加上 `/scratch/`，提交到 `main`，再重新 `take`。
5. **移动**记录，再**进入**槽位：把 `scratch/tasks/<name>/` 移到槽位里的同一路径，然后进入槽位。Claude Code：用 `EnterWorktree`，把 `path` 设为槽位（用 `name` 会创建另一个 worktree）。其他客户端：在槽位里开一个新会话，先读 task.md。
6. **确认**：报告任务在哪里进行、它的分支和 task.md 的位置，把"目标与验收标准"和"范围与限制"两节给用户看，等用户确认后才写代码。

完成标准：会话在任务进行的地方工作（在槽位里则在新分支上），task.md 记下了讨论定下的全部内容，且用户已确认目标、验收标准和范围。

## 工作

- 在任务分支上提交；主检出里的任务提交到 `main`。发布和版本号提升只在 `main` 上进行；任务分支只在它影响到的 changelog 的 `## [Unreleased]` 下添加条目。
- 边做边更新 task.md：进度、决策、失败的尝试，以及每个验证结果及其对应的提交。
- 目标、验收标准或范围需要改时，先经用户确认，再改 task.md 和代码。

## 收尾

1. **验证**：在任务进行的地方对照 task.md 的验收标准和仓库的完成标准（它的 AGENTS.md）验证。每个结果记入 task.md；没跑的检查要写明原因。
2. **回写**：task.md 里每条比任务活得更久的约束、附原因的决策和坑，按文档分层写进会提交的文档、注释或测试。完成标准：删掉 `scratch/tasks/<name>/` 不会丢失任何仍然需要的东西。
3. **合并**槽位任务，在用户说"合入"时：在槽位里运行 `worktree.py merge -m "merge(<scope>): <what this task achieved>"`，scope 取分支提交里用过的一个；每多一个 `-m` 就多一段正文。退出码为 3 时，解决它打印出的问题，然后 `merge --continue -m "<how you resolved it>"`，或者 `merge --abort`。
4. **清理**：合并成功后，或主检出里的任务已提交后，删除 `scratch/tasks/<name>/`。如果要放弃槽位任务，先问用户；然后在槽位里运行 `git switch --detach main` 和 `git branch -D <name>`，让槽位重新空闲，并删除记录。
