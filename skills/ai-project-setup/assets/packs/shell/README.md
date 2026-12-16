## 环境要求

- shfmt：编辑器保存 shell 脚本时用，版本与 shfmt 钩子的 `rev` 相同（去掉开头的 v 和结尾的 `-1`）

## 升级钩子版本

| 文件类型 | 钩子 | 编辑器侧的版本取决于 |
| --- | --- | --- |
| Shell | shfmt、shellcheck | PATH 中的 `shfmt`；ShellCheck 扩展自带的 shellcheck |
