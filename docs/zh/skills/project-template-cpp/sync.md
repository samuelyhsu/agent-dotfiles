> 中文译文，仅供阅读，不部署。源文件：[skills/project-template-cpp/sync.md](../../../../skills/project-template-cpp/sync.md)，以源文件为准。

# 让项目与模板同步

一次同步落地为一个 merge 提交，其第二个父提交是 `template/main`：选中的模板改动进入项目，下一次同步从这里开始。模板与项目自身约定冲突时，由用户决定。

1. **获取**：不论同步在会话的什么时候运行，工作树都必须干净，否则停下来问：`git merge --abort` 不一定能还原未提交的改动，第 6 步还会删掉 `git status` 列出的未跟踪文件。缺少 `template` remote 就加上，它的 URL 与 SKILL.md 里的不同就改过来，然后 `git fetch template`。基准是 `git merge-base HEAD template/main`；没有输出说明项目从未同步过。
2. **改动清单**：模板有而项目没有的所有东西，按领域分组：构建（CMakeLists、presets、`cmake/`、构建文档）、依赖（vcpkg 子模块和 manifest）、打包与发布（zip 打包、每个 app 的版本和 CHANGELOG）。如果用户点名了领域，只限于这些领域。
   - 代码质量和 agent 工作流（格式化与 lint 配置、pre-commit、编辑器设置、AGENTS.md、`tools/worktree_config.py`、项目 skill）来自 ai-project-setup skill，不从模板同步：这些文件不列入清单；例外是其中属于上述领域的模板专属条目，比如 `.pre-commit-config.yaml` 里的 `vcpkg-baseline` 本地钩子。
   - 有基准时：`git diff <base> template/main`。对用户点名的每个领域，还要把项目在该领域的文件与 `template/main` 对比：之前那次同步的合并记录了整个模板提交，它拒绝的或不在它领域范围内的改动已经不在 diff 里了。
   - 没有基准时：逐个领域把项目与整个模板对比。

   模板的示例代码（其 README"用模板创建新项目"的第 3 步）只作为一种模式同步过来，供项目自己的模块和 app 遵循，比如 app 如何声明自己的版本。

   每一项说明：模板做了什么、为什么（它的 commit 信息或文档）；项目现在怎么做；建议的改动；以及副作用：vcpkg 依赖版本变动、某个 app 的运行时行为改变（例如 Release 中保留断言）。

   完成标准：diff 的每个 hunk（有基准时）或模板中示例代码以外的每个文件（没有基准时）都已成为一项，或标记为已经一致。
3. **停下**：呈上清单。用户挑选条目，并逐个裁决与项目约定的冲突。
4. **合并**：`git merge --no-commit -s ours template/main`，没有基准时加 `--allow-unrelated-histories`。这只记录关联、不动文件；再在其上应用选中的条目：
   - 项目自基准以来没改过、且所有 hunk 都被选中的文件（`git diff --quiet <base> HEAD -- <path>`）：`git checkout template/main -- <path>`；模板删除了它时用 `git rm <path>`。只选了部分 hunk 时，只应用这些 hunk。
   - 项目改过的文件：用 `git merge-file` 做三方合并，基准版本和模板版本用 `git show` 取出；没有基准时手工编辑。
   - vcpkg：在 `vcpkg/` 里检出模板的子模块提交，并把 `builtin-baseline` 设为它。
   - 按项目 AGENTS.md 的要求更新项目文档和各 app 的 CHANGELOG。
5. **完成标准**：项目的完成标准通过（看它的 AGENTS.md；没有时用模板的），且 `git status` 只显示选中的条目。
6. **停下**并报告采纳和拒绝的条目。建议提交信息 `chore: sync with project_template_cpp <short sha>`，正文列出这两份清单。提交之前，`git merge --abort` 撤销已跟踪文件的改动，`git submodule update --init --recursive` 把 `vcpkg/` 恢复原样，同步新建的未跟踪文件（看 `git status`）要手工删除。之后提议用 ai-project-setup skill 处理代码质量和 agent 工作流。
