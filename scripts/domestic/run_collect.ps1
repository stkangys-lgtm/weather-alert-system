# 사내 PC(Windows)에서 한 번 수집하고 공개 화면(docs/)을 올린다. run_collect.sh의 Windows판.
# 작업 스케줄러가 부른다(등록: install_task.ps1). 안내서: design/ops/domestic-server.md 「사내 PC」 절.
#
# 작업 폴더(BASE)는 개발용 저장소와 따로 둔다: BASE\repo(수집 전용 사본, 매번 원격 최신본으로 맞춤),
# BASE\venv(파이썬 환경), BASE\logs(날짜별 기록). config.py·credentials\는 BASE\repo에 직접 둔다(git 밖).
param([string]$Base = (Split-Path -Parent (Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSCommandPath)))))

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
# TZ는 넣지 않는다: Windows에서는 "Asia/Seoul" 형식을 읽지 못해 git·파이썬 시각이 UTC가 된다(PC가 한국시각이면 충분).
$env:NOTIFICATION_MODE = "shadow"            # 실제 발송 금지(사용자 승인 전까지)
if (-not $env:COLLECTION_MODE) { $env:COLLECTION_MODE = "auto" }

$repo = Join-Path $Base "repo"
$py = Join-Path $Base "venv\Scripts\python.exe"
$logDir = Join-Path $Base "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir ((Get-Date -Format "yyyy-MM-dd") + ".log")

function Write-Log([string]$text) { Add-Content -Path $log -Value $text -Encoding UTF8 }
function Invoke-Logged([string]$exe, [string[]]$argList) {
    & $exe @argList 2>&1 | ForEach-Object { Write-Log ("  " + $_) }
    return $LASTEXITCODE
}

# 앞선 실행이 아직 돌고 있으면 건너뛴다.
$lockPath = Join-Path $Base "collect.lock"
try { $lock = [IO.File]::Open($lockPath, "OpenOrCreate", "ReadWrite", "None") }
catch { Write-Log "$(Get-Date -Format 'HH:mm:ss') [국내 수집] 앞선 실행이 진행 중이라 건너뜀"; exit 0 }

try {
    Write-Log "=== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 수집 시작 ($env:COLLECTION_MODE)"
    Set-Location $repo
    # 수집 전용 사본은 손으로 고치지 않는다: 늘 원격 최신본으로 맞춘다(config.py·credentials\는 git 밖이라 남는다).
    if ((Invoke-Logged git @("fetch", "-q", "origin", "main")) -ne 0) { Write-Log "[국내 수집] 원격 받기 실패"; exit 1 }
    Invoke-Logged git @("reset", "-q", "--hard", "origin/main") | Out-Null
    Invoke-Logged git @("clean", "-fdq", "--", "docs") | Out-Null

    # 필요한 패키지 목록이 바뀌었을 때만 다시 설치한다.
    $reqHash = (Get-FileHash requirements.txt).Hash
    $hashFile = Join-Path $Base "requirements.sha"
    if (-not (Test-Path $hashFile) -or (Get-Content $hashFile) -ne $reqHash) {
        Invoke-Logged $py @("-m", "pip", "install", "-q", "-r", "requirements.txt") | Out-Null
        Set-Content $hashFile $reqHash
    }

    $code = Invoke-Logged $py @("-m", "src.main")
    if ($code -ne 0) { Write-Log "[국내 수집] 수집 프로그램 오류(종료 코드 $code)"; exit 1 }

    Invoke-Logged git @("add", "--all", "--", "docs") | Out-Null
    & git diff --cached --quiet
    if ($LASTEXITCODE -eq 0) { Write-Log "[국내 수집] 바뀐 화면 자료 없음"; exit 0 }
    Invoke-Logged git @("-c", "user.name=weather-collector-kr", "-c", "user.email=weather-collector-kr@users.noreply.github.com",
        "commit", "-q", "-m", "대시보드 자동 갱신(사내 PC) [skip ci]") | Out-Null
    foreach ($attempt in 1..3) {
        if ((Invoke-Logged git @("pull", "-q", "--rebase", "origin", "main")) -eq 0 -and
            (Invoke-Logged git @("push", "-q", "origin", "HEAD:main")) -eq 0) {
            Write-Log "[국내 수집] 공개 화면 올림"
            exit 0
        }
        Start-Sleep -Seconds (5 * $attempt)
    }
    Write-Log "[국내 수집] 올리기 실패"
    exit 1
}
finally {
    Write-Log "=== $(Get-Date -Format 'HH:mm:ss') 끝"
    $lock.Close()
}
