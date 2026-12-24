---
code:
  - skills/ai-project-setup/**
---

# AI 项目适配

## 用途

全局 skill `ai-project-setup` 由 `sync.py` 部署到三个工具，把任意仓库（新建的或已有的）适配到 AI 开发工作流。它取代了旧的 ai_project_template 模板仓库。

适配后的仓库可以看到这些结果：

- 规则只有 AGENTS.md 一份，没有 CLAUDE.md；仅当本机上仓库的上级目录有 CLAUDE.md 时，留一个只含 `@AGENTS.md` 的 CLAUDE.md。
- 有 `.pre-commit-config.yaml`，钩子已装进 `.git/hooks/`；`.editorconfig`、`.gitattributes`、`.markdownlint.jsonc` 和 `.vscode/` 保证保存时的格式与提交时一致。
- 文档按固定布局放：`ARCHITECTURE.md`、`GLOSSARY.md`、`docs/features/`、`docs/adr/`、`docs/todo/`，需要时有 `docs/guides/`；适配时依据代码填实，没有文档的关键特性在 `docs/features/README.md` 里标「缺」。已有文档搬进这套布局。
- 有构建、测试或慢检查时，有 `tools/worktree_config.py`，dev-task 合入时会跑它定义的检查。`.gitignore` 忽略 `/scratch/`。
- 已有内容主要不是中文、AGENTS.md 又没写明语言的仓库，适配时由用户选定语言，写进 AGENTS.md 的「约束」。
- 用户要求提交时，首次适配最多落下五个提交：适配本身、全量格式化、把格式化提交写进 `.git-blame-ignore-revs`、文档迁移、文档骨架。

操作步骤和规则以随 skill 部署的 [SKILL.md](../../skills/ai-project-setup/SKILL.md)、[reference.md](../../skills/ai-project-setup/reference.md)、[packs.md](../../skills/ai-project-setup/packs.md) 为准，只在那里写全。本文写维护时才需要的内容：设计理由、不变式、限制，以及升级资产版本的步骤。

## 入口与关键符号

- `SKILL.md`：资产的命名和应用规则（风格文件、混合文件、条目的定义），以及 Preflight 到 Report 的十个步骤。
- `reference.md`：AGENTS.md 与 CLAUDE.md、README、文档的迁移与骨架、`tools/worktree_config.py`、项目 skill 目录，以及旧模板遗留部件的处理方法。
- `packs.md`：语言包表（适用条件、提交钩子、慢检查、是否在真实仓库验证过）和各包的项目值与注意事项。
- `assets/base/`：每个仓库都要的资产。`assets/packs/<pack>/`：各语言包的资产片段。

## 流程

```mermaid
flowchart TD
    pre["工作区干净"] --> survey["探测语言、各资产目标的状态、要替换的格式化配置、遗留部件、CLAUDE.md、项目 skill、已有文档的去处、构建与测试命令"]
    survey --> list["列清单：每项写做什么、为什么、副作用"]
    list -->|清单为空| done["仓库已是最新"]
    list --> pick["停下，用户挑选"]
    pick --> apply["应用：风格文件整份覆盖，混合文件逐条合并，起草 AGENTS.md 与 worktree_config.py"]
    apply --> install["pre-commit install --allow-missing-config"]
    install -->|用户要求提交| commits["提交适配 → pre-commit run --all-files 的改动单独提交 → SHA 记入 .git-blame-ignore-revs"]
    install --> docs["文档：先迁移，再用 architecture-doc 等 skill 填实骨架"]
    docs --> verify["验证：完成标准、全量 pre-commit 无改动、钩子已装、重新探测无差异"]
    commits --> docs
    verify --> report["报告，列出没有文档的特性、ADR 候选和待定术语"]
```

重跑走同一条流程。目标仓库不留版本标记，每次都拿仓库与当前资产逐项比对。

## 不变式与边界情况

- skill 目录必须有 SKILL.md：部署测试 `test_fresh_deploy_then_idempotent` 对 `skills/` 下每个目录检查三个工具里都部署出了 SKILL.md；frontmatter 的 `name` 等于目录名、`description` 非空由 `test_frontmatter_name_matches_the_directory` 检查。
- 资产路径去掉首段开头的点（`assets/base/gitignore` 对应 `.gitignore`）。`.gitignore`、`.gitattributes`、`.editorconfig`、`.markdownlint.jsonc` 这类文件放在仓库子目录里也会对所在目录生效；保留点号的话，它们会改变本仓库里 `assets/` 下文件的忽略、换行、编辑器和 lint 行为。`test_asset_paths_drop_the_leading_dot`
- 每个钩子对应一个编辑器格式化器：同一语言的 pre-commit 片段、`vscode/settings.json`、`vscode/extensions.json`，以及 README 片段里的对齐行，要一起改。`unguarded`
- 每类文件只交给一个格式化器：prettier 只管 JSON/YAML，Markdown 归 markdownlint，JS/TS/CSS 归 Biome（`biome.jsonc` 关掉了 JSON），clang-format 限定为 `types_or: [c, c++]`，ruff-format 限定为 `types_or: [python, pyi]`。`unguarded`
- `biome.jsonc` 里 `$schema` 的版本等于 Biome 钩子的 `rev`。`test_biome_schema_moves_with_the_hook`
- 带 `--fix` 的 ruff-check 排在 ruff-format 之前：自动修复后的代码还要再格式化。`test_ruff_fixes_before_it_formats`
- base 的 pre-commit-hooks 在 dev-task 的合入检查里也要真的检查：`check-merge-conflict` 带 `--assume-in-merge`，`check-added-large-files` 带 `--enforce-all`（原因见「决策」）。`test_hooks_still_check_after_the_merge_commit`
- 批处理文件（`.bat`、`.cmd`，扩展名不分大小写：Windows 上 git 按 `core.ignorecase` 匹配属性）是 CRLF：`gitattributes` 设 `eol=crlf`，`editorconfig` 设 `end_of_line = crlf`，`mixed-line-ending --fix=lf` 排除它们；少一处，保存或提交时就会被改回 LF。`test_batch_files_stay_crlf`

## 配置

钩子版本在各 pre-commit 片段的 `rev` 里。不经 `pre-commit autoupdate` 管理的版本有三处：PowerShell 脚本里的 `$Version`、Go 包 README 片段里的 golangci-lint 版本、Biome 的 `$schema`。

升级资产里的版本：

1. 把 base 和各语言包的远程钩子仓库拼成一份临时配置，在临时 git 仓库里跑 `pre-commit autoupdate`；再读每个仓库在新 tag 下的 `.pre-commit-hooks.yaml`，核对钩子 id 和参数是否变了。
2. 同步改上面那三处版本，以及 packs.md 里的核对日期。
3. 已验证的包（python、cpp）要在 project_template_cpp 的副本上跑一遍新版本，确认不会重新格式化已有代码；会重新格式化时，在下一次适配的清单里写明这个副作用。
4. 在已适配的仓库上重跑本 skill，它们就升到新版本。

## 限制

- JS/TS、Rust、Go、PowerShell 四个语言包没有在真实仓库上验证过，只保证配置语法正确、版本已查实。2026-12-16 在临时仓库里用样例文件冒烟测试过 JS/TS、Go 的钩子；Rust、PowerShell 的钩子没有运行过，因为本机没有 cargo，也没有装 PSScriptAnalyzer。Swift、Shell 两个包 2026-12-17 在一个 iOS 仓库（reconstruction_app）上跑过全量钩子。
- rustfmt、gofmt、swift-format 随各自工具链安装，pre-commit 钉不住它们的版本，团队只能靠工具链约定统一。PSScriptAnalyzer 的版本钉在脚本里，`pre-commit autoupdate` 不会升级它。
- 仓库钉不住编辑器侧的版本：LLVM/clangd、pip 装的 gersemi 和 ruff、扩展自带的 prettier、markdownlint、PSScriptAnalyzer 都各自升级。版本与钩子不一致时，保存出来的格式可能和提交时不同，以提交时钩子的结果为准。
- PowerShell 扩展的格式化设置（`powershell.codeFormatting.*`）与 `Invoke-Formatter` 默认的 CodeFormatting 预设是否一致，没有核对过。
- clang-tidy 的结果依赖标准库实现。2026-12-16 观察到：project_template_cpp 在 Windows 上用 MSVC 的 STL 跑 clang-tidy 21.1.8，`apps/crc16file/main.cpp` 报出 bugprone-exception-escape、misc-include-cleaner、misc-const-correctness 三条；同一份代码在 Linux（libstdc++）上的结果没有在本机验证。
- 没有 CI 兜底：构建、测试和慢检查只靠 AGENTS.md 的完成标准和 worktree 合入检查在本地跑。
- markdownlint 只提示、不拦截：规则都设为 warning，pre-commit 默认不显示；用 `pre-commit run markdownlint-cli2 --verbose --files <路径>` 查看。
- 本 skill 随本仓库部署给团队成员，不随目标仓库分发；目标仓库也不复述全局指令和 skill 里的规则。没部署本仓库的贡献者能用目标仓库里的钩子和文档，但读不到这些规则。

## 决策

本仓库没有 `docs/adr/`，塑造本特性的取舍记在这里：

- **用 skill 取代模板仓库**：模板仓库靠 git `template` remote 合并来同步，派生项目改过的文件每次都要三方合并，而且只适用于从模板创建出来的仓库。skill 对任意仓库按资产逐项比对，重跑就能补齐差异，不需要共享 git 历史。
- **不迁旧工作流**：旧模板的 `tools/worktree.py`、`task-start`/`task-finish` 和 `.tasks/` 链接由全局 dev-task skill 取代；在目标仓库里遇到时提议删除。
- **不建 CLAUDE.md**：Claude Code 只在工作目录及其上级都没有 `CLAUDE.md`、`.claude/CLAUDE.md`、`CLAUDE.local.md` 时才读 AGENTS.md（2026-12-16 查阅 <https://code.claude.com/docs/en/memory>）。不建 CLAUDE.md，三个工具就读同一份规则。代价是谁新建一个 CLAUDE.md，Claude Code 就看不到 AGENTS.md 了，所以全局指令写明不新建。上级目录（工作区）已有 CLAUDE.md 时不删仓库里只含 `@AGENTS.md` 的 CLAUDE.md：此时 Claude Code 只读 CLAUDE.md，靠这个导入才读到 AGENTS.md（同一页文档，2026-12-17 查阅）。
- **骨架一次建全，并用勘察结果填实**：只放标题和说明的空文件会长期空着，agent 也会读到没有信息的文件；填实后当天就能靠它把控项目。缺的特性文档不在适配时写完，一次审不过来，记进待办逐篇写。
- **通用规则不写进目标仓库**：团队成员都从本仓库部署全局提示词和各 skill，文档布局、工作流，以及格式交给提交钩子、不建 CLAUDE.md 这类每个仓库都一样的规则只写在那里，目标仓库只放文档本身、AGENTS.md 里的指针和仓库自己的规定，免得每个仓库一份副本、改规则时逐个重跑。
- **旧文档搬进新布局，不原地保留**：新文档按全局规则写进 `docs/features/`，旧文档留在外面就长期两套并存。正文和章节号不动，因为代码注释按章节号引用。
- **文档在工具提交之后才动**：全量格式化的提交里只有格式改动，迁移提交里只有移动和引用修正，两者都好审。
- **语言写进目标仓库的 AGENTS.md，选中文也写**：全局提示词固定用中文，只认仓库自己写明的例外，不写明的英文仓库会中英混杂。仓库不留版本标记，选了中文却不写，重跑时会再问一遍。
- **没做的事只放 `docs/todo/`**：方案和现状混在一起时，agent 会把没做的方案当成已有功能。
- **源码目录不管**：各语言有自己的惯例，搬动会牵动构建脚本、import 和 git 历史；C++ 的源码结构由 project-template-cpp 负责。
- **钉死钩子版本**：格式化结果同时取决于配置和工具版本，只有钉死版本，多人、多台机器和重跑才得到一样的结果。
- **clang-format 钉在 21.1.8，不追最新版**：编辑器保存时用的 clangd 一台机器只有一个版本，而固件仓库和它们的子模块都钉 21.1.8，单个仓库升上去，编辑器就总有一边对不上（2026-12-24 用户决定）。升级时要和这些仓库、各人的 LLVM 一起升。已钉更新版本的仓库按 SKILL.md 保留自己的 `rev`。
- **markdownlint 全部设为 warning 并带 `--fix`**：能修的自动修掉，修不了的只提示，免得中文文档里的误报拦住提交。
- **`.ruff.toml` 的 target-version 钉在 py310**：自动修复会按目标版本改写代码；取 Ubuntu 22.04 LTS 自带的 3.10，改出来的代码在旧环境上也能跑。仓库写明了自己的最低版本时用仓库的。
- **Python 行宽由仓库保留**：2026-12-17 在 ups_location_algorithm 上预演，把它的 120 列改成 Ruff 默认的 88 会重排 27 个文件，淹没 blame，却不改善任何东西。
- **python 包的 `.gitignore` 不列 `/.ruff_cache/`**：ruff 建缓存目录时会在里面放一个忽略全部内容的 `.gitignore`（2026-12-16 本机实测）。
- **`.claude/skills` 整个链接到 `.agents/skills`**：Codex 和 Antigravity 读 `.agents/skills/`，Claude Code 只读 `.claude/skills/`。整个目录链接过去，新增 skill 时不用再维护链接；不链接整个 `.claude/`，因为 `claude --worktree` 拒绝在 `.claude` 是符号链接的仓库里建工作树。
- **项目 skill 目录只在仓库已有项目 skill 时才建**：符号链接在 Windows 上要求开发者模式和 `core.symlinks=true`，没有 skill 的仓库不必承担这个前提（推断）。
- **会话中不跑格式化，交给提交钩子**：中途格式化会让磁盘内容与 agent 上下文里的文本对不上，后续编辑匹配失败；`ruff-check --fix` 还会删掉刚写、下一步才用到的 import。
- **慢检查不进提交钩子**：构建、测试和 clang-tidy、clippy、golangci-lint 这类慢 linter 放进完成标准和合入检查。golangci-lint 的官方钩子只检查 `HEAD` 之后的改动，而 `unused` 这类 linter 要看整个模块。
- **全量格式化单独提交，并记入 `.git-blame-ignore-revs`**：`git blame` 和 GitHub 的 blame 视图会跳过这个提交，不被纯格式改动淹没。
- **风格文件整份覆盖，混合文件逐条合并**：风格是跨仓库统一的约定，归 skill 所有；混合文件里仓库有自己的条目（构建目录的忽略规则、本地钩子、项目专属的编辑器设置），合并时保留。风格文件里资产管不到的部分例外：没有语言包格式化的文件类型（如 Metal）在 `.editorconfig` 里的缩进、资产没配置的 markdownlint 规则，是仓库自己文件的约定而不是跨仓库的风格，覆盖掉只会让编辑器按另一种缩进改现有文件，或在文档里多出成片的提示，所以作为项目值保留。
- **语言包与项目已有配置冲突时以 skill 为准**：同一类文件只能有一种格式化结果。例外是仓库在 skill 钩子上加的、资产没设的键，它们不改变格式化结果：`exclude`，仓库排除的第三方或生成代码不该被格式化器改写；`stages`，仓库在 `pre-commit` 之外还装了别的钩子类型时要写明，因为 pre-commit-hooks 的清单给 `trailing-whitespace`、`end-of-file-fixer`、`check-added-large-files`、`destroyed-symlinks` 写死了 stages，不跟顶层的 `default_stages`。
- **pre-commit-hooks 的两项检查带参数**：dev-task 提交合并时跳过钩子，之后才对合并范围跑 `pre-commit run --from-ref`；这时 git 已不在合并中、暂存区也是空的，不带 `--assume-in-merge` 的 `check-merge-conflict` 和不带 `--enforce-all` 的 `check-added-large-files` 什么都不查（pre-commit-hooks v6.0.0 源码）。代价是每次提交也查冲突标记：单独一行恰好 7 个 `=` 的 setext 标题会被误报。
- **`.pre-commit-config.yaml` 按钩子合并，不按 `repo` 块整块替换**：仓库常在同一个钩子仓库里多启用几个钩子，整块替换会把它们删掉。
- **skill 自己加的 `tools/worktree_config.py` 不触发 python 包**：否则没有 Python 的仓库第二次适配时多出一个语言包，首次与重跑的结果不一致。
- **本地钩子用 `language: unsupported`**：pre-commit 4.4 起用它作 `system` 的别名，`system` 将来会被弃用（pre-commit CHANGELOG 4.4.0）。
- **Rust 钩子用 `cargo fmt --all`**：`cargo fmt` 从 `Cargo.toml` 读 edition，直接调用 rustfmt 时默认按 2015 edition 解析（rustfmt README）。
