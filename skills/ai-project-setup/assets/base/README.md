## 环境要求

- Git、Python、pre-commit 4.4+（`pip install pre-commit`）

## 首次准备

```bash
pre-commit install --allow-missing-config
git config blame.ignoreRevsFile .git-blame-ignore-revs
```

VS Code 用户安装工作区推荐的扩展（`.vscode/extensions.json`）。

## 升级钩子版本

格式由配置文件和工具版本共同决定。版本钉在 `.pre-commit-config.yaml` 的 `rev`，以 pre-commit 的结果为准；编辑器保存时的格式化器与钩子同版本，才得到同样的结果。

1. `pre-commit autoupdate`，或手工改单个钩子的 `rev`。
2. `pre-commit run --all-files`，产生的改动单独提交，再把这个提交的完整 SHA 加进 `.git-blame-ignore-revs`。
3. 编辑器侧按下表对齐到钩子的版本；编辑器侧先升级时，反过来改钩子的 `rev`。

| 文件类型 | 钩子 | 编辑器侧的版本取决于 |
| --- | --- | --- |
| JSON / YAML | prettier | Prettier 扩展自带的版本 |
| Markdown | markdownlint-cli2 | markdownlint 扩展自带的版本 |
