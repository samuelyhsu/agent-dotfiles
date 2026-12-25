# Windows PowerShell 5.1 provides both UI Automation and the WinRT toast API.
[CmdletBinding()]
param([switch]$Install, [switch]$DryRun)

$ErrorActionPreference = 'Stop'
$taskName = 'codex-question-notify'
$appId = 'Codex.QuestionNotify'
$delayMs = 5000

function Install-QuestionNotifier {
    $exe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $PSCommandPath + '"'
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute $exe -Argument $arguments
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    $old = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($old -and ($old.Actions.Execute -ne $exe -or $old.Actions.Arguments -ne $arguments)) {
        throw "Existing task $taskName uses a different command."
    }
    if ($old -and $old.State -eq 'Running') {
        Stop-ScheduledTask -TaskName $taskName
        $limit = [datetime]::UtcNow.AddSeconds(10)
        while ((Get-ScheduledTask -TaskName $taskName).State -eq 'Running') {
            if ([datetime]::UtcNow -gt $limit) { throw "Timed out stopping $taskName." }
            Start-Sleep -Milliseconds 200
        }
    }
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Notify about unanswered VS Code Codex questions after five seconds.' -Force | Out-Null
    $key = "HKCU:\Software\Classes\AppUserModelId\$appId"
    New-Item -Path $key -Force | Out-Null
    New-ItemProperty -Path $key -Name DisplayName -Value 'Codex' -PropertyType String -Force | Out-Null
    Start-ScheduledTask -TaskName $taskName
}

function Initialize-QuestionUI {
    Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class CodexWindow {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
}
'@
}

function Get-ForegroundCodeWindow {
    $hwnd = [CodexWindow]::GetForegroundWindow()
    $owner = [uint32]0
    if (![CodexWindow]::GetWindowThreadProcessId($hwnd, [ref]$owner)) { return }
    $process = Get-Process -Id $owner -ErrorAction SilentlyContinue
    if ($process.ProcessName -in 'Code','Code - Insiders') { return $hwnd }
}

function Test-QuestionVisible($Questions) {
    $hwnd = Get-ForegroundCodeWindow
    if (!$hwnd) { return $false }
    $ae = [System.Windows.Automation.AutomationElement]
    $scope = [System.Windows.Automation.TreeScope]::Descendants
    $isDoc = [System.Windows.Automation.PropertyCondition]::new($ae::ControlTypeProperty, [System.Windows.Automation.ControlType]::Document)
    $window = $ae::FromHandle($hwnd)
    # Chromium may expose only the window frame on the first accessibility query.
    for ($attempt = 0; $attempt -lt 3; $attempt++) {
        $docs = $window.FindAll($scope, $isDoc)
        if ($docs.Count) { break }
        Start-Sleep -Milliseconds 250
    }
    $cache = [System.Windows.Automation.CacheRequest]::new()
    foreach ($property in $ae::NameProperty,$ae::ControlTypeProperty,$ae::IsOffscreenProperty,$ae::BoundingRectangleProperty) {
        $cache.Add($property)
    }
    foreach ($doc in $docs) {
        if ($doc.Current.Name -notmatch 'Codex' -or $doc.Current.IsOffscreen) { continue }
        $token = $cache.Activate()
        try { $elements = $doc.FindAll($scope, [System.Windows.Automation.Condition]::TrueCondition) }
        finally { $token.Dispose() }
        $labels = [Collections.Generic.List[string]]::new()
        $choices = [Collections.Generic.List[string]]::new()
        foreach ($element in $elements) {
            $item = $element.Cached
            $box = $item.BoundingRectangle
            if ($item.IsOffscreen -or $box.Width -le 0 -or $box.Height -le 0 -or !$item.Name) { continue }
            $label = $item.Name -replace '\s+', ''
            $labels.Add($label)
            if ($item.ControlType -eq [System.Windows.Automation.ControlType]::RadioButton) { $choices.Add($label) }
        }
        if ((Test-QuestionLabels $Questions $labels $choices) -and [CodexWindow]::GetForegroundWindow() -eq $hwnd) { return $true }
    }
    return $false
}

function Test-QuestionLabels($Questions, $Labels, $Choices) {
    $text = $Labels -join ''
    foreach ($q in $Questions) {
        $title = if ($q.title) { $q.title } else { $q.question }
        if (!$title -or !$text.Contains(($title -replace '\s+', ''))) { continue }
        if (!$q.options) { return $true }
        # History can repeat a question after submission, without a live radio control.
        foreach ($option in $q.options) {
            $name = if ($option -is [string]) { $option } else { $option.label }
            if (!$name) { continue }
            foreach ($choice in $Choices) {
                if ($choice.Contains(($name -replace '\s+', ''))) { return $true }
            }
        }
    }
    return $false
}

