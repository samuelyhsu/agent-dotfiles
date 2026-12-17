# perfrun：以 Normal 优先级、绑定指定核运行性能/计时测试。
# 用法：pwsh -NoProfile -File <本目录>\perfrun.ps1 [-Cores 0-11] [-Isolate] -- <命令> [参数...]
# 代理的进程树默认被 agent-governor 降为 BelowNormal，计时测试若也以 BelowNormal 运行，结果会随前台活动波动，所以走这里提回 Normal。
# 绑核让 Normal 级别的测试占不满整机，前台在其余核上总能抢过代理任务；测试没用满的核，BelowNormal 任务照样能用，不浪费。
# 默认核范围读自同目录 perfrun.json，由 ai_instruction_manager 的 sync.py 按本机 CPU 探测后写入（见其 aimgr/windows.py）。
# -Isolate 用于严格的 A/B 计时：同一时刻只允许一个隔离测试，并请看门狗把其他代理任务挪出测试核（代价是这些核可能闲置）。
# 不论是否隔离都要登记 perf\<pid>.json：看门狗据此识别 perfrun 的进程树，不把它当成逃逸进程降回 BelowNormal。
# 不声明 param 块而手工解析 $args：-File 模式下 pwsh 不认 "--"，声明参数会把被测命令的 -c 之类参数当成自己的。
# pwsh -File 会把 "-x:y" 形式的参数拆成 "-x" "y"，被测命令需要这种写法时请改用空格分隔。

$ErrorActionPreference = 'Stop'

function Write-PerfMsg([string]$Message) { [Console]::Error.WriteLine("perfrun: $Message") }

function ConvertTo-CoreMask([string]$Spec) {
    # 亲和性掩码最多 64 位，只覆盖一个处理器组。
    $n = [math]::Min([Environment]::ProcessorCount, 64)
    $mask = 0L
    foreach ($part in $Spec -split ',') {
        if ($part -match '^\s*(\d+)\s*-\s*(\d+)\s*$') { $lo = [int]$Matches[1]; $hi = [int]$Matches[2] }
        elseif ($part -match '^\s*(\d+)\s*$') { $lo = [int]$Matches[1]; $hi = $lo }
        else { throw "bad -Cores value '$Spec' (expected e.g. 0-11 or 0,2,4-7)" }
        if ($lo -gt $hi -or $hi -ge $n) { throw "bad -Cores value '$Spec' (logical processors are 0-$($n - 1))" }
        for ($c = $lo; $c -le $hi; $c++) { $mask = $mask -bor (1L -shl $c) }
    }
    $mask
}

$configPath = Join-Path $PSScriptRoot 'perfrun.json'
if (-not (Test-Path -LiteralPath $configPath)) {
    Write-PerfMsg "missing $configPath; run sync.py from the ai_instruction_manager repo"
    exit 2
}
$cores = [string](Get-Content -Raw -LiteralPath $configPath | ConvertFrom-Json).cores
$isolate = $false
$i = 0
while ($i -lt $args.Count) {
    $a = [string]$args[$i]
    if ($a -eq '--') { $i++; break }
    if ($a -eq '-Isolate') { $isolate = $true; $i++; continue }
    if ($a -eq '-Cores' -and $i + 1 -lt $args.Count) { $cores = [string]$args[$i + 1]; $i += 2; continue }
    break  # 没写 "--" 时，第一个不认识的参数就是被测命令
}
if ($i -ge $args.Count) {
    Write-PerfMsg 'usage: pwsh -NoProfile -File perfrun.ps1 [-Cores 0-11] [-Isolate] -- <command> [args...]'
    exit 2
}
$command = @($args[$i..($args.Count - 1)] | ForEach-Object { [string]$_ })
try { $mask = ConvertTo-CoreMask $cores } catch { Write-PerfMsg $_.Exception.Message; exit 2 }

$perfDir = Join-Path $env:LOCALAPPDATA 'agent-governor\perf'
New-Item -ItemType Directory -Force -Path $perfDir | Out-Null
$marker = Join-Path $perfDir "$PID.json"
$ack = Join-Path $perfDir "$PID.ack"

$mutex = $null
$code = 1
try {
    if ($isolate) {
        # 两个隔离测试同时跑会互相干扰计时。
        $mutex = [Threading.Mutex]::new($false, 'Local\agent-governor-perfrun')
        $owned = $false
        try { $owned = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $owned = $true }
        if (-not $owned) {
            Write-PerfMsg 'another isolated perfrun is running; waiting for it to finish'
            try { [void]$mutex.WaitOne() } catch [Threading.AbandonedMutexException] {}
        }
    }

    $me = Get-Process -Id $PID
    # PID 会被复用：同 PID 的上一个 perfrun 留下的确认文件不能当成这次隔离已生效
    Remove-Item -LiteralPath $ack -ErrorAction SilentlyContinue
    # 先登记再提权：看门狗先读优先级后读登记，这个顺序保证它不会把刚提权的 perfrun 降回去。
    [ordered]@{
        pid     = $PID
        start   = $me.StartTime.ToFileTimeUtc()
        mask    = $mask
        isolate = $isolate
        cores   = $cores
        command = $command -join ' '
        since   = (Get-Date -Format s)
    } | ConvertTo-Json -Compress | Set-Content -LiteralPath $marker -Encoding utf8
    $me.PriorityClass = 'Normal'
    $me.ProcessorAffinity = [IntPtr]$mask

    $isolation = 'off'
    if ($isolate) {
        $deadline = (Get-Date).AddSeconds(6)
        while (-not (Test-Path -LiteralPath $ack) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 200 }
        $isolation = if (Test-Path -LiteralPath $ack) { 'on' } else { 'NOT confirmed (is the agent-governor task running?)' }
    }
    Write-PerfMsg ('priority=Normal cores={0} (mask 0x{1:X}) isolation={2}' -f $cores, $mask, $isolation)

    $exe = $command[0]
    $rest = if ($command.Count -gt 1) { $command[1..($command.Count - 1)] } else { @() }
    $global:LASTEXITCODE = $null
    # 不捕获输出：被测命令直接继承本进程的标准输出，避免 PowerShell 重新编码或缓冲。
    & $exe @rest
    $ok = $?
    $code = if ($null -ne $global:LASTEXITCODE) { $global:LASTEXITCODE } elseif ($ok) { 0 } else { 1 }
} finally {
    Remove-Item -LiteralPath $marker, $ack -ErrorAction SilentlyContinue
    if ($null -ne $mutex) { try { $mutex.ReleaseMutex() } catch {} }
}
exit $code
