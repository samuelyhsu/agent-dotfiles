## 环境要求

- Rust 工具链（rustup），带 rustfmt 与 clippy 组件

## 升级钩子版本

| 文件类型 | 钩子 | 编辑器侧的版本取决于 |
| --- | --- | --- |
| Rust | rustfmt（`cargo fmt`） | 同一个工具链的 rustfmt；钩子没有 `rev`，团队靠 `rust-toolchain.toml` 或约定统一工具链版本 |
