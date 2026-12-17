# pre-commit 钩子：用 PSScriptAnalyzer 格式化并检查传入的 PowerShell 文件。
# 模块不经 pre-commit 安装，版本钉在 $Version；升级见 README「升级钩子版本」。
param([Parameter(ValueFromRemainingArguments)][string[]]$Paths)

$ErrorActionPreference = 'Stop'
$Version = '1.25.0'

if (-not (Get-Module -ListAvailable PSScriptAnalyzer | Where-Object Version -EQ $Version)) {
    Write-Error "PSScriptAnalyzer $Version is not installed: Install-Module PSScriptAnalyzer -RequiredVersion $Version -Scope CurrentUser"
}
Import-Module PSScriptAnalyzer -RequiredVersion $Version

$failed = $false
foreach ($path in $Paths) {
    # 按原来有无 BOM 写回：Windows PowerShell 5.1 把无 BOM 的 UTF-8 文件按系统代码页读
    $bytes = [IO.File]::ReadAllBytes($path)
    $hasBom = $bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF
    # 只处理 UTF-8：UTF-16 或 GBK 之类的文件按 UTF-8 写回会改掉编码或丢字，是否转换交给人决定
    $isUtf16 = $bytes.Length -ge 2 -and (($bytes[0] -eq 0xFF -and $bytes[1] -eq 0xFE) -or ($bytes[0] -eq 0xFE -and $bytes[1] -eq 0xFF))
    $start = if ($hasBom) { 3 } else { 0 }
    $text = $null
    if (-not $isUtf16) {
        try { $text = [Text.UTF8Encoding]::new($false, $true).GetString($bytes, $start, $bytes.Length - $start) } catch {}
    }
    if ($null -eq $text) {
        Write-Output "${path}: not UTF-8; convert it to UTF-8 (with BOM if Windows PowerShell 5.1 runs it), then commit again"
        $failed = $true
        continue
    }
    $formatted = Invoke-Formatter -ScriptDefinition $text
    # -cne：PowerShell 的 -ne 比较字符串时不区分大小写，会漏掉只改了大小写的格式化结果
    if ($formatted -cne $text) {
        [IO.File]::WriteAllText($path, $formatted, [Text.UTF8Encoding]::new($hasBom))
    }
    $issues = Invoke-ScriptAnalyzer -Path $path -Severity Warning, Error
    if ($issues) {
        $issues | Format-Table -AutoSize | Out-String -Width 200 | Write-Output
        $failed = $true
    }
}
if ($failed) {
    exit 1
}
