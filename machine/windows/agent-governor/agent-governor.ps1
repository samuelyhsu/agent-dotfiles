# Agent 看门狗：让 AI 编码代理（Claude Code、Codex、Antigravity）启动的进程树默认以 BelowNormal 运行，
# 代理占满 CPU 时前台仍能随时抢占；perfrun 性能测试的进程树豁免降级，带 -Isolate 时再把其他代理任务挪出测试核，避免同核争抢扰乱计时。
# 只管 CPU：优先级类不改变 I/O 与内存页优先级（实测降到 Idle 两者仍为 Normal），内存耗尽造成的卡顿不在此列。
# 优先级与亲和性都会被子孙进程继承（经 pwsh、Git Bash 实测），所以根进程出现时降一次即可；此后只纠正
# “父进程已降级、自己却生为 Normal”的逃逸进程。父进程是 Normal 时视为有意提权（perfrun、自行提权的基准脚本），不干预。
# 由计划任务 agent-governor 在登录时启动。卸载：Unregister-ScheduledTask agent-governor；已降级的进程会保持 BelowNormal 直到退出。
# 日志：logs\governor-<日期>.log；perfrun 登记：perf\<pid>.json；看门狗确认隔离已生效：perf\<pid>.ack。
param(
    [double]$IntervalSec = 2,
    # agy.exe 是 Antigravity 的代理进程；它执行命令时是否以自己为父进程尚未实测。
    [string[]]$RootNames = @('claude.exe', 'codex.exe', 'agy.exe'),
    [int]$KeepDays = 14,
    # 只打印将要做的调整，不改任何进程，也不占用单实例锁；配合 -Once 用于检查。
    [switch]$DryRun,
    [switch]$Once
)

$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'agent-governor'
$logDir = Join-Path $root 'logs'
$perfDir = Join-Path $root 'perf'
New-Item -ItemType Directory -Force -Path $logDir, $perfDir | Out-Null

if (-not $DryRun) {
    # 登录触发和手动启动可能叠加；两个实例会互相覆盖亲和性的原值记录。
    $mutex = [Threading.Mutex]::new($false, 'Local\agent-governor-singleton')
    # 计划任务重启时旧实例可能还没退完，等它一会儿；旧实例被强杀时锁处于遗弃状态，WaitOne 抛异常但锁已归本进程。
    $owned = $false
    try { $owned = $mutex.WaitOne([TimeSpan]::FromSeconds(10)) } catch [Threading.AbandonedMutexException] { $owned = $true }
    if (-not $owned) { exit 0 }
    # 计划任务默认以 BelowNormal 启动；看门狗要在代理占满 CPU 时仍能按时动作，它自身每轮只花几十毫秒。
    (Get-Process -Id $PID).PriorityClass = 'Normal'
}

Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

