# Language packs

A pack applies when the repo tracks files of its language. The skill's own `tools/worktree_config.py` does not count: otherwise a repo without Python would select the python pack on the run after its adaptation. Its fast tools run as pre-commit hooks on every commit; its slow check joins the AGENTS.md completion criteria and the merge checks in `tools/worktree_config.py`, next to the repo's own build and test commands. Its assets live in `assets/packs/<pack>/`; a target file assembles them in this table's order.

| Pack | Applies when the repo tracks | Hooks (fast) | Slow check | Verified on a real repo |
| --- | --- | --- | --- | --- |
| `python` | `*.py` | ruff-check `--fix`, ruff-format | — | yes |
| `cpp` | C/C++ sources or headers, `CMakeLists.txt`, `*.cmake` | clang-format, gersemi | clang-tidy | yes |
| `js` | `*.js`, `*.ts` and their `jsx`/`tsx`/`m`/`c` variants, `*.css` | biome-check | — | no |
| `rust` | `*.rs` | rustfmt (`cargo fmt --all`) | `cargo clippy --all-targets -- -D warnings` | no |
| `go` | `*.go` | gofmt | `golangci-lint run` | no |
| `swift` | `*.swift` | swift-format (`swift format`) | — | yes |
| `shell` | shell scripts (`*.sh`, `*.bash`, shell shebangs) | shfmt, shellcheck | — | yes |
| `powershell` | `*.ps1`, `*.psm1`, `*.psd1` | PSScriptAnalyzer (`Invoke-Formatter`, `Invoke-ScriptAnalyzer`) | — | no |

Mark an unverified pack as such in the change list: its first real use is its test.

Every hook `rev` and tool version in the assets was checked against the hook repositories on 2026-12-16. rustfmt, gofmt and swift-format ship with their toolchains, so their hooks are `local` and nothing pins their versions.

## python

- Project values in `.ruff.toml`, kept with the comments that explain them: `line-length`, when the repo sets one, because changing it rewraps most of the code; `target-version`, the oldest Python the repo's scripts must run on (`py310` when the repo names none), because autofix rewrites code for the target version.

## cpp

- Project values: `HeaderFilterRegex` in `.clang-tidy` matches the repo's own source directories; `definitions` in `.gersemirc` lists the directories that define CMake functions (drop the key when there are none).
- A C/C++ repo without CMake drops the gersemi parts: the hook, `.gersemirc`, the CMake `.editorconfig` section and the `[cmake]` editor setting.
- clang-tidy runs with `--warnings-as-errors=*` over the repo's own translation units, after the build, reading its `compile_commands.json` (`CMAKE_EXPORT_COMPILE_COMMANDS=ON`), or through the build's own integration (`CMAKE_<LANG>_CLANG_TIDY` in a preset). Its findings depend on the standard library: MSVC's STL raises findings libstdc++ does not, so a repo clean on Linux may fail on Windows.

## js

- `biome.jsonc` turns Biome off for JSON: prettier keeps formatting JSON and YAML. Its `$schema` version moves with the hook's `rev`.
- It replaces ESLint and Prettier setups for JS/TS (`.eslintrc*`, `eslint.config.*`, `.prettierrc*`, `lint-staged` formatting): list their removal.

## rust

- The hook runs `cargo fmt --all` from the repo root, so `Cargo.toml` (a package or workspace) sits there; with another layout, add `--manifest-path`.

## go

- golangci-lint is a slow check, not a hook: the official hook lints only what changed since `HEAD`, and linters such as `unused` need the whole module. Developers install the release binary at the version in this pack's README asset. A repo's own `.golangci.yml` stays the repo's.

## shell

- shfmt takes indentation and its other options from `.editorconfig`.
- shellcheck runs with `--external-sources`: without it, a script that `source`s another file fails with SC1091 whenever that file is not among the files checked, which is every commit that leaves it alone.

## powershell

- The hook runs `tools/pre-commit/psscriptanalyzer.ps1`, an asset the skill owns whole, like a style file. It pins the PSScriptAnalyzer version and writes formatted files back with their original BOM: Windows PowerShell 5.1 reads a UTF-8 file without BOM in the system code page. A file that is not UTF-8 (UTF-16, or a code page such as GBK) fails the hook unchanged: writing it back as UTF-8 would lose characters or change its encoding, so converting it is the user's call.
