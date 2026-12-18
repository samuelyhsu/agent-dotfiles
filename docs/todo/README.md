# 待办

- **worktree 锁在 Windows 上偶发 PermissionError**：`acquire_lock` 用 `O_CREAT|O_EXCL` 建锁文件，只把 `FileExistsError` 当作"已有人持锁"。2026-12-18 在 Python 3.10 下跑 `tests.test_worktree.LockTest.test_acquire_waits_for_a_live_holder` 时，持锁方刚删掉锁文件，这一步却抛了 `PermissionError`，等锁的线程直接异常退出。原因没核实，推测是锁文件还处于删除挂起状态，比如杀毒软件或索引服务正开着它。要查清原因，再决定是否把它也当作"稍后重试"。
- **ai-project-setup 不提交时的格式化**：用户在第 4 步不要提交时，第 7 步的全量格式化和 `.git-blame-ignore-revs` 怎么处理没有写；第 9 步要求 `pre-commit run --all-files` 不改任何文件，在没格式化过的仓库上也做不到。要定下不提交时这一步怎么做。
- **复盘扫描 Antigravity 的会话记录**：现在只扫描 Claude Code 和 Codex，Antigravity 里的问题只能靠 agent 当场记。它的会话存在 `~/.gemini/antigravity/` 下，看起来是数据库和 protobuf（2026-12-17 只看过目录和文件名），能否稳定解析还要先查清。
- **在 Codex 里实测 worktree-task 的审查步骤**：收尾审查在 Codex 里是开子 agent、显式用 `$review-agent` 审自基准提交以来的改动（含 `git add -N` 过的新文件）。2026-12-18 只确认了 `review-agent` 存在、本机 Codex 用过 `spawn_agent`，没有在 Codex 里跑过这一步；要确认它能被这样调起、审的范围对。
