## 升级钩子版本

| 文件类型 | 钩子 | 编辑器侧的版本取决于 |
| --- | --- | --- |
| JS / TS / CSS | biome-check | 项目依赖或 PATH 里的 `biome`（`npm i -D -E @biomejs/biome@<rev 去掉开头的 v>`）；同时改 `biome.jsonc` 里 `$schema` 的版本 |
