# 사내 PC 작업 스케줄러에 국내 수집 예약을 등록한다(현재 사용자, 로그인 중일 때만 — 비밀번호를 저장하지 않음).
# 한국시각 04:17(하루 첫 수집) + 04:41부터 17:41까지 매시. GitHub 수집(:47)보다 먼저 올려 GitHub 쪽은 건너뛰게 하고,
# PC가 꺼져 있거나 잠자기면 GitHub 수집이 대신한다. 다시 등록해도 됨(같은 이름을 덮어씀).
param([string]$Base = "$env:USERPROFILE\Projects\weather-collector")

$script = Join-Path $Base "repo\scripts\domestic\run_collect.ps1"
if (-not (Test-Path $script)) { throw "수집 스크립트가 없습니다: $script" }

# conhost --headless: 매시 검은 창이 깜박이지 않게 숨겨서 실행한다.
$action = New-ScheduledTaskAction -Execute "conhost.exe" `
    -Argument "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$script`" -Base `"$Base`""
$first = New-ScheduledTaskTrigger -Daily -At "04:17"
$hourly = New-ScheduledTaskTrigger -Daily -At "04:41"
$hourly.Repetition = (New-ScheduledTaskTrigger -Once -At "04:41" -RepetitionInterval (New-TimeSpan -Hours 1) -RepetitionDuration (New-TimeSpan -Hours 13 -Minutes 1)).Repetition
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 15) -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName "WeatherCollector" -Description "기상안전 관제 국내 수집(weather-alert-system)" `
    -Action $action -Trigger @($first, $hourly) -Settings $settings -Principal $principal -Force | Out-Null
Get-ScheduledTask -TaskName "WeatherCollector" | Get-ScheduledTaskInfo | Select-Object NextRunTime
