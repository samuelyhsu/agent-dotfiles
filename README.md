# agent-dotfiles

团队在一个仓库里统一维护 Claude Code、Codex、Antigravity 三个 agent 工具的全局提示词、自写 skills 和偏好配置，每位成员一键部署到自己的机器。不同操作系统、不同工具之间的差异在源文件里显式标出；只属于某台机器的参数在首次部署时自动探测。

## 前置条件

- Python 3.10+（不用另装依赖：读 TOML 的 tomli 2.5.0、写 TOML 的 tomlkit 0.15.1 已放在 `vendor/` 里）。
- Windows 上还需要 PowerShell 7（`pwsh`），agent-governor 依赖它。
- 要部署的工具已经安装，并至少启动过一次。工具目录（`~/.claude`、`~/.codex`、`~/.gemini`）不存在时会跳过该工具，避免在工具初始化之前写入不完整的配置；以前给它部署过的内容（包括 `~/.agents/skills/`）原样保留。

## 使用

```sh
python sync.py --dry-run   # 列出计划和 diff，不写任何东西
python sync.py             # 部署
python sync.py --force     # 覆盖在仓库外被改过的目标
```

新机器：clone 本仓库，先 `--dry-run` 看一遍，再运行 `python sync.py`。日常修改：只改仓库里的源文件，再运行一次 `python sync.py`。

退出码：0 表示成功；1 表示有目标在仓库外被改过（不带 `--force` 时什么都不写）。

## 部署到哪里

| 源 | Claude Code | Codex | Antigravity |
| --- | --- | --- | --- |
| `prompts/global.md` | `~/.claude/CLAUDE.md` | `~/.codex/AGENTS.md` | `~/.gemini/GEMINI.md` |
| `skills/<name>/` | `~/.claude/skills/` | `~/.agents/skills/` | `~/.gemini/config/skills/` |
| `config/<tool>/` | `~/.claude/settings.json` | `~/.codex/config.toml` | `~/.gemini/config/config.json` |

设置了 `CLAUDE_CONFIG_DIR`、`CODEX_HOME` 环境变量时，Claude 和 Codex 的目录以环境变量为准。

仅 Windows：

- `machine/windows/agent-governor/` 复制到 `%LOCALAPPDATA%\agent-governor\`，并注册登录时启动的计划任务 `agent-governor`（不需要管理员权限）。看门狗脚本更新后，计划任务会自动重启。
- `machine/windows/vsrun.py` 复制到 `%LOCALAPPDATA%\agent-tools\`。`python vsrun.py <命令> [参数...]` 在 Visual Studio 的 x64 编译环境里运行一条命令。
- `machine/windows/claude-hooks/notify.ps1` 复制到 `~/.claude/hooks/`。它依赖 VS Code 用户设置 `"window.title": "${rootName}"`，缺少这项设置时同步会给出警告，但不会代为修改。
- `machine/windows/codex-question-notify.ps1` 随 Codex 配置复制到 `%LOCALAPPDATA%\agent-tools\`。仅复制时不启用通知。

每次同步还会检查本机是否具备 [aimgr/prereqs.py](aimgr/prereqs.py) 列出的条件（如 `pdftoppm`），缺了只打印安装命令，不代为安装。

### VS Code 中的 Codex 提问提醒

在需要提醒的 Windows 账户下，首次启用和更新脚本后运行以下命令。它以当前用户注册并启动登录任务 `codex-question-notify`，用 Windows PowerShell 5.1 运行。无需管理员权限或重启 VS Code。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\agent-tools\codex-question-notify.ps1" -Install
```

脚本只处理启动后写入 Codex 用户目录 `sessions/` 的 VS Code 提问。它读取本地会话记录，收到提问 5 秒后检查一次。已回答、已取消或该轮已结束就跳过。只有前台激活的 VS Code 窗口里能看到对应提问才静默，切到另一个会话、隐藏面板或切到其他窗口都会收到一次 Windows 通知。通知只显示项目目录名和待回答提示。之后切走不会补发。

可见性通过 Windows 辅助功能树中的 Codex 文档、题目与选项控件判断。扩展更改记录格式或控件可能影响识别，不同会话出现完全相同的题目和选项也可能混淆。排查时先停止任务，用上面的命令把 `-Install` 换成 `-DryRun`，查看新提问的可见性和通知判定，按 Ctrl+C 退出。用 `Start-ScheduledTask -TaskName codex-question-notify` 恢复。