public static class AgentGov {
    public sealed class Proc { public int Pid; public int Ppid; public string Name; }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct PROCESSENTRY32W {
        public uint dwSize; public uint cntUsage; public uint th32ProcessID; public IntPtr th32DefaultHeapID;
        public uint th32ModuleID; public uint cntThreads; public uint th32ParentProcessID; public int pcPriClassBase;
        public uint dwFlags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)] public string szExeFile;
    }

    [DllImport("kernel32.dll", SetLastError = true)] static extern IntPtr CreateToolhelp32Snapshot(uint flags, uint pid);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern bool Process32FirstW(IntPtr snap, ref PROCESSENTRY32W e);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern bool Process32NextW(IntPtr snap, ref PROCESSENTRY32W e);
    [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll")] static extern bool GetProcessTimes(IntPtr h, out long creation, out long exit, out long kernel, out long user);
    [DllImport("kernel32.dll")] static extern uint GetPriorityClass(IntPtr h);
    [DllImport("kernel32.dll")] static extern bool SetPriorityClass(IntPtr h, uint cls);
    [DllImport("kernel32.dll")] static extern bool GetProcessAffinityMask(IntPtr h, out UIntPtr proc, out UIntPtr sys);
    [DllImport("kernel32.dll")] static extern bool SetProcessAffinityMask(IntPtr h, UIntPtr mask);

    const uint TH32CS_SNAPPROCESS = 0x2;
    const uint PROCESS_SET_INFORMATION = 0x0200;
    const uint PROCESS_QUERY_LIMITED_INFORMATION = 0x1000;

    // 用 Toolhelp 而不是 WMI：不新建进程、不经过 WmiPrvSE，每轮开销在毫秒级。
    public static List<Proc> Snapshot() {
        var list = new List<Proc>(1024);
        IntPtr snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        if (snap == new IntPtr(-1)) throw new InvalidOperationException("CreateToolhelp32Snapshot failed: " + Marshal.GetLastWin32Error());
        try {
            var e = new PROCESSENTRY32W();
            e.dwSize = (uint)Marshal.SizeOf(typeof(PROCESSENTRY32W));
            for (bool ok = Process32FirstW(snap, ref e); ok; ok = Process32NextW(snap, ref e))
                list.Add(new Proc { Pid = (int)e.th32ProcessID, Ppid = (int)e.th32ParentProcessID, Name = e.szExeFile });
        } finally { CloseHandle(snap); }
        return list;
    }

    // 进程创建时间（FILETIME，UTC），与 PID 一起唯一标识进程；进程已退出或无权访问时返回 0。
    public static long StartTime(int pid) {
        IntPtr h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
        if (h == IntPtr.Zero) return 0;
        try { long c, x, k, u; return GetProcessTimes(h, out c, out x, out k, out u) ? c : 0; } finally { CloseHandle(h); }
    }

    // 优先级类常量；取不到时返回 0。
    public static uint GetPriority(int pid) {
        IntPtr h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
        if (h == IntPtr.Zero) return 0;
        try { return GetPriorityClass(h); } finally { CloseHandle(h); }
    }

    public static bool SetPriority(int pid, uint cls) {
        IntPtr h = OpenProcess(PROCESS_SET_INFORMATION, false, pid);
        if (h == IntPtr.Zero) return false;
        try { return SetPriorityClass(h, cls); } finally { CloseHandle(h); }
    }

    // 进程亲和性掩码；取不到时返回 0。
    public static long GetAffinity(int pid) {
        IntPtr h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
        if (h == IntPtr.Zero) return 0;
        try { UIntPtr p, s; return GetProcessAffinityMask(h, out p, out s) ? (long)p.ToUInt64() : 0; } finally { CloseHandle(h); }
    }

    public static bool SetAffinity(int pid, long mask) {
        IntPtr h = OpenProcess(PROCESS_SET_INFORMATION, false, pid);
        if (h == IntPtr.Zero) return false;
        try { return SetProcessAffinityMask(h, new UIntPtr((ulong)mask)); } finally { CloseHandle(h); }
    }

    // 优先级类从低到高的序号，便于比较；未知或取不到时为 0。
    public static int Rank(uint cls) {
        switch (cls) {
            case 0x40: return 1;    // Idle
            case 0x4000: return 2;  // BelowNormal
            case 0x20: return 3;    // Normal
            case 0x8000: return 4;  // AboveNormal
            case 0x80: return 5;    // High
            case 0x100: return 6;   // Realtime
            default: return 0;
        }
    }
}
"@

$BelowNormal = [uint32]0x4000
$rankBelow = [AgentGov]::Rank($BelowNormal)
# 进程亲和性掩码只覆盖一个处理器组，最多 64 位。逻辑处理器满 64 个时 1L -shl 64 按位移量取模得 1，
# 63 个时减 1 溢出成浮点数，所以按 uint64 计算并单独处理 ≥64。
$cpuCount = [Environment]::ProcessorCount
$allMask = if ($cpuCount -ge 64) { -1L } else { [long](([uint64]1 -shl $cpuCount) - 1) }
$rootSet = [Collections.Generic.HashSet[string]]::new([string[]]$RootNames, [StringComparer]::OrdinalIgnoreCase)

