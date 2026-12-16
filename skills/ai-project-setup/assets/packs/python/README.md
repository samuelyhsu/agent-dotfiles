## 环境要求

- Ruff（`pip install ruff==<ruff-pre-commit 的 rev 去掉开头的 v>`）：编辑器保存 Python 文件时优先用它，没有时用 Ruff 扩展自带的版本

## 升级钩子版本

| 文件类型 | 钩子 | 编辑器侧的版本取决于 |
| --- | --- | --- |
| Python | ruff-check（带 `--fix`）、ruff-format | Python 环境里 pip 安装的 `ruff`，没有时用 Ruff 扩展自带的版本 |
