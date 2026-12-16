## 环境要求

- LLVM（clangd、clang-format、clang-tidy），版本与 `.pre-commit-config.yaml` 里 clang-format 钩子的 `rev` 相同
- gersemi（`pip install gersemi==<gersemi 钩子的 rev>`）：编辑器保存 CMake 文件时用

## 升级钩子版本

| 文件类型 | 钩子 | 编辑器侧的版本取决于 |
| --- | --- | --- |
| C / C++ | clang-format | 本机安装的 LLVM / clangd |
| CMake | gersemi | PATH 中 pip 安装的 `gersemi` |