$startOf = @{}                                              # pid -> 创建时间；只为新出现的 pid 查询
$prevPids = [Collections.Generic.HashSet[int]]::new()
$seen = [Collections.Generic.HashSet[string]]::new()        # 已检查过优先级的进程（"pid:创建时间"）
$affOrig = @{}                                              # 隔离期间纳入管理的进程（"pid:创建时间"）-> 隔离前的掩码
$isolationSince = 0L                                        # 本轮隔离开始时刻（FILETIME）
$lastPerfMask = 0L
$lastError = ''
$lastErrorAt = [datetime]::MinValue
$lastPrune = Get-Date

function Write-GovLog([string]$Message) {
    $line = '{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    if ($DryRun) { Write-Host $line; return }
    Add-Content -LiteralPath (Join-Path $logDir ('governor-{0:yyyy-MM-dd}.log' -f (Get-Date))) -Value $line -Encoding utf8
}

function Get-ProcKey([int]$Id) { "${Id}:$($startOf[$Id])" }

# 返回自上而下（广度优先）的顺序与父进程表（根的父进程记为 -1），让父进程总是先于子进程处理。
function Get-Subtree([int[]]$RootPids, [hashtable]$Children) {
    $order = [Collections.Generic.List[int]]::new()
    $parentOf = @{}
    $queue = [Collections.Generic.Queue[int]]::new()
    foreach ($r in $RootPids) {
        if (-not $parentOf.ContainsKey($r)) { $parentOf[$r] = -1; $order.Add($r); $queue.Enqueue($r) }
    }
    while ($queue.Count -gt 0) {
        $x = $queue.Dequeue()
        $kids = $Children[$x]
        if ($null -eq $kids) { continue }
        foreach ($c in $kids) {
            # PID 会被复用：父 PID 可能指向后来的同号进程，子进程必须晚于父进程创建才算它的子孙。
            if ($c -ne $x -and -not $parentOf.ContainsKey($c) -and $startOf[$c] -gt 0 -and $startOf[$c] -ge $startOf[$x]) {
                $parentOf[$c] = $x; $order.Add($c); $queue.Enqueue($c)
            }
        }
    }
    [pscustomobject]@{ Order = $order; ParentOf = $parentOf }
}

