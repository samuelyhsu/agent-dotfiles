> 中文译文，仅供阅读，不部署。源文件：[skills/ai-project-setup/reference.md](../../../../skills/ai-project-setup/reference.md)，以源文件为准。

# AI 项目适配参考

## AGENTS.md

Codex、Antigravity 和 Claude Code 共用的规则文件，每轮都加载：只放多数任务需要的内容。各节按这个顺序：

1. 一两行说明仓库是什么，附 README 和 ARCHITECTURE.md 的指针。
2. **完成标准**：判定一处改动完成的确切命令，按平台分：构建、测试，以及每个已应用语言包的慢检查（packs.md）；再加上仓库对文档和 changelog 的要求。
3. **改动放哪里**：每类改动放在哪里（模块、测试、脚本、依赖、配置），以及目录结构看不出来的约定。
4. **约束**：base 资产里的列表项，然后是仓库自己的、代码看不出来的约束。改动清单里问过语言的仓库，在这里写明文档、注释和 commit 用哪种语言；用户选中文也写，否则重跑时会再问一遍。
5. **按需阅读**：base 资产里的指针，然后是其他只在部分任务里才读的文档，每篇一行，写明什么时候读，包括 GLOSSARY.md 和 `docs/guides/` 里的每篇指南。指针只和它指向的文件一起加入。

依据 README、CI 配置、构建清单、目录结构、已有的 AGENTS.md 或 CLAUDE.md、CONTRIBUTING 起草。每一句都是仓库里看得到或用户给出的事实：其余的问用户，不写占位内容。

**CLAUDE.md**：只有工作目录及其上级都没有 `CLAUDE.md`、`.claude/CLAUDE.md` 或 `CLAUDE.local.md` 时，Claude Code 才读 AGENTS.md。把 `CLAUDE.md` 和 `.claude/CLAUDE.md` 的内容并入 AGENTS.md（`@AGENTS.md` 这一行导入不带任何内容），然后删掉它们。`CLAUDE.local.md` 是个人的、未跟踪的笔记：拿给用户看，由用户决定其内容去哪里，然后删掉它。本机上仓库的上级目录里有这些文件之一时（某个工作区自己的），删掉仓库的 CLAUDE.md 会让 Claude Code 看不到 AGENTS.md：保留或新建一个只含 `@AGENTS.md` 的 `CLAUDE.md`，相应改写 AGENTS.md 里来自 base 资产的那条 CLAUDE.md 约束，并在改动清单里说明原因。

## README.md

把 base 资产和已应用语言包的 README 各节合并进仓库的 README，并按仓库调整：

- `git config blame.ignoreRevsFile` 这一行只随创建 `.git-blame-ignore-revs` 的那个提交加入：让 git 指向一个不存在的文件会弄坏 `git blame`。
- 有项目 skill 时，在「首次准备」里加上：Windows 上克隆前先开启开发者模式（或取得创建符号链接的权限），并运行 `git config --global core.symlinks true`，因为 `.claude/skills` 是符号链接，否则会检出成内容为目标路径的文本文件；没满足这两条就克隆了的，运行 `git config --unset core.symlinks`，再 `git checkout -- .claude/skills` 恢复。
- 没有 README 的仓库建一份最小的：标题、用户给的一句话描述，然后是这些节。

## 文档

每个位置放什么，见全局指令的「文档」一节。适配时先让已有文档各就各位，再补上缺的。

### 迁移

`docs/` 下的每个 Markdown 文件，以及别处起同样作用的，按它告诉读者什么来归类：

| 它告诉读者 | 放到 |
| --- | --- |
| 整个系统怎样组合在一起 | `ARCHITECTURE.md` |
| 某个功能、格式或算法现在怎样工作，即使还混着当初的方案 | `docs/features/`，另记一条待办：把方案拆出去 |
| 怎样构建、测试、发布、调试或维护 | `docs/guides/` |
| 还没做的东西，以及支撑它的调研；`docs/TODO.md` 这样的待办清单；功能文档的待办一节 | `docs/todo/` |
| 为什么选了某个方案 | 满足 ADR 门槛的进 `docs/adr/`，否则进功能文档的「决策」一节 |
| 某个术语的意思 | `GLOSSARY.md` |

- 在改动清单里列出完整的新旧路径对照表：用户在那里改正。
- 逐个 `git mv`，再修正对旧路径的每处引用，包括代码注释、配置和脚本，直到 `git grep` 一处都找不到。正文和章节号保持原样，因为代码注释按章节号引用。
- 迁移过来的每篇功能文档，以及还没有 `code:` 的 ARCHITECTURE.md，按 feature-doc 和 architecture-doc skill 补上 `code:` front matter。
- 仓库自己的规则与这套布局矛盾时（不建 `docs/adr/`、决策写在别处），作为一项改写它。
- 待办只放在 `docs/todo/`。仓库文档指定用某个 issue 跟踪系统时，删除那些文档和章节是一项，把每个未关闭的 issue 抄进 `docs/todo/` 也是一项；关闭 issue 由用户来做。

### 骨架

每个文件只填代码和用户已经定下的内容。索引文件来自 base 资产。

