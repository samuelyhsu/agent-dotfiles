> 中文译文，仅供阅读，不部署。源文件：[skills/project-template-cpp/SKILL.md](../../../../skills/project-template-cpp/SKILL.md)，以源文件为准。

- **name**：project-template-cpp
- **description**：从用户选择的 Git 模板创建 C 或 C++ 项目，让现有项目与模板同步，或选取模板中有关构建、依赖、打包的改动。

# C/C++ 项目模板

从模板自身的文档和文件了解环境准备、目录布局和支持的构建工具。项目专属决定留在目标仓库。格式化、静态检查、pre-commit、编辑器设置和 agent 工作流由 ai-project-setup skill 负责。

## 新项目

1. 一轮问齐缺少的信息，包括模板 URL 或本地 Git 路径、项目名和父目录、语言、初始构建目标、许可证和版权所有者。用户未指定分支时使用模板的默认分支。
2. 运行 `git clone --origin template --recurse-submodules -- <source> <dir>`。指定分支时，在 `--` 前插入 `--branch <branch>`。本地来源使用绝对路径。保留 Git 历史和 `template` 远端供以后同步。
3. 按模板的实例化说明操作。根据项目需要调整名称、构建目标、测试、包元数据和示例。保留适用的许可声明。项目跟随模板的非默认分支时，把分支名记在目标仓库中，供后续同步使用。
4. 按文档准备环境并执行项目的完成检查，包括已有的构建和测试。报告模板版本、改动、结果和未执行的检查。用户明确要求后才发布。

## 同步

要让现有项目与模板完整同步或只同步指定领域，读 [sync.md](sync.md)。
