param([string]$LogPath)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\machine\windows\codex-question-notify.ps1')

function Assert-Equal($Expected, $Actual, $Label) {
    if ($Expected -ne $Actual) { throw "$Label expected $Expected, got $Actual" }
}
function Push-Record([string]$Type, $Payload) {
    Update-QuestionState $state @{type=$Type; payload=$Payload} 100
}
function Add-Question([string]$Id, [string]$Name = 'request_user_input_async') {
    Push-Record response_item @{type='function_call'; name=$Name; call_id=$Id; arguments='{"questions":[{"title":"Save?","options":["Yes","No"]}]}'}
}
function Test-QuestionVisible($Questions) { return $script:visible }
function Show-QuestionToast($Project) { $script:notifications.Add($Project) }

$state = New-QuestionState
$notifications = [Collections.Generic.List[string]]::new()
$visible = $false
Push-Record session_meta @{source='cli'; originator='codex_cli_rs'; cwd='C:\cli'}
Add-Question cli
Assert-Equal 0 $state.Pending.Count 'CLI ignored'
Push-Record session_meta @{source='vscode'; originator='codex_vscode'; cwd='C:\work\sample'}
Add-Question a
Push-Record response_item @{type='function_call_output'; call_id='a'; output='{"accepted":true}'}
Invoke-QuestionCheck $state 5099 {}
Assert-Equal 0 $notifications.Count 'delay'
Assert-Equal 1 $state.Pending.Count 'async acknowledgement'
$q = $state.Pending.a.Questions
Assert-Equal $true (Test-QuestionLabels $q @('Save?') @('1. Yes')) 'visible control'
Assert-Equal $false (Test-QuestionLabels $q @('Save?') @()) 'history'
Assert-Equal $false (Test-QuestionLabels $q @('Another question?') @('Yes')) 'same window different chat'
Assert-Equal $true (Test-QuestionLabels @(@{title='Text input'}) @('Text','input') @()) 'free text'
Assert-Equal $true (Test-QuestionLabels @(@{question='Pick';options=@(@{label='A'})}) @('Pick') @('A')) 'plan picker'
Invoke-QuestionCheck $state 5100 {}
Invoke-QuestionCheck $state 9200 {}
Assert-Equal 1 $notifications.Count 'notify once'
Assert-Equal sample $notifications[0] 'project name'
$visible = $true
Add-Question b
Invoke-QuestionCheck $state 5100 {}
$visible = $false
Invoke-QuestionCheck $state 6100 {}
Assert-Equal 1 $notifications.Count 'visible at deadline'

Add-Question c
Add-Question d
Push-Record event_msg @{type='user_message'; message='<send_user_message_question_reply>[{"questionItemId":"[\"request_user_input_async\",\"c\",0]"}]</send_user_message_question_reply>'}
Assert-Equal 1 $state.Pending.Count 'cancel only answered call'
Assert-Equal $true ($state.Pending.ContainsKey('d')) 'other call pending'
Push-Record event_msg @{type='turn_aborted'}
Assert-Equal 0 $state.Pending.Count 'aborted'
Add-Question e
Invoke-QuestionCheck $state 5100 { Push-Record event_msg @{type='task_complete'} }
Assert-Equal 1 $notifications.Count 'finished during UI check'
Add-Question f request_user_input
Push-Record response_item @{type='function_call_output';call_id='f';output='{"answers":{}}'}
Add-Question g
Push-Record response_item @{type='function_call_output';call_id='g';output='{"accepted":false}'}
Assert-Equal 0 $state.Pending.Count 'blocking answer or rejected call'

$header = '{"type":"session_meta","payload":{"source":"vscode","originator":"codex_vscode","cwd":"C:/project"}}'
$entry = '{"type":"response_item","timestamp":"2025-01-01T00:00:00Z","payload":{"type":"function_call","name":"request_user_input_async","call_id":"new","arguments":"{\"questions\":[{\"title\":\"Pick\"}]}"}}'
$lf = [char]10
$utf8 = [Text.UTF8Encoding]::new($false)
[IO.File]::WriteAllText($LogPath, $header + $lf + $entry.Replace('"new"', '"prior"') + $lf, $utf8)
$start = (Get-Item -LiteralPath $LogPath).Length
$state = New-QuestionState $start
$clock = [Diagnostics.Stopwatch]::StartNew()
[IO.File]::AppendAllText($LogPath, $entry.Substring(0, 50), $utf8)
Read-QuestionLog $state $LogPath $clock
Assert-Equal $start $state.Offset 'keep partial line'
Assert-Equal 0 $state.Pending.Count 'skip preexisting prompts'
[IO.File]::AppendAllText($LogPath, $entry.Substring(50) + $lf, $utf8)
Read-QuestionLog $state $LogPath $clock
Assert-Equal project $state.Project 'resumed session metadata'
Assert-Equal 1 $state.Pending.Count 'reassembled prompt'
Assert-Equal $true ($state.Pending.new.Due -lt $clock.ElapsedMilliseconds) 'buffered record uses event time'
[IO.File]::AppendAllText($LogPath, '{"type":"event_msg","payload":{"type":"task_complete"}}' + $lf, $utf8)
Read-QuestionLog $state $LogPath $clock
Assert-Equal 0 $state.Pending.Count 'end of resumed turn'