| 文件 | 填什么 |
| --- | --- |
| `ARCHITECTURE.md` | 按 architecture-doc skill 的「编写」步骤写，包括它的停顿；它交付的内容用来填下面几行 |
| `docs/features/README.md` | 满足 feature-doc skill 标准的每个功能一行，写它的文档或「缺」 |
| `docs/adr/README.md` | 每条 ADR 一行；每个候选也一行，标「候选」，直到用户确认或放弃 |
| `docs/todo/README.md` | 每篇缺的功能文档一项，加上迁移送到这里的全部内容 |
| `GLOSSARY.md` | 代码和文档里用到的项目特有术语，按 domain-modeling skill 定义；仓库里看不出含义的，逐个问用户 |

补写缺的功能文档是之后的工作，用 feature-doc skill 一篇一篇写，因为每篇都要用户审阅。

还没有代码的仓库，只建三个索引，其余只写用户已经定下的内容；`docs/todo/README.md` 的第一项就是：有了最初的模块之后写 ARCHITECTURE.md。

已适配的仓库只检查：每个文件都在；`docs/features/`、`docs/adr/`、`docs/todo/` 里每篇文档都有对应的行，每一行的文件都在；每篇功能文档和 ARCHITECTURE.md 都有 `code:` front matter。内容是否仍然正确，由两个文档 skill 的「审计」负责。

## tools/worktree_config.py

worktree-task skill 在任务分支进入 `main` 之前运行的合入检查。接口见 worktree-task skill 的 reference.md「Repo checks」一节。仓库有构建、测试或慢 lint 命令时创建它；什么都没有的仓库不建这个文件。

- AGENTS.md 完成标准里的每一组命令对应一个 `Check`，运行同样的命令：完成标准是源头，检查是它的可执行副本。需要前一条命令产出的命令（比如读 `compile_commands.json` 的 linter）放进后面的 `Check`，它的 `commands` 可调用对象在该检查开始时才运行。
- `select_project_checks` 只在改动的路径可能影响某个检查时才返回它：构建输入算，文档不算。
- `check_env` 对检查命令需要的每个工具和环境都尽早失败（`shutil.which`、Windows 上的 Visual Studio 开发者环境），并说明要装什么或要打开哪种 shell。
- 只用标准库，外加 `from worktree import Check, Die`。
- 旧模板模型留下的文件只保留 `select_project_checks` 及其辅助函数：引擎不读其他内容（`MAX_SLOTS`、`SLOT_LIMIT_REASON`、`ENABLE_*`、`PYTHON_TEST_PATHS`、`CHANGELOG_PATHS`、`MERGE_TITLE_PATTERN`、`COMMIT_SCOPE_PATTERN`、`CHECK_MERGE_SCOPE` 都删掉）。

在仓库根目录、借助 worktree-task skill 的 `scripts/` 目录，验证它能加载，且按预期选出检查：

```sh
python -c "import sys; sys.path[:0] = ['<worktree-task>/scripts', 'tools']; from pathlib import Path; import worktree_config as c; checks = c.select_project_checks(Path.cwd(), ['<a changed path>']); [ch.check_env and ch.check_env() for ch in checks]; print([ch.name for ch in checks])"
```

## 项目 skill

Codex 和 Antigravity 从 `.agents/skills/` 读项目 skill；Claude Code 只读 `.claude/skills/`。仓库有项目 skill 时（`.claude/skills/`、`.agents/skills/` 或 `.agent/skills/` 下有 `SKILL.md`），把它们全部移到 `.agents/skills/<name>/`，并把 `.claude/skills` 做成指向 `../.agents/skills` 的目录符号链接。只链接 `.claude/skills`，不要链接整个 `.claude/`：`claude --worktree` 拒绝在 `.claude` 是符号链接的仓库里工作。

- Windows 上先检查开发者模式（或创建符号链接的权限）以及 `git config core.symlinks` 是否为 `true`；缺任何一个就停下，告诉用户怎么开启。
- 经由 git 创建链接，这样在每个平台上存下的目标都恰好是 `../.agents/skills`：

  ```sh
  git update-index --add --cacheinfo "120000,$(printf '%s' ../.agents/skills | git hash-object -w --stdin),.claude/skills"
  git checkout -- .claude/skills
  ```

- 在 AGENTS.md「改动放哪里」里加上：项目 skill 只在 `.agents/skills/<name>/` 维护；`.claude/skills` 链接到它，而 git 不跟随链接，所以暂存时用 `.agents/skills/` 下的路径。
- 没有项目 skill 的仓库两个目录都不要：删掉残留的 `.claude/skills` 链接，以及空的 `.agents/` 或 `.claude/`。

## 遗留部件

旧 ai_project_template 工作流的部件，已由全局 worktree-task skill 取代。发现的每一个都是一项：删掉它，或者把它装的东西挪走。

- `tools/worktree.py` 及其测试（`tools/tests/test_worktree.py`；`tools/tests/` 里没有别的东西时连目录一起）。
- 项目 skill `task-start` 和 `task-finish`。
- 主检出 `.tasks/<name>/` 里的任务记录：逐个移到 `scratch/tasks/<name>/`，然后删掉 `.tasks`。旧槽位（`<主检出>.worktrees/<N>/`）里有 `.tasks` 符号链接：每个都删掉。
- `.gitignore` 里的 `/.tasks` 和 `CLAUDE.local.md` 两行及其注释。
- 旧的 `tools/worktree_config.py` 配置项（见上）。
- 描述旧引擎、其命令、`.tasks/` 或相应 `git clean` 排除写法的文档：在 AGENTS.md、README、ARCHITECTURE.md 和 `docs/` 里，改写对仓库仍然成立的部分（比如只在 `main` 上发版），其余删掉。
