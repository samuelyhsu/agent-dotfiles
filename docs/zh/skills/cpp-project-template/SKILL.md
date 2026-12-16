> 中文译文，仅供阅读，不部署。源文件：[skills/cpp-project-template/SKILL.md](../../../../skills/cpp-project-template/SKILL.md)，以源文件为准。

- **name**：cpp-project-template
- **description**：从 cpp_project_template 创建 C/C++ 项目，或让现有 C/C++ 项目与它同步。用于开始新的 C 或 C++ 项目时；被要求让项目与模板同步、升级或对齐时；或者要给 C/C++ 项目加上 CMake presets、vcpkg 或 zip 打包时。

# cpp_project_template

模板是 `https://github.com/samuelyhsu/cpp_project_template.git`（默认分支 `main`）。它的约定写在它自己的文件里，到那里去读：README.md 讲环境准备和实例化，AGENTS.md 讲改动放哪和完成标准，ARCHITECTURE.md 和 `docs/` 讲原因。

本 skill 管 C/C++ 工程部分：CMake presets、vcpkg、打包、模块和 app 的布局。格式化工具、lint、pre-commit、编辑器设置、AGENTS.md 和 agent 工作流归 ai-project-setup skill 管。

**历史关联**：每个项目都通过名为 `template` 的 remote 与模板共享 git 历史。`git merge-base HEAD template/main` 就是项目上次同步到的模板提交，因此每次同步只处理那之后的变化。新项目通过 clone 获得这个关联；现有项目在第一次同步时获得。

## 新项目

1. **询问**，一轮问完：项目名；父目录（Windows 上路径要短，见模板的 `docs/features/build-system.md`）；许可证和版权所有者；第一个库模块和 app 的名字，以及各自是 C 还是 C++。
2. **克隆**：`git clone --recursive https://github.com/samuelyhsu/cpp_project_template.git <dir>`，然后 `git remote rename origin template`。
3. **实例化**：按模板 README 中"用模板创建新项目"的第 2–4 步做。用户的第一个模块、它的测试和第一个 app 替换掉示例，这样从第一天起构建和测试就能通过。每个新 app 都有一个与示例 app 同样结构的 `CHANGELOG.md`，第一条记录写在 `[Unreleased]` 下。
4. **环境准备**：按 README 的"首次准备"做。
5. **完成标准**：新项目 AGENTS.md 的完成标准在本机的 preset 上全部通过。
6. **停下**并报告。之后以下每一步都要等用户说了才做：提交；创建 GitHub 仓库（`gh repo create <name> --private|--public --source <dir> --remote origin`）；推送。

## 同步

要让现有项目与模板同步，或者给它加上模板工具链的一部分，读 [sync.md](sync.md)。
