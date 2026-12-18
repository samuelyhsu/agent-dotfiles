# 待办

按优先级排列，每项写做什么、为什么。

- **ai-project-setup 不提交时的格式化**：用户在第 4 步不要提交时，第 7 步的全量格式化和 `.git-blame-ignore-revs` 怎么处理没有写；第 9 步要求 `pre-commit run --all-files` 不改任何文件，在没格式化过的仓库上也做不到。要定下不提交时这一步怎么做。
- **复盘扫描 Antigravity 的会话记录**：现在只扫描 Claude Code 和 Codex，Antigravity 里的问题只能靠 agent 当场记。它的会话存在 `~/.gemini/antigravity/` 下，看起来是数据库和 protobuf（2026-12-17 只看过目录和文件名），能否稳定解析还要先查清。
