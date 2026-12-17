# 确保计划任务 agent-governor 存在并指向已部署的看门狗脚本；由 sync.py 调用，不单独使用。
# 以当前用户身份、登录时触发；非提权进程即可注册（2026-12-16 在 Windows 10 LTSC 2021 上实测）。
param(
    [Parameter(Mandatory)] [string]$ScriptPath,
    # 看门狗脚本刚被更新时传入：正在运行的旧实例不会重新加载脚本。
    [switch]$Restart
)

$ErrorActionPreference = 'Stop'
$name = 'agent-governor'
$pwsh = (Get-Command pwsh).Source
$arguments = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ScriptPath`""

$task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
$action = if ($task) { $task.Actions | Select-Object -First 1 }
if (-not $task -or $action.Execute -ne $pwsh -or $action.Arguments -ne $arguments) {
    $user = "$env:USERDOMAIN\$env:USERNAME"
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
        -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $name -Force `
        -Description 'Run AI coding agent process trees (claude/codex/agy) at BelowNormal; isolate perfrun cores. See %LOCALAPPDATA%\agent-governor.' `
        -Action (New-ScheduledTaskAction -Execute $pwsh -Argument $arguments) `
        -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $user) `
        -Principal (New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive) `
        -Settings $settings | Out-Null
    Write-Output "registered scheduled task $name"
    $Restart = $true
}

if ($Restart) {
    Stop-ScheduledTask -TaskName $name
    # 任务设了 MultipleInstances IgnoreNew：旧实例还在 Running 时这次启动会被忽略，先等它停下
    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-ScheduledTask -TaskName $name).State -eq 'Running' -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 200
    }
    if ((Get-ScheduledTask -TaskName $name).State -eq 'Running') {
        throw "scheduled task $name is still running 10s after Stop-ScheduledTask, so the updated script was not started; run Stop-ScheduledTask $name, then Start-ScheduledTask $name"
    }
    Start-ScheduledTask -TaskName $name
    Write-Output "restarted scheduled task $name"
}
