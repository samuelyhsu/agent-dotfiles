> 中文译文，仅供阅读，不部署。源文件：[skills/ai-project-setup/SKILL.md](../../../../skills/ai-project-setup/SKILL.md)，以源文件为准。

- **name**：ai-project-setup
- **description**：把一个仓库（新建的或已有的）适配到 AI 开发工作流（AGENTS.md 作规则入口、文档骨架、pre-commit 格式门禁、worktree 合入检查、编辑器设置、语言包），或者让已适配的仓库跟上本 skill 的最新状态。用于新建仓库时；被要求为 agent、pre-commit 或格式化工具准备、适配或升级仓库时；或者本 skill 改动之后。

# AI 项目适配

把仓库带到本 skill 资产所描述的状态：AGENTS.md 是每个 agent 都读的唯一规则文件；pre-commit 钩子在每次提交时格式化和检查；`tools/worktree_config.py` 定义 worktree-task skill 的合入检查；编辑器设置保证保存时的格式与钩子完全一致；有一套依据代码填实的文档骨架，让用户不读代码也能把控项目；仓库有项目 skill 时，有一个共享的项目 skill 目录。新仓库、已有仓库、被旧版本 skill 适配过的仓库，走的都是同一次运行：每次运行都拿仓库与当前资产比对，仓库里不留版本标记。

## 资产

`assets/base/` 适用于每个仓库；`assets/packs/<pack>/` 在仓库用到对应语言时适用（[packs.md](packs.md)）。资产路径就是目标路径去掉第一段开头的点（`assets/base/vscode/settings.json` 对应 `.vscode/settings.json`，`assets/packs/cpp/clang-tidy` 对应 `.clang-tidy`），这样资产永远不会作用于本 skill 自己的目录。一个目标文件由 base 资产和每个已应用语言包的同名资产拼成，顺序按 packs.md 里的表。

资产里的注释是中文。仓库的 AGENTS.md 写明用别的语言时，应用时翻译；之后的运行按含义而不是逐字节比较注释。

**风格文件**（`.editorconfig`、`.markdownlint.jsonc`，以及各语言包自己的文件：`.ruff.toml`、`.clang-format`、`.clang-tidy`、`.gersemirc`、`biome.jsonc`、`tools/pre-commit/psscriptanalyzer.ps1`）归 skill 所有：拼好的资产替换整个文件，只有项目值由仓库保留：packs.md 列出的那些；`.editorconfig` 里没有已应用语言包格式化的文件类型的一节（比如 Metal 着色器）；`.markdownlint.jsonc` 里资产没有配置的规则的设置，附注释说明仓库的文档为什么需要它。

**混合文件**（`.pre-commit-config.yaml`、`.gitignore`、`.gitattributes`、`.vscode/settings.json`、`.vscode/extensions.json`、`AGENTS.md`、`README.md`、`docs/*/README.md` 各索引）逐条合并：skill 的每个条目都存在且与资产一致；仓库自己的条目保留（配置文件里排在 skill 的条目之后；AGENTS.md 和 README 里放在读起来最顺的位置）；仓库已不再使用的语言包的条目删掉。条目的定义：

| 文件 | 条目 |
| --- | --- |
| `.pre-commit-config.yaml` | 一个钩子，按所在仓库的 URL 加钩子 id 区分（`local` 钩子按钩子 id），连同它的注释；资产的 `rev` 对整个 `repo` 块生效，仓库自己加在这个块里的钩子保留；base 资产设置的一个顶层键 |
| `.gitignore`、`.gitattributes` | 一行模式，连同它上方的注释 |
| `.vscode/settings.json` | 一个顶层键 |
| `.vscode/extensions.json` | 一个推荐扩展 id |
| `AGENTS.md`、`README.md`、`docs/*/README.md` | 按标题划分的一节，以及节里的一个列表项、表格行或段落；按仓库措辞，所以按含义比较 |

仓库里某个钩子的 `rev` 比资产里的新时，保留仓库的 `rev`，并报告资产落后了。仓库在 skill 的钩子上设了、而资产没有设的键保留，附注释说明原因（格式化器不能改写的第三方或生成代码的 `exclude`，仓库在 `pre-commit` 之外还安装的钩子类型所需的 `stages`），顶层的 `exclude` 也保留；每一项都在改动清单里写明。

仓库已经用别的方式格式化或检查同一类文件时（一个 `black` 钩子、`.prettierrc`、会被 Biome 包取代的 `.eslintrc`、另一份 markdownlint 配置），以 skill 的配置为准：删除旧配置作为改动清单里的一项。

## 步骤

1. **预检**：`git status --porcelain` 为空；否则停下来问。不论 skill 在会话的什么时候运行都要检查，不只在会话开头：`pre-commit run --all-files` 不会先 stash 未暂存的改动，第 7 步会把没提交的工作一起格式化进格式化提交。
2. **探测**：仓库用到的语言（`git ls-files`、构建清单）以及由此选中的语言包；每个资产目标，归类为缺失、一致或不同；会被语言包取代的格式化和 lint 配置；[reference.md](reference.md) 里的遗留部件、CLAUDE.md 文件、项目 skill 和文档；README、AGENTS.md；已有文档、注释和 commit 主要用什么语言，AGENTS.md 有没有写明；构建、测试和 lint 命令（README、CI、构建文件）。完成标准：每个资产目标和 reference.md 各清单里的每一项都已归类。
3. **改动清单**：每处改动一项，写明做什么、为什么、副作用：首次全量格式化会改写哪些文件、替换哪些配置、每个开发者要装哪些工具、Windows 上符号链接的前提。文档迁移和文档骨架各占一项。已有内容主要不是中文、AGENTS.md 又没写明语言的仓库，语言占一项：问用户以后用哪种。已适配的仓库，清单只列差异；清单为空说明仓库已是最新。没有 README 的仓库还需要一句话描述作为最小 README 的开头：在这一轮里一并问。
4. **停下**：呈上清单，用户挑选条目，并说明要不要边做边提交。
5. **应用**选中的条目（文档两项除外），按上面和 [reference.md](reference.md) 里的规则。AGENTS.md 或合入检查需要、但仓库里看不出来的事实，都问用户。
6. **安装**钩子：`pre-commit install --allow-missing-config`。所有 worktree 共用这个钩子，不加这个参数时，还没有配置文件的分支（包括合入之前的 `main`）一律提交不了。
7. **提交**，用户在第 4 步要求了提交时，按仓库的提交风格。这里最多提交三次，赶在第 8 步动文档之前，这样格式化提交里没有别的改动：
   1. 适配本身（它的钩子会处理它暂存的文件）；
   2. 反复运行 `pre-commit run --all-files` 直到通过；它改动的文件单独提交；
   3. 把这个提交的完整 SHA 追加到 `.git-blame-ignore-revs`，上方加一行注释说明它是什么。

   第 2 步什么都没改时，跳过第 2、3 步。
8. **文档**：选中的文档条目，按 reference.md 的「Docs」一节：先迁移，再建骨架；用户要求提交时各提交一次。
9. **验证**：AGENTS.md 的完成标准通过；`pre-commit run --all-files` 通过且不改任何文件，适配还没提交时先暂存所有新文件再运行，因为它只检查索引里的文件；`git rev-parse --git-path hooks/pre-commit` 存在；重新探测一遍，没有要改的。完成标准：每一条都成立，或者它的失败已写进报告。
10. **报告**：采纳和拒绝的条目、每个开发者要装的工具、每项验证的结果，以及骨架里看得出的缺口：没有文档的功能、等用户确认的 ADR 候选和术语。
