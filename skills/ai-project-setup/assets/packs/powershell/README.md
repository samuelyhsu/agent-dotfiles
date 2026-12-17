## 环境要求

- PowerShell 7（`pwsh`）与 PSScriptAnalyzer（`Install-Module PSScriptAnalyzer -RequiredVersion <版本> -Scope CurrentUser`，版本见 `tools/pre-commit/psscriptanalyzer.ps1` 的 `$Version`）

## 升级钩子版本

| 文件类型 | 钩子 | 编辑器侧的版本取决于 |
| --- | --- | --- |
| PowerShell | psscriptanalyzer（`tools/pre-commit/psscriptanalyzer.ps1`，钉在 `$Version`，不随 `pre-commit autoupdate` 升级） | PowerShell 扩展自带的 PSScriptAnalyzer |