要停用并取消登录启动，运行以下命令。

```powershell
Stop-ScheduledTask -TaskName codex-question-notify
Unregister-ScheduledTask -TaskName codex-question-notify -Confirm:$false
```

## 复盘

同一个问题不该付第二次代价：agent 把别的会话还会遇到的问题记进 `local/retro/inbox.md`；距上次复盘超过 14 天或候选满 10 条时，Claude Code 在当天第一个新会话里提醒一句。你说「复盘」，`retro` skill 就汇总候选、会话记录和各工具的记忆，提出根治办法或规则，由你挑选后才生效。设计见 [docs/features/retro.md](docs/features/retro.md)。

## 差异怎么写

**提示词**：`prompts/global.md` 只有一份，差异用独占一行的条件块包住，例如：

```markdown
<!-- @if tool=claude -->
- Diagrams: ASCII ...
<!-- @else -->
- Diagrams: Mermaid ...
<!-- @end -->
```

条件写成 `tool=<取值>` 或 `os=<取值>`：tool 取 `claude`、`codex`、`antigravity`，os 取 `windows`、`macos`、`linux`；多个取值用逗号分隔，如 `tool=codex,antigravity`。完整语法见 [aimgr/template.py](aimgr/template.py)。随机器变化的值写成 `{{变量}}`，可用的变量见 [aimgr/targets.py](aimgr/targets.py) 里的 `variables()`。生成的文件第一行是一句来源说明，提醒人和 agent 去仓库里改源文件。

**配置**：`config/<tool>/<file>` 是各 OS 共用的部分，`<stem>.<os><suffix>`（如 `config.windows.toml`）是叠加在其上的 OS 专属部分。两者深度合并后，只写入其中声明的叶子键；目标文件里的其他键（工具运行时写入的信任列表、权限授予等）原样保留。`config/` 就是显式的管理清单：只放你同意纳入同步、且不等于工具默认值的键；model、effort、service tier 这类按任务随时调整的设置不放。字符串值里同样可以使用 `{{变量}}`。

**skills**：原样复制，不经过模板渲染。

## 漂移与删除

- 每次部署后，每一项的内容指纹都记入 `local/state.json`。下次部署时，如果目标既不等于仓库期望的内容、也不等于上次记录的指纹，就说明它在仓库外被改过：同步会停下并显示 diff（目标 → 仓库），一个文件都不写。你可以把想保留的改动移植回仓库，或者加 `--force` 直接覆盖。
- 从仓库里删掉的 skill 或文件会在下次同步时从目标上删除，删除前同样会做漂移检查。从 `config/` 里删掉的键只是不再管理：目标里的值原样保留，之后在工具里怎么改都不算漂移。
- 首次在一台已有手写配置的机器上运行时，凡是与仓库内容不一致的目标都会被判为漂移，需要看过 diff 后用 `--force` 接管。

## 本机文件

`local/` 不提交，内容如下：

- `machine.toml`：首次在 Windows 上同步时自动探测并写入，之后一直沿用，可以手动修改。目前只有 perfrun 绑定的核，只在性能最高的一类核里选：还有至少 2 个其他类的物理核时（混合架构）绑定全部快核，否则留出最后 2 个物理核给前台，但至少绑定一半。绑定的逻辑处理器不到 4 个时，同步会提示。
- `state.json`：上次部署时记录的基线。
- `machine.md`：只属于本机的知识，可选，最多 15 行；同步时拼在三个工具的全局提示词末尾。
- `retro/`：候选清单 `inbox.md`、复盘记录 `log.md`，以及记录当天是否提醒过的 `reminded`。

## 不归本仓库管

- 外部来源的 skill（例如 jlink-troubleshoot、claude-guardian），各自按自己的方式安装。
- 工具运行时状态和凭据：Codex 的 `[projects.*]` 和 `rules/`、Antigravity 的 `globalPermissionGrants`、各类认证文件。
- 工具本体和 Python 的安装。
- macOS/Linux 上类似 agent-governor 的机制：目前只实现了 Windows 版，这两个平台生成的提示词里不包含 Machine load 一节。

## 开发

```sh
python -m unittest
```

改动约定和完成标准见 [AGENTS.md](AGENTS.md)。
