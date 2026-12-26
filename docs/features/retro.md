---
code:
  - skills/retro/**
  - machine/windows/vsrun.py
  - aimgr/prereqs.py
---

# 问题复盘

## 用途

让开发中反复出现的问题不再付第二次代价：收集问题，定期复盘，优先根治；根治不了的写成规则，放到会用到它的那一层。

可观察的结果：

- 任何项目里的 agent 遇到别的会话还会遇到、这次又绕了路的问题，会在 `local/retro/inbox.md` 末尾加一条；属于当前仓库的，随改动写进该仓库。
- 距上次复盘超过 14 天、候选满 10 条，或从没复盘过时，Claude Code 在当天第一个新会话的开头提醒一句。
- 用户说「复盘」后，`retro` skill 提出根治办法和规则；用户挑选之后才改任何东西，结果记入 `local/retro/log.md`。
- `local/machine.md` 的内容出现在三个工具的全局提示词末尾。

步骤和分层规则以随 skill 部署的 [SKILL.md](../../skills/retro/SKILL.md) 为准，只在那里写全。本文写维护时才需要的：设计理由、不变式和限制。

## 入口与关键符号

- `prompts/global.md` 的「Recurring problems」：什么问题要记、记到哪里。
- `skills/retro/scripts/retro.py`：`scan` 按会话数列出反复出现的报错，`count` 查某个特征在某天前后各出现多少，`due` 供 SessionStart 钩子调用。先找 `claude_calls`、`codex_calls`、`antigravity_calls`（把三种记录归一成 `Call`）、`error_key`（把报错归一成键）、`due_message`。
- `aimgr/targets.py` 的 `_machine_notes`：把 `local/machine.md` 拼进提示词。`Context.retro_dir`：复盘目录的唯一定义，提示词、钩子和 Codex 配置都从它取路径。
- `aimgr/prereqs.py` 的 `missing_prereqs`：每台机器都该具备的条件。
- `machine/windows/vsrun.py`：第一批根治的产物，在 MSVC 环境里运行一条命令。

## 流程

```mermaid
flowchart TD
    hit["会话里绕了路"] --> where{"属于当前仓库？"}
    where -->|是| repo["随改动写进该仓库的文档或测试"]
    where -->|否| inbox["local/retro/inbox.md"]
    hook["SessionStart 钩子：retro.py due"] -->|到期| remind["Claude 提醒一句"]
    remind --> ask["用户说复盘"]
    inbox --> judge
    logs["会话记录：retro.py scan"] --> judge
    memory["各工具的记忆"] --> judge
    log["log.md 里处理过的问题：retro.py count"] --> judge
    ask --> judge["核实原因和代价"]
    judge --> propose["提议：根治 → 自动化 → 规则"]
    propose --> pick["用户挑选"]
    pick --> apply["实施并验证"]
    apply --> record["写 log.md，清掉处理完的候选"]
```

## 不变式与边界情况

- 候选、提醒和扫描都不改变 agent 的行为；规则、安装和环境改动只在用户挑选之后发生。`unguarded`
- `local/machine.md` 超过 15 行时同步报错，一个文件都不写。`test_machine_notes_reach_every_prompt_and_are_capped`
- 提示词、钩子和 Codex 可写目录指向同一个复盘目录，同步时建好它。`test_every_session_can_reach_the_retro_folder`
- 同一个问题在不同工具、会话和 worktree 槽位里归成一条；子 agent 算进父会话，发给模型的请求副本不重复计数，跑过扫描的会话和临时目录里的会话不参与统计。`test_one_problem_is_merged_across_tools_sessions_and_slots`、`test_antigravity_transcripts_merge_with_claude_and_codex`
- 分叉出来的会话带着原会话的记录，同一次调用只算一次；项目按会话开始时的目录算，之后进了子目录不另算，`.claude/worktrees/` 下的工作树算主检出的项目。`test_forks_subdirectories_and_temp_aliases_do_not_inflate_the_ranking`
- 命令成功时，像文档、源码或搜索结果的行不算报错。`test_printed_files_are_not_errors_but_failures_are`
- 提醒每天最多一次；由脚本启动、没有用户在场的会话不提醒，也不占用当天那一次。`test_reminds_once_a_day_and_never_without_a_user`
- `vsrun` 原样传递参数和退出码。`test_arguments_and_exit_code_pass_through`

## 配置

- 到期条件：`retro.py` 的 `DUE_DAYS`、`DUE_ENTRIES`。
- 本机知识的上限：`aimgr/targets.py` 的 `MACHINE_NOTES_MAX_LINES`。
- 钩子：`config/claude/settings.json` 的 `hooks.SessionStart`，只匹配 `startup`，恢复会话和压缩上下文时不触发。
- Codex 可写目录：`config/codex/config.toml` 的 `sandbox_workspace_write.writable_roots`。

## 限制

- Antigravity 只读紧凑转录 `brain/<id>/.system_generated/logs/transcript.jsonl`（不读 `transcript_full.jsonl` 和 `chunks/`），其记录里没有显式 `cwd`，项目路径从 `Active Document` 或文件类工具参数推算并向上寻 `.git`；子 agent 靠父会话里的 `invoke_subagent` 返回值关联，父会话已删除时单独计。
- Claude Code 只保留约一个月的会话记录（2026-12-17 本机最早的记录是 11 月的，应是默认清理，没有查官方文档），更早的情况只剩 `log.md` 里的数字。
- 会话记录的格式没有公开约定，工具升级后可能要改 `claude_calls`、`codex_calls` 或 `antigravity_calls`。
- 扫描只认得出报错。没有报错的浪费（每个会话重写一遍包装脚本）要靠候选、记忆，或用 `count` 查命令。
- 提醒只在 Claude Code 里有。
- `missing_prereqs` 按当前进程的 PATH 判断，刚改完 PATH 要换新终端才看得到。

## 决策

- **先根治，规则是最后手段**：规则要每个会话加载、读到并照做，还会稀释别的规则；消除了原因就什么都不用做。
- **按影响范围分层存放**：Claude 的自动记忆按项目隔离，Codex 另有一套。2026-12-17 统计约一个月的 425 个会话，MSVC 编译环境在 38 个会话、10 个项目里被重新处理，至少 3 个项目的记忆各记了一遍。
- **先核实代价，不按次数排优先级**：`vswhere.exe is not recognized` 是出现次数最多的报错，但它只是 vcvars64.bat 的提示，编译环境照样可用。真正的浪费是反复写包装脚本，而那不报错。
- **候选自动写，生效要批准**：事事都问会打断开发；直接生效的话，一条错误结论会误导所有会话。
- **本机知识不提交**：只对一台机器成立。换机器时靠 `aimgr/prereqs.py` 发现缺口。
- **复盘目录单独放行给 Codex**：它的默认沙箱写不了工作区以外的文件（2026-12-17 用 `codex sandbox` 实测，0.178.0-alpha.5）；只放行 `retro/`，不放行同在 `local/` 下的部署基线。
- **每天只提醒一次**：一天常开十几个会话，每个都提醒会变成噪音。
- **`vsrun` 用 Python 写，提示词里不带 `--`**：`pwsh -File` 会把 `-DNAME:BOOL=ON` 从冒号处拆成两个参数；在 PowerShell 里直接调用程序时，只有 `--` 之后的参数会这样被拆（2026-12-17 实测）。
