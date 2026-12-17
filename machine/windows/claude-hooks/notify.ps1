# Claude Code Notification hook：仅当本会话所在的 VS Code 窗口不在前台时，发一条 Windows Toast 通知。
# 依赖 VS Code 设置 window.title = "${rootName}"，即窗口标题等于工作区目录名，借此从多个 VS Code 窗口中定位本会话的窗口。
# 本文件须保存为 UTF-8 with BOM：Windows PowerShell 5.1 会把无 BOM 文件按 GBK 读取，中文注释会吞掉换行导致语法错误。
param([switch]$DryRun)

$msg = 'Claude Code needs your attention'
$project = $null
try {
    # Claude Code 写入的是 UTF-8；[Console]::In 按系统代码页（中文 Windows 为 GBK）解码，中文目录名会变乱码、找不到窗口
    $stdin = [IO.StreamReader]::new([Console]::OpenStandardInput(), [Text.UTF8Encoding]::new($false))
    $data = $stdin.ReadToEnd() | ConvertFrom-Json
    if ($data.message) { $msg = $data.message }
    if ($data.cwd) { $project = Split-Path -Leaf $data.cwd }
} catch {}

Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public static class ClaudeNotifyWin {
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc cb, IntPtr l);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();

    public static string Title(IntPtr h) { var sb = new StringBuilder(512); GetWindowText(h, sb, 512); return sb.ToString(); }
    public static uint Pid(IntPtr h) { uint p; GetWindowThreadProcessId(h, out p); return p; }

    // 优先精确匹配标题；找不到再退回子串匹配，兼容标题里带额外内容的情况
    public static IntPtr FindByTitle(uint[] pids, string name) {
        IntPtr exact = IntPtr.Zero, loose = IntPtr.Zero;
        EnumWindows(delegate(IntPtr h, IntPtr l) {
            if (!IsWindowVisible(h) || Array.IndexOf(pids, Pid(h)) < 0) return true;
            string t = Title(h);
            if (t == name) { exact = h; return false; }
            if (loose == IntPtr.Zero && t.Contains(name)) loose = h;
            return true;
        }, IntPtr.Zero);
        return exact != IntPtr.Zero ? exact : loose;
    }
}
"@

$codePids = [uint32[]]@(Get-Process Code -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$fg = [ClaudeNotifyWin]::GetForegroundWindow()
$target = [IntPtr]::Zero
if ($project -and $codePids.Count) { $target = [ClaudeNotifyWin]::FindByTitle($codePids, $project) }

if ($target -ne [IntPtr]::Zero) {
    $focused = ($fg -eq $target)
} else {
    # 定位不到具体窗口时退化为：前台是任意 VS Code 窗口即视为已关注
    $focused = $codePids -contains [ClaudeNotifyWin]::Pid($fg)
}

if ($DryRun) {
    "project=$project target=$target foreground=$fg [$([ClaudeNotifyWin]::Title($fg))] focused=$focused"
    return
}
if ($focused) { return }

# Windows Toast 会留在通知中心。非打包应用发 Toast 需要一个已注册的 AppUserModelID，
# 在 HKCU\Software\Classes\AppUserModelId 下登记后通知来源才会显示为 "Claude Code"。
# WinRT 类型加载语法只在 Windows PowerShell 5.1 可用，所以 hook 必须用 powershell.exe 而非 pwsh 调用本脚本。
$aumid = 'ClaudeCode.Notify'
$regKey = "HKCU:\Software\Classes\AppUserModelId\$aumid"
if (-not (Test-Path $regKey)) {
    New-Item -Path $regKey -Force | Out-Null
    New-ItemProperty -Path $regKey -Name DisplayName -Value 'Claude Code' -PropertyType String -Force | Out-Null
}

$title = if ($project) { $project } else { 'Claude Code' }
$esc = { param($s) [Security.SecurityElement]::Escape($s) }
$xml = "<toast><visual><binding template=`"ToastGeneric`"><text>$(& $esc $title)</text><text>$(& $esc $msg)</text></binding></visual></toast>"

[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$doc.LoadXml($xml)
$toast = New-Object Windows.UI.Notifications.ToastNotification $doc
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($aumid).Show($toast)
