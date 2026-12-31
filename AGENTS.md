# AGENTS.md

本仓库是团队共用的全局 agent 指令、自写 skills 和工具偏好配置的唯一来源；每位成员在自己的每台机器上用 `sync.py` 把它们渲染并部署到各工具目录。用法与目录说明见 [README.md](README.md)，部署清单（什么源写到哪里）见 [aimgr/targets.py](aimgr/targets.py)。

这里只维护通用 AI 工作流。共享文件和提交说明里不写个人或业务项目的名称、地址、路径和专属步骤。项目约定留在对应仓库，示例用虚构数据，模板来源由使用者或目标仓库指定。公共工具依赖可以保留。

## 改哪里

| 要改的东西 | 位置 |
| --- | --- |
| 全局提示词，即团队共用的全局指令（三个工具共用，差异用按工具/OS 的条件块写） | `prompts/global.md` |
| 自写 skill | `skills/<name>/`；frontmatter 必须同时有 `name`（等于目录名）和 `description`，三个工具才都认 |
| 开发任务（任务流程、槽位引擎） | `skills/dev-task/`；改之前读 [docs/features/dev-task.md](docs/features/dev-task.md) |
| 仓库的 AI 工作流适配（规则入口、格式门禁、合入检查、语言包） | `skills/ai-project-setup/`；改之前读 [docs/features/ai-project-setup.md](docs/features/ai-project-setup.md) |
| 问题复盘（候选、扫描、提醒） | `skills/retro/`；改之前读 [docs/features/retro.md](docs/features/retro.md) |
| 每台机器都该具备的条件 | `aimgr/prereqs.py`，只检查和提示，不安装；只属于某台机器的知识写 `local/machine.md`，不提交 |
| 工具偏好配置 | `config/<tool>/<file>`，OS 专属部分放 `<stem>.<os><suffix>` 叠加文件；它是显式管理清单（含义见 README「差异怎么写」），加键前先征得用户同意 |
| Windows 本机机制（agent-governor、vsrun、notify hook） | `machine/windows/` |
| 新工具、新目标路径、新模板变量 | `aimgr/targets.py` |
| 打算做、还没做的事 | [docs/todo/README.md](docs/todo/README.md) |
| 提示词和 skill 的中文译文（只给用户阅读，不部署） | `docs/zh/`，按源路径镜像；改了 `prompts/global.md` 或 `skills/` 下的英文 Markdown，就在同一改动里更新对应译文 |

语言：`prompts/global.md` 和 skill 的指令文件（`SKILL.md`、`reference.md` 等，不含 `assets/`）用英文写。

改的永远是仓库里的源；`~` 下的目标文件是生成物。目标里有用户想保留的改动时，把它移植回源文件，而不是在目标上继续改。

## 完成标准

1. `python -m unittest` 全部通过。
2. `python sync.py --dry-run` 列出的变更恰好是本次想要的，且没有 `[modified outside repo]`。在 worktree 槽位里，槽位的 `sync.py` 用的是槽位自己的 `local/` 和路径，它的 diff 不能作数，这一条合入后到主检出里验。改动只在 `aimgr/` 时可以提前验：在槽位根目录运行 `python -c "from pathlib import Path; from aimgr.context import Context; from aimgr.engine import run; run(Context.current(Path('<主检出路径>')), dry_run=True)"`，它用槽位的代码渲染主检出的源。
3. 真正部署（不带 `--dry-run` 运行）会改写用户正在使用的 agent 配置：先把 dry-run 的 diff 给用户看，得到同意再运行。

## 容易踩的坑

- Claude Code 注入 CLAUDE.md 前会删掉块级 HTML 注释：要让 agent 看到的内容写成正文。模板的 `<!-- @if -->` 行渲染时已删除，不受影响。
- Antigravity 会累加加载它找到的每个全局规则文件（`~/.gemini/GEMINI.md`、`~/.gemini/AGENTS.md`、`~/.gemini/config/rules/*.md` 等）：提示词只写到 `GEMINI.md` 一处，否则会重复加载。
- 部署按字节比对：仓库统一 LF（`.gitattributes`）；`notify.ps1` 必须保留 UTF-8 BOM（Windows PowerShell 5.1 会把无 BOM 文件按 GBK 读）。
- 配置里属于工具运行时状态的键（Codex `[projects.*]` 信任列表、Antigravity `globalPermissionGrants` 与 `*Migrat*` 标记、凭据）不进 `config/`：一旦声明，工具每次自动改写都会被判为漂移。
- 最低支持 Python 3.10（见 README 前置条件），用更新的 Python 跑测试发现不了不兼容：别用更新版本才有的标准库 API（读 TOML 用 `vendor/` 里的 tomli，不用 `tomllib`），非用不可就按 `sys.version_info` 分支；本机装了 3.10 就用它再跑一遍 `python -m unittest`。
- `local/state.json` 是漂移判定的基线；删掉它后，下次运行会把所有与期望不同的目标都当成在仓库外被改过。