function Show-QuestionToast([string]$Project) {
    [void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
    [void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $name = [Security.SecurityElement]::Escape($Project)
    $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>$name</text><text>Codex needs your answer.</text></binding></visual></toast>")
    $toast = New-Object Windows.UI.Notifications.ToastNotification $xml
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
}

function Update-QuestionState($State, $Record, [long]$Now) {
    $p = $Record.payload
    if ($Record.type -eq 'session_meta') {
        $State.Vscode = $p.source -eq 'vscode' -and $p.originator -eq 'codex_vscode'
        $State.Project = [IO.Path]::GetFileName(([string]$p.cwd).TrimEnd('\','/'))
        return
    }
    if (!$State.Vscode) { return }
    if ($Record.type -eq 'event_msg') {
        if ($p.type -in 'task_complete','turn_aborted','task_started') { $State.Pending.Clear() }
        if ($p.type -eq 'user_message' -and $p.message -match '(?s)^<send_user_message_question_reply>\s*(\[.*\])\s*</send_user_message_question_reply>\s*$') {
            foreach ($reply in ($Matches[1] | ConvertFrom-Json)) {
                $key = $reply.questionItemId | ConvertFrom-Json
                if ($key[0] -eq 'request_user_input_async') { $State.Pending.Remove($key[1]) }
            }
        }
        return
    }
    if ($Record.type -ne 'response_item' -or !$p.call_id) { return }
    if ($p.type -eq 'function_call_output' -and $State.Pending.ContainsKey($p.call_id)) {
        # The async tool acknowledges delivery before the user answers.
        if ($State.Pending[$p.call_id].Async -and $p.output -match '^\s*\{' -and ($p.output | ConvertFrom-Json).accepted -eq $true) { return }
        $State.Pending.Remove($p.call_id)
    }
    if ($p.type -ne 'function_call' -or $p.name -notin 'request_user_input','request_user_input_async') { return }
    $request = $p.arguments | ConvertFrom-Json
    if (!$request.questions -or $State.Pending.ContainsKey($p.call_id)) { return }
    # Wait-Event and buffered writes can delay delivery of the original timestamp.
    $ageMs = 0L
    if ($Record.timestamp) {
        $sent = [datetimeoffset]::Parse($Record.timestamp, [Globalization.CultureInfo]::InvariantCulture)
        $ageMs = [Math]::Max(0L, [long]([datetimeoffset]::UtcNow - $sent).TotalMilliseconds)
    }
    $State.Pending[$p.call_id] = @{
        Async = $p.name -eq 'request_user_input_async'
        Questions = $request.questions
        Due = $Now + $delayMs - $ageMs
    }
}

function New-QuestionState([long]$Offset = 0) {
    return @{ Offset = $Offset; Vscode = $null; Pending = @{}; Project = '' }
}

function Read-QuestionLog($State, [string]$Path, $Clock) {
    $file = [IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite,Delete')
    try {
        if ($file.Length -lt $State.Offset) {
            $State.Pending.Clear()
            $State.Offset = 0
            $State.Vscode = $null
        }
        if ($file.Length -eq $State.Offset) { return }
        if ($null -eq $State.Vscode -and $State.Offset -gt 0) {
            # A resumed chat can append to an old rollout. Only its header is needed.
            $reader = [IO.StreamReader]::new($file, [Text.Encoding]::UTF8, $true, 4096, $true)
            try { $header = $reader.ReadLine() } finally { $reader.Dispose() }
            Update-QuestionState $State ($header | ConvertFrom-Json) $Clock.ElapsedMilliseconds
        }
        $file.Position = $State.Offset
        $count = $file.Length - $State.Offset
        $bytes = [byte[]]::new($count)
        $read = $file.Read($bytes, 0, $count)
    } finally {
        $file.Dispose()
    }
    # A filesystem event may split a multibyte character or a JSON line.
    $end = [Array]::LastIndexOf($bytes, [byte]10, $read - 1) + 1
    if (!$end) { return }
    $State.Offset += $end
    foreach ($line in [Text.Encoding]::UTF8.GetString($bytes, 0, $end).Split([char]10)) {
        if ($line -notmatch '"(session_meta|request_user_input(_async)?|task_started|turn_aborted|task_complete)"|<send_user_message_question_reply>' -and
            (!$State.Pending.Count -or !$line.Contains('"function_call_output"'))) { continue }
        try { Update-QuestionState $State ($line | ConvertFrom-Json) $Clock.ElapsedMilliseconds }
        catch [ArgumentException], [InvalidOperationException] { Write-Warning 'Invalid Codex question record.' }
    }
}

function Invoke-QuestionCheck($State, [long]$Now, [scriptblock]$Refresh) {
    foreach ($id in @($State.Pending.Keys)) {
        $item = $State.Pending[$id]
        if (!$item -or $item.Due -gt $Now) { continue }
        try { $visible = Test-QuestionVisible $item.Questions }
        catch [System.Windows.Automation.ElementNotAvailableException], [Runtime.InteropServices.COMException] {
            $visible = $false
        }
        # A reply can arrive while Chromium is constructing its accessibility tree.
        & $Refresh
        if (!$State.Pending.ContainsKey($id)) { continue }
        $State.Pending.Remove($id)
        if ($DryRun) {
            Write-Output "elapsed_ms=$($Now - $item.Due + $delayMs) visible=$visible notify=$(!$visible)"
        } elseif (!$visible) {
            Show-QuestionToast $State.Project
        }
    }
}

function Watch-CodexQuestions([string]$Sessions) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $states = @{}
    $active = @{}
    $watcher = [IO.FileSystemWatcher]::new($Sessions, 'rollout-*.jsonl')
    $watcher.IncludeSubdirectories = $true
    $watcher.NotifyFilter = 'FileName,LastWrite,Size'
    $watcher.InternalBufferSize = 65536
    $events = 'Created','Changed','Deleted','Renamed','Error'
    try {
        foreach ($name in $events) {
            Register-ObjectEvent $watcher $name -SourceIdentifier "codex.$name"
        }
        $watcher.EnableRaisingEvents = $true
        foreach ($file in Get-ChildItem -LiteralPath $Sessions -Recurse -File -Filter 'rollout-*.jsonl') {
            $states[$file.FullName] = New-QuestionState $file.Length
        }
        if ($DryRun) { Write-Output 'ready' }
        while ($true) {
            $paths = @{}
            foreach ($evt in Get-Event) {
                if ($evt.SourceIdentifier -notlike 'codex.*') { continue }
                Remove-Event -EventIdentifier $evt.EventIdentifier
                if ($evt.SourceIdentifier -eq 'codex.Error') {
                    foreach ($file in Get-ChildItem -LiteralPath $Sessions -Recurse -File -Filter 'rollout-*.jsonl') {
                        $paths[$file.FullName] = $true
                    }
                } else {
                    $paths[$evt.SourceEventArgs.FullPath] = $true
                }
            }
            foreach ($path in $active.Keys) { $paths[$path] = $true }
            foreach ($path in $paths.Keys) {
                if (!$states.ContainsKey($path)) { $states[$path] = New-QuestionState }
                $state = $states[$path]
                try {
                    Read-QuestionLog $state $path $clock
                    if ($state.Pending.Count -and !$active.ContainsKey($path)) {
                        # Start Chromium accessibility during the grace period, without caching visibility.
                        $hwnd = Get-ForegroundCodeWindow
                        if ($hwnd) {
                            try {
                                $window = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
                                [void]$window.FindFirst([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
                            }
                            catch [System.Windows.Automation.ElementNotAvailableException], [Runtime.InteropServices.COMException] {}
                        }
                    }
                    Invoke-QuestionCheck $state $clock.ElapsedMilliseconds { Read-QuestionLog $state $path $clock }
                } catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] {
                    $states.Remove($path)
                    $active.Remove($path)
                    continue
                } catch [IO.IOException] {
                    $active[$path] = $true
                    continue
                }
                if ($state.Pending.Count) { $active[$path] = $true } else { $active.Remove($path) }
            }
            if ($active.Count) {
                Start-Sleep -Milliseconds 100
            } else {
                Wait-Event | Out-Null
            }
        }
    } finally {
        $watcher.Dispose()
        foreach ($name in $events) { Unregister-Event -SourceIdentifier "codex.$name" }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    if ($Install) { Install-QuestionNotifier; return }
    Initialize-QuestionUI
    $homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
    $sessions = Join-Path $homeDir 'sessions'
    while (!(Test-Path -LiteralPath $sessions -PathType Container)) { Start-Sleep -Seconds 10 }
    Watch-CodexQuestions $sessions
}
