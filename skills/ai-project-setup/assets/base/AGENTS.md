# AGENTS.md

## 完成标准

## 改动放哪里

## 约束

- 格式交给 `git commit` 时的 pre-commit 钩子，会话中不单独运行：中途格式化会让磁盘上的文件与上下文里的文本对不上，后续编辑匹配失败。钩子改了文件、提交被拦下时，`git add` 后重新提交；检查失败时修问题本身。
- 规则都写进本文件。不新建 `CLAUDE.md`、`.claude/CLAUDE.md` 或 `CLAUDE.local.md`：有其中任何一个，Claude Code 就不再读本文件。

## 按需阅读

- 改某个特性前：它在 [docs/features/](docs/features/README.md) 里的文档。
- 要推翻现有做法前：[docs/adr/](docs/adr/README.md) 里的决策和理由。
- 找接下来做什么、记下任务范围外的发现：[docs/todo/](docs/todo/README.md)。