function Invoke-Cycle {
    $snap = [AgentGov]::Snapshot()
    $alive = [Collections.Generic.HashSet[int]]::new()
    $nameOf = @{}
    $children = @{}
    foreach ($p in $snap) {
        [void]$alive.Add($p.Pid)
        $nameOf[$p.Pid] = $p.Name
        if (-not $script:prevPids.Contains($p.Pid)) { $startOf[$p.Pid] = [AgentGov]::StartTime($p.Pid) }
        $list = $children[$p.Ppid]
        if ($null -eq $list) { $list = [Collections.Generic.List[int]]::new(); $children[$p.Ppid] = $list }
        $list.Add($p.Pid)
    }
    foreach ($id in @($startOf.Keys)) { if (-not $alive.Contains($id)) { $startOf.Remove($id) } }
    $script:prevPids = $alive

    $roots = @(foreach ($p in $snap) { if ($rootSet.Contains($p.Name)) { $p.Pid } })
    $tree = Get-Subtree $roots $children

    # 先读优先级、后读 perfrun 登记：perfrun 先登记再提权，这个顺序保证不会把刚提权的 perfrun 当成逃逸进程降回去。
    $fresh = [Collections.Generic.List[int]]::new()
    $prioOf = @{}
    foreach ($id in $tree.Order) {
        if ($seen.Add((Get-ProcKey $id))) { $fresh.Add($id); $prioOf[$id] = [AgentGov]::GetPriority($id) }
    }

    $markers = @()
    foreach ($f in Get-ChildItem -LiteralPath $perfDir -Filter '*.json' -File) {
        try { $m = Get-Content -LiteralPath $f.FullName -Raw | ConvertFrom-Json } catch { continue }  # perfrun 可能正在写入
        $mpid = [int]$m.pid
        # perfrun 用 .NET 的 StartTime 换算创建时间，与 GetProcessTimes 可能有舍入差异，允许 1 秒误差。
        if ($alive.Contains($mpid) -and [math]::Abs([long]$startOf[$mpid] - [long]$m.start) -lt 10000000) { $markers += $m; continue }
        # perfrun 可能在本轮快照之后才启动；只清理明显过期的登记（perfrun 被强杀时留下）。
        if (((Get-Date) - $f.LastWriteTime).TotalSeconds -gt 15) {
            Remove-Item -LiteralPath $f.FullName, ([IO.Path]::ChangeExtension($f.FullName, '.ack')) -ErrorAction SilentlyContinue
        }
    }
    # 所有 perfrun 的进程树都豁免降级；只有 -Isolate 的才要求把其他代理任务挪出测试核。
    $perfTree = Get-Subtree @($markers | ForEach-Object { [int]$_.pid }) $children
    $perfSet = $perfTree.ParentOf
    $isolating = @($markers | Where-Object { $_.isolate -eq $true })
    $perfMask = 0L
    foreach ($m in $isolating) { $perfMask = $perfMask -bor [long]$m.mask }
    $perfMask = $perfMask -band $allMask

    # 降优先级。
    $lowered = [Collections.Generic.HashSet[int]]::new()
    $loweredRoots = [Collections.Generic.List[string]]::new()
    $loweredKids = @{}
    foreach ($id in $fresh) {
        if ($perfSet.ContainsKey($id)) { continue }
        if ([AgentGov]::Rank($prioOf[$id]) -le $rankBelow) { continue }
        $parent = $tree.ParentOf[$id]
        if ($parent -ge 0 -and -not $lowered.Contains($parent)) {
            $pr = [AgentGov]::Rank([AgentGov]::GetPriority($parent))
            if ($pr -eq 0 -or $pr -gt $rankBelow) { continue }  # 父进程有意提权或已退出：尊重它
        }
        if ($DryRun -or [AgentGov]::SetPriority($id, $BelowNormal)) {
            [void]$lowered.Add($id)
            if ($parent -lt 0) { $loweredRoots.Add("$($nameOf[$id]) $id") }
            else { $loweredKids[$nameOf[$id]] = 1 + [int]$loweredKids[$nameOf[$id]] }
        }
    }
    $verb = if ($DryRun) { 'would demote' } else { 'demoted' }
    foreach ($r in $loweredRoots) { Write-GovLog "$verb root $r to BelowNormal" }
    if ($loweredKids.Count -gt 0) {
        $summary = ($loweredKids.GetEnumerator() | Sort-Object Value -Descending | ForEach-Object { "$($_.Key) x$($_.Value)" }) -join ', '
        Write-GovLog "$verb descendants to BelowNormal: $summary"
    }

    # perfrun 期间把其他代理任务挪出测试核；结束后恢复原掩码。
    if ($perfMask -ne 0 -or $affOrig.Count -gt 0) {
        if ($perfMask -ne 0 -and $script:lastPerfMask -eq 0) { $script:isolationSince = [DateTime]::UtcNow.ToFileTimeUtc() }
        $allowed = $allMask -band (-bnot $perfMask)
        $changed = 0
        foreach ($id in $tree.Order) {
            if ($perfSet.ContainsKey($id)) { continue }
            $key = Get-ProcKey $id
            $cur = [AgentGov]::GetAffinity($id)
            if ($cur -eq 0) { continue }
            if ($perfMask -ne 0) {
                if (-not $affOrig.ContainsKey($key)) {
                    # 隔离开始后才出生的进程继承的是已收窄的掩码，恢复时应回到父进程隔离前的掩码。
                    $parent = $tree.ParentOf[$id]
                    $pkey = if ($parent -ge 0) { Get-ProcKey $parent } else { '' }
                    $affOrig[$key] = if ($startOf[$id] -lt $script:isolationSince) { $cur }
                                     elseif ($affOrig.ContainsKey($pkey)) { $affOrig[$pkey] }
                                     else { ($cur -bor $perfMask) -band $allMask }
                }
                $want = $affOrig[$key] -band (-bnot $perfMask)
                if ($want -eq 0) { $want = $allowed }
            } else {
                if (-not $affOrig.ContainsKey($key)) { continue }
                $want = $affOrig[$key]
            }
            if ($want -ne 0 -and $cur -ne $want -and ($DryRun -or [AgentGov]::SetAffinity($id, $want))) { $changed++ }
        }
        if ($perfMask -ne $script:lastPerfMask) {
            if ($perfMask -ne 0) {
                $who = ($isolating | ForEach-Object { $c = ([string]$_.command) -replace '\s+', ' '; if ($c.Length -gt 120) { $c = $c.Substring(0, 120) + '...' }; "perfrun $($_.pid) [$c]" }) -join '; '
                Write-GovLog ("isolation on: perf cores 0x{0:X}, moved {1} agent processes to 0x{2:X}; {3}" -f $perfMask, $changed, $allowed, $who)
            } else {
                Write-GovLog "isolation off: restored $changed agent processes"
            }
        } elseif ($changed -gt 0 -and $perfMask -ne 0) {
            Write-GovLog "isolation: moved $changed more agent processes"
        }
        if ($perfMask -eq 0) { $affOrig.Clear() }
    }
    $script:lastPerfMask = $perfMask

    if (-not $DryRun) {
        foreach ($m in $isolating) {
            $ack = Join-Path $perfDir "$($m.pid).ack"
            if (-not (Test-Path -LiteralPath $ack)) { Set-Content -LiteralPath $ack -Value (Get-Date -Format s) }
        }
    }

    if (((Get-Date) - $script:lastPrune).TotalHours -ge 1) {
        $script:lastPrune = Get-Date
        $aliveKeys = [Collections.Generic.HashSet[string]]::new()
        foreach ($id in $alive) { [void]$aliveKeys.Add((Get-ProcKey $id)) }
        $seen.IntersectWith($aliveKeys)
        # 写确认文件那一刻 perfrun 可能刚退出、已删过登记和确认文件：没有登记的确认文件清掉
        Get-ChildItem -LiteralPath $perfDir -Filter '*.ack' -File |
            Where-Object { -not (Test-Path -LiteralPath ([IO.Path]::ChangeExtension($_.FullName, '.json'))) } |
            Remove-Item -ErrorAction SilentlyContinue
        Get-ChildItem -LiteralPath $logDir -Filter 'governor-*.log' -File |
            Where-Object LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) |
            Remove-Item -ErrorAction SilentlyContinue
    }
}

Write-GovLog ("start pid {0}: roots={1} interval={2}s cpus={3}{4}" -f $PID, ($RootNames -join ','), $IntervalSec, [Environment]::ProcessorCount, $(if ($DryRun) { ' (dry run)' } else { '' }))
while ($true) {
    try { Invoke-Cycle }
    catch {
        $msg = "$($_.Exception.Message) @ line $($_.InvocationInfo.ScriptLineNumber)"
        if ($msg -ne $lastError -or ((Get-Date) - $lastErrorAt).TotalMinutes -ge 10) {
            Write-GovLog "error: $msg"
            $lastError = $msg
            $lastErrorAt = Get-Date
        }
    }
    if ($Once) { break }
    Start-Sleep -Milliseconds ([int]($IntervalSec * 1000))
}
