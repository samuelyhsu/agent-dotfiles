# 待办

- **新槽位从主检出克隆子模块**：现在每个新槽位都从远端克隆全部子模块，借用时新增的临时槽位用完就删，下次又要重新克隆，子模块大（如 vcpkg）时又慢又依赖网络。`ups_location_algorithm` 的 `tools/regress/corpus.py` 已有可参考的做法：用 `git -c submodule.<名>.url=<主检出的子模块>` 从本机克隆，不改共用的配置。
- **排查 Windows 部署 skill 目录时偶发的改名失败**。2026-12-24 并行测试时，`tests.test_engine.EngineTest.test_removed_files_are_pruned_and_removed_keys_released` 在临时 HOME 的 `TreeItem._apply` 首次换入目录时遇到 `WinError 5`。单独复跑 8 次均通过，原因未确认。验证能否安全重试并保留回滚行为。
- **ai-project-setup 不提交时的格式化**：用户在第 4 步不要提交时，第 7 步的全量格式化和 `.git-blame-ignore-revs` 怎么处理没有写；第 9 步要求 `pre-commit run --all-files` 不改任何文件，在没格式化过的仓库上也做不到。要定下不提交时这一步怎么做。
- **复盘扫描 Antigravity 的会话记录**：现在只扫描 Claude Code 和 Codex，Antigravity 里的问题只能靠 agent 当场记。它的会话存在 `~/.gemini/antigravity/` 下，看起来是数据库和 protobuf（2026-12-17 只看过目录和文件名），能否稳定解析还要先查清。
- **在 Codex 里实测 dev-task 的审查步骤**：收尾审查在 Codex 里是开子 agent、显式用 `$review-agent` 审自基准提交以来的改动（含 `git add -N` 过的新文件）。2026-12-18 只确认了 `review-agent` 存在、本机 Codex 用过 `spawn_agent`，没有在 Codex 里跑过这一步；要确认它能被这样调起、审的范围对。
- **修复 perfrun.ps1 只传一个参数时将其拆为单字符的问题**。2026-12-24 实测，`-- python scratch/tasks/codex-question-notify/integration.py` 让 Python 尝试打开 `s`。PowerShell 的 `if` 输出把单元素数组展开成字符串，`@rest` 随后按字符传参。暂时用 `-- python -u scratch/test.py` 可正常运行。
