> 中文译文，仅供阅读，不部署。源文件：[skills/cpp-project-template/sync.md](../../../../skills/cpp-project-template/sync.md)，以源文件为准。

# 让项目与模板同步

一次同步落地为一个 merge 提交，其第二个父提交是 `template/main`：选中的模板改动进入项目，下一次同步从这里开始。模板与项目自身约定冲突时，由用户决定。

1. **获取**：工作树必须干净，否则停下来问。缺少 `template` remote 就加上（URL 见 SKILL.md），然后 `git fetch template`。基准是 `git merge-base HEAD template/main`；没有输出说明项目从未同步过。
2. **改动清单**：模板有而项目没有的所有东西，按领域分组：构建（CMakeLists、presets、`cmake/`）、依赖（vcpkg 子模块和 manifest）、代码质量（格式化工具、clang-tidy、pre-commit、编辑器设置）、agent 文档和工作流（AGENTS.md、ARCHITECTURE.md、`docs/`、`.agents/`、`.claude/`、`tools/worktree.py`）、打包与发布（zip 打包、每个 app 的版本和 CHANGELOG）。如果用户点名了领域，只限于这些领域。
   - 有基准时：`git diff <base> template/main`。
   - 没有基准时：逐个领域把项目与整个模板对比。

   模板的示例代码（其 README"用模板创建新项目"的第 3 步）只作为一种模式同步过来，供项目自己的模块和 app 遵循，比如 app 如何声明自己的版本。

   每一项说明：模板做了什么、为什么（它的 commit 信息或文档）；项目现在怎么做；建议的改动；以及副作用：整个代码库重新格式化、vcpkg 依赖版本变动、某个 app 的运行时行为改变（例如 Release 中保留断言）。

   完成标准：diff 的每个 hunk（有基准时）或模板中示例代码以外的每个文件（没有基准时）都已成为一项，或标记为已经一致。
3. **停下**：呈上清单。用户挑选条目，并逐个裁决与项目约定的冲突。
4. **合并**：`git merge --no-commit -s ours template/main`，没有基准时加 `--allow-unrelated-histories`。这只记录关联、不动文件；再在其上应用选中的条目：
   - 项目自基准以来没改过的文件（`git diff --quiet <base> HEAD -- <path>`）：`git checkout template/main -- <path>`；模板删除了它时用 `git rm <path>`。
   - 项目改过的文件：用 `git merge-file` 做三方合并，基准版本和模板版本用 `git show` 取出；没有基准时手工编辑。
   - vcpkg：在 `vcpkg/` 里检出模板的子模块提交，并把 `builtin-baseline` 设为它。
   - 符号链接：检出 `.claude/skills`（指向 `../.agents/skills` 的符号链接）之前，确认 `git config core.symlinks` 不是 `false`；否则它会落地成一个内容是目标路径的文本文件。
   - 钩子：`.pre-commit-config.yaml` 进入工作树后，运行 `pre-commit install`，这样合并本身和之后的每次提交都会经过钩子。钩子存放在 `.git/` 里，所以每个 clone 都要装一次。
   - 新的格式化规则：整个代码库的重新格式化在合并之后单独作为一个提交。
   - 按项目 AGENTS.md 的要求更新项目文档和各 app 的 CHANGELOG。
5. **完成标准**：项目的完成标准通过（看它的 AGENTS.md；没有时用模板的），`git rev-parse --git-path hooks/pre-commit` 指向的文件存在，且 `git status` 只显示选中的条目。
6. **停下**并报告采纳和拒绝的条目。建议提交信息 `chore: sync with cpp_project_template <short sha>`，正文列出这两份清单。只有用户说了才提交；在那之前，`git merge --abort` 可以撤销整个同步。
