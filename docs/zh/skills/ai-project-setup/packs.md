> 中文译文，仅供阅读，不部署。源文件：[skills/ai-project-setup/packs.md](../../../../skills/ai-project-setup/packs.md)，以源文件为准。

# 语言包

仓库跟踪了某种语言的文件时，对应的语言包就适用。skill 自己的 `tools/worktree_config.py` 不算：否则没有 Python 的仓库适配之后，下一次运行就会选中 python 包。它的快速工具作为 pre-commit 钩子在每次提交时运行；它的慢检查加入 AGENTS.md 的完成标准和 `tools/worktree_config.py` 的合入检查，与仓库自己的构建和测试命令并列。资产在 `assets/packs/<pack>/`；目标文件按本表的顺序拼接它们。

| 语言包 | 仓库跟踪了这些文件时适用 | 钩子（快） | 慢检查 | 在真实仓库上验证过 |
| --- | --- | --- | --- | --- |
| `python` | `*.py` | ruff-check `--fix`、ruff-format | — | 是 |
| `cpp` | C/C++ 源文件或头文件、`CMakeLists.txt`、`*.cmake` | clang-format、gersemi | clang-tidy | 是 |
| `js` | `*.js`、`*.ts` 及其 `jsx`/`tsx`/`m`/`c` 变体、`*.css` | biome-check | — | 否 |
| `rust` | `*.rs` | rustfmt（`cargo fmt --all`） | `cargo clippy --all-targets -- -D warnings` | 否 |
| `go` | `*.go` | gofmt | `golangci-lint run` | 否 |
| `swift` | `*.swift` | swift-format（`swift format`） | — | 否 |
| `shell` | shell 脚本（`*.sh`、`*.bash`、shell 的 shebang） | shfmt、shellcheck | — | 否 |
| `powershell` | `*.ps1`、`*.psm1`、`*.psd1` | PSScriptAnalyzer（`Invoke-Formatter`、`Invoke-ScriptAnalyzer`） | — | 否 |

在改动清单里标出未验证的语言包：它第一次在真实仓库上使用就是它的测试。

资产里每个钩子的 `rev` 和工具版本都在 2026-12-16 对照钩子仓库核实过。rustfmt、gofmt 和 swift-format 随各自的工具链发布，所以它们的钩子是 `local`，没有东西钉住它们的版本。

## python

- `.ruff.toml` 里的项目值，连同解释它们的注释一起保留：`line-length`，仓库设了就保留，因为改它会让大半代码重新折行；`target-version`，仓库脚本必须支持的最老 Python（仓库没有写明时用 `py310`），因为自动修复会按目标版本改写代码。

## cpp

- 项目值：`.clang-tidy` 里的 `HeaderFilterRegex` 匹配仓库自己的源码目录；`.gersemirc` 里的 `definitions` 列出定义了 CMake 函数的目录（没有就删掉这个键）。
- 不用 CMake 的 C/C++ 仓库去掉 gersemi 的部分：钩子、`.gersemirc`、`.editorconfig` 里的 CMake 节，以及编辑器的 `[cmake]` 设置。
- clang-tidy 带 `--warnings-as-errors=*`，在构建之后对仓库自己的翻译单元运行，读构建产出的 `compile_commands.json`（`CMAKE_EXPORT_COMPILE_COMMANDS=ON`）；或者走构建自带的集成（preset 里的 `CMAKE_<LANG>_CLANG_TIDY`）。它的结果依赖标准库：MSVC 的 STL 会报出 libstdc++ 下没有的问题，所以在 Linux 上干净的仓库在 Windows 上可能不过。

## js

- `biome.jsonc` 对 JSON 关掉 Biome：JSON 和 YAML 仍由 prettier 格式化。它的 `$schema` 版本随钩子的 `rev` 一起改。
- 它取代 JS/TS 的 ESLint 和 Prettier 配置（`.eslintrc*`、`eslint.config.*`、`.prettierrc*`、`lint-staged` 里的格式化）：把删除它们列入清单。

## rust

- 钩子在仓库根目录运行 `cargo fmt --all`，所以 `Cargo.toml`（一个包或 workspace）要在根目录；布局不同时加 `--manifest-path`。

## go

- golangci-lint 是慢检查而不是钩子：官方钩子只检查 `HEAD` 之后的改动，而 `unused` 这类 linter 需要看整个模块。开发者按本包 README 资产里的版本安装发布的二进制。仓库自己的 `.golangci.yml` 仍归仓库。

## shell

- shfmt 从 `.editorconfig` 读取缩进和其他选项。
- shellcheck 带 `--external-sources` 运行：不带时，`source` 了别的文件的脚本，只要那个文件不在被检查的文件里（没改动它的每次提交都是这样），就会报 SC1091 而失败。

## powershell

- 钩子运行 `tools/pre-commit/psscriptanalyzer.ps1`，这个资产像风格文件一样整份归 skill 所有。它钉住 PSScriptAnalyzer 的版本，写回格式化后的文件时保留原来的 BOM：Windows PowerShell 5.1 会把没有 BOM 的 UTF-8 文件按系统代码页读。不是 UTF-8 的文件（UTF-16，或 GBK 之类的代码页）让钩子失败、文件不动：按 UTF-8 写回会丢字或改掉编码，要不要转换由用户决定。
