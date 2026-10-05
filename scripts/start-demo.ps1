# Run from an ordinary Windows PowerShell session. No elevation required.
[CmdletBinding()]
param([switch]$ConsoleCredential, [switch]$Interactive)
. "$PSScriptRoot/demo-common.ps1"
$owned = @()
$mutex = [System.Threading.Mutex]::new($false, 'Local\TicketCopilotDemoTool')
$locked = $false
$failureHint = '請確認 Docker、資料庫密碼、套件與連接埠；工具未修復資料。'
try {
    Write-Host '展示啟動工具已開始；正在檢查 Docker。'
    $locked = $mutex.WaitOne(0)
    if (-not $locked) { Stop-DemoWithMessage '展示工具正在執行；請稍後再試。' }
    if (Test-Path $DemoStateFile) { Stop-DemoWithMessage '已有展示啟動紀錄；請先執行 stop-demo.ps1。' }
    $docker = Get-Command docker.exe -ErrorAction SilentlyContinue
    if (-not $docker) {
        $dockerPath = @(
            (Join-Path $env:ProgramFiles 'Docker/Docker/resources/bin/docker.exe'),
            (Join-Path $env:LOCALAPPDATA 'Programs/DockerDesktop/resources/bin/docker.exe')
        ) | Where-Object { Test-Path $_ } | Select-Object -First 1
        if (-not $dockerPath) { Stop-DemoWithMessage '找不到 Docker CLI；請確認 Docker Desktop 已安裝。' }
    } else { $dockerPath = $docker.Source }
    $failureHint = 'Docker Desktop 尚未就緒；請先開啟並等待引擎啟動，再重新執行。'
    & $dockerPath info --format '{{.ServerVersion}}' 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { Stop-DemoWithMessage 'Docker Desktop 尚未就緒；請先開啟並等待引擎啟動，再重新執行。' }
    $failureHint = 'Document DB 容器不存在或無法讀取；已停止，不會自動重建。'
    $running = & $dockerPath inspect --format '{{.State.Running}}' ticket-copilot-rag-phase5 2>$null
    if ($LASTEXITCODE -ne 0) { Stop-DemoWithMessage 'Document DB 容器不存在；已停止，不會自動重建。' }
    foreach ($port in 8000, 5173) {
        if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) { Stop-DemoWithMessage "連接埠 $port 已被占用；請先確認原有服務，不會自動停止其他程序。" }
    }
    $python = Join-Path $DemoRoot 'backend/.venv/Scripts/python.exe'
    $vite = Join-Path $DemoRoot 'node_modules/vite/bin/vite.js'
    $node = (Get-Command node.exe -ErrorAction Stop).Source
    if (-not (Test-Path $python) -or -not (Test-Path $vite)) { Stop-DemoWithMessage '缺少既有 Python 環境或前端套件；請於展示前完成安裝，工具不會現場安裝。' }
    if ($running -ne 'true') {
        & $dockerPath start ticket-copilot-rag-phase5 | Out-Null
        if ($LASTEXITCODE -ne 0) { Stop-DemoWithMessage '無法啟動既有資料庫容器；未重建或修改資料。' }
    }
    Write-Host '正在等待既有資料庫就緒。'
    $deadline = (Get-Date).AddSeconds(45)
    do {
        & $dockerPath exec ticket-copilot-rag-phase5 pg_isready -U rag_phase5 -d ticket_copilot_rag_phase5 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $deadline)
    if ($LASTEXITCODE -ne 0) { Stop-DemoWithMessage '資料庫尚未就緒；請稍後再執行。' }
    $failureHint = '請確認資料庫密碼、套件與既有 7／7／12／12 語料；未修復資料。'
    Write-Host '等待輸入 rag_phase5 資料庫密碼。'
    # ConsoleCredential remains accepted for compatibility; terminal input is now always used.
    $securePassword = $null
    try {
        $securePassword = Read-Host 'rag_phase5 資料庫密碼（不會保存）' -AsSecureString
        $credential = [System.Management.Automation.PSCredential]::new('rag_phase5', $securePassword)
    } finally { $securePassword = $null }
    if (-not $credential -or $credential.UserName -ne 'rag_phase5') { Stop-DemoWithMessage '請使用固定帳號 rag_phase5；已停止。' }
    $encoded = [uri]::EscapeDataString($credential.GetNetworkCredential().Password)
    $dbUrl = "postgresql+psycopg://rag_phase5:$encoded@127.0.0.1:5433/ticket_copilot_rag_phase5"
    Write-Host '正在唯讀檢查展示資料。'
    $previousUrl = $env:DATABASE_URL
    try {
        $env:DATABASE_URL = $dbUrl
        $readinessArgs = @()
        if ($Interactive) { $readinessArgs += '--corpus-only' }
        $beforeJson = & $python "$PSScriptRoot/demo-readiness.py" @readinessArgs
        if ($LASTEXITCODE -ne 0) { Stop-DemoWithMessage '唯讀資料檢查失敗；請確認密碼及 7 文件／7 啟用／12 章節／12 向量。未修復任何資料。' }
        $before = $beforeJson | ConvertFrom-Json
    } finally { $env:DATABASE_URL = $previousUrl }
    New-Item -ItemType Directory -Path $DemoState -Force | Out-Null
    Write-Host '正在啟動與查驗後端。'
    $pgOptions = '-c default_transaction_read_only=on'
    if ($Interactive) { $pgOptions = '-c default_transaction_read_only=off' }
    $backend = Start-DemoProcess $python '-m uvicorn main:app --host 127.0.0.1 --port 8000' (Join-Path $DemoRoot 'backend') @{
        DATABASE_URL = $dbUrl; RAG_MODE = 'document'; PGOPTIONS = $pgOptions; PYTHONUTF8 = '1'
        DEMO_OPERATION_LOG = (Join-Path $DemoState 'operations.jsonl')
    }
    $owned += $backend
    @{ processes = $owned; interactive = [bool]$Interactive; fingerprint = $before.fingerprint } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $DemoStateFile -Encoding UTF8
    $health = Wait-DemoHttp 'http://127.0.0.1:8000/health' $backend
    Assert-DemoOwnedPort $backend 8000
    if ($health.status -ne 'ok' -or $health.rag_mode -ne 'document') { Stop-DemoWithMessage '後端不是已就緒的文件模式；已停止。' }
    $tickets = @(Invoke-DemoJson 'http://127.0.0.1:8000/tickets')
    $refund = @($tickets | Where-Object {
        $_.subject -eq '重複扣款那筆說退款了，但錢還沒回來' -and $_.ai_suggested_reply -and
        $_.document_context -and $_.document_context.generation_id -and @($_.document_context.sources).Count -gt 0
    })
    if ($refund.Count -eq 0) { Stop-DemoWithMessage '找不到已有草稿與來源的退款展示案件；未生成或修改任何資料。' }
    Write-Host '正在啟動與查驗前端。'
    $frontend = Start-DemoProcess $node "`"$vite`" --host 127.0.0.1 --port 5173 --strictPort" $DemoRoot @{ VITE_API_BASE_URL = 'http://127.0.0.1:8000' }
    $owned += $frontend
    @{ processes = $owned; interactive = [bool]$Interactive; fingerprint = $before.fingerprint } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $DemoStateFile -Encoding UTF8
    Wait-DemoHttp 'http://127.0.0.1:5173/' $frontend | Out-Null
    Assert-DemoOwnedPort $frontend 5173
    try {
        $env:DATABASE_URL = $dbUrl
        $afterJson = & $python "$PSScriptRoot/demo-readiness.py" @readinessArgs
        if ($LASTEXITCODE -ne 0 -or ($afterJson | ConvertFrom-Json).fingerprint -ne $before.fingerprint) { Stop-DemoWithMessage '資料指紋檢查未通過；停止展示，請人工確認。' }
    } finally { $env:DATABASE_URL = $previousUrl }
    if ($Interactive) {
        Write-Host 'READY：Interactive；文件模式；7／7／12／12；正式知識指紋未變。'
        Write-Host '可建立合成工單並產生 AI 建議。不要收信、寄信或結案；系統並未禁用這些 API。'
    } else {
        Write-Host 'READY：Replay；文件模式；7／7／12／12；退款案例可讀；全部資料指紋未變。'
        Write-Host '僅展示已保存資料與本機編輯；不要點 AI、收信、寄信或結案操作。'
    }
    Start-Process 'http://127.0.0.1:5173/'
} catch {
    # Only show our own safe guidance; never dump provider/API exception payloads.
    if ($_.Exception.Data.Contains('DemoSafeMessage')) {
        $failureHint = $_.Exception.Data['DemoSafeMessage']
    }
    Write-Host ("啟動未完成：" + $failureHint) -ForegroundColor Red
    foreach ($entry in $owned) { Stop-DemoOwnedProcess $entry }
    if ($owned.Count -gt 0 -and (Test-Path $DemoStateFile)) { Remove-Item -LiteralPath $DemoStateFile }
    exit 1
} finally {
    $credential = $null; $encoded = $null; $dbUrl = $null
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
