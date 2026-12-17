## 环境要求

- Go 工具链（带 gofmt）
- golangci-lint v2.16.0：按官方文档装预编译二进制（<https://golangci-lint.run/docs/welcome/install/local/>），官方不保证 `go install` 装出的版本可用

## 升级钩子版本

| 文件类型 | 钩子 | 编辑器侧的版本取决于 |
| --- | --- | --- |
| Go | gofmt | 同一个 Go 工具链；钩子没有 `rev`，团队靠 `go.mod` 的 `toolchain` 或约定统一版本 |
