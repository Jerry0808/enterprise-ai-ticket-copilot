# Run from an ordinary Windows PowerShell session. No elevation required.
[CmdletBinding()]
param([switch]$ConsoleCredential, [switch]$Interactive, [switch]$SupportDemo, [switch]$ProtectedSupportDemo, [switch]$QualityEvalDemo, [switch]$QualityEvalLive, [string]$QualityEvalTicketIds = '', [switch]$QualityEvalNewTicketDemo)
. "$PSScriptRoot/demo-common.ps1"
$owned = @()
$mutex = [System.Threading.Mutex]::new($false, 'Local\TicketCopilotDemoTool')
$locked = $false
$failureHint = '請確認 Docker、資料庫密碼、套件與連接埠；工具未修復資料。'
try {
    # Owner-approved local convenience mode; protected access remains opt-in.
    # The backend rejects non-loopback peers, proxy headers and foreign origins.
    if ($SupportDemo -and -not $Interactive) { Stop-DemoWithMessage '客戶表單展示需要 -Interactive；Replay 不允許建立工單。' }
    if ($ProtectedSupportDemo -and -not $SupportDemo) { Stop-DemoWithMessage '-ProtectedSupportDemo 需要同時指定 -SupportDemo。' }
    if ($QualityEvalDemo -and -not $SupportDemo) { Stop-DemoWithMessage '品質整合限定本機 SupportDemo，請同時指定 -Interactive -SupportDemo。' }
    if ($QualityEvalLive -and -not $QualityEvalDemo) { Stop-DemoWithMessage '-QualityEvalLive 需要 -QualityEvalDemo；可能消耗 Azure Token，需另有授權。' }
    if ($QualityEvalNewTicketDemo -and (-not $QualityEvalLive -or $QualityEvalTicketIds)) { Stop-DemoWithMessage '新工單受控展示需要 -QualityEvalLive，且不可混用既有工單 ID 清單。' }
    if ($QualityEvalTicketIds -and (-not $QualityEvalLive -or $QualityEvalTicketIds -notmatch '^\d+(,\d+)*$')) { Stop-DemoWithMessage '工單允許清單須為逗號分隔數字，並啟用 -QualityEvalLive；仍需後端快照核准。' }
    $locked = $mutex.WaitOne(0)
    if (-not $locked) { Stop-DemoWithMessage '展示工具正在執行；請稍後再試。' }
    # Reuse only this tool's verified live processes in the same requested mode.
    # Check before requesting any credentials; never take over unrelated listeners.
    if (Test-Path $DemoStateFile) {
        $state = Get-Content -LiteralPath $DemoStateFile -Raw | ConvertFrom-Json
        $storedQualityIds = if ($state.PSObject.Properties['quality_eval_ticket_ids']) { [string]$state.quality_eval_ticket_ids } else { '' }
        $storedNewTicketMode = if ($state.PSObject.Properties['quality_new_ticket_mode']) { [bool]$state.quality_new_ticket_mode } else { $false }
        if (-not $state.PSObject.Properties['support_demo'] -or
            -not $state.PSObject.Properties['quality_eval_demo'] -or
            -not $state.PSObject.Properties['quality_eval_live'] -or
            [bool]$state.interactive -ne [bool]$Interactive -or
            [bool]$state.support_demo -ne [bool]$SupportDemo -or
            [bool]$state.protected_support_demo -ne [bool]$ProtectedSupportDemo -or
            [bool]$state.quality_eval_demo -ne [bool]$QualityEvalDemo -or
            [bool]$state.quality_eval_live -ne [bool]$QualityEvalLive -or
            $storedQualityIds -ne $QualityEvalTicketIds -or
            $storedNewTicketMode -ne [bool]$QualityEvalNewTicketDemo -or
            @($state.processes).Count -ne 2) {
            Stop-DemoWithMessage '已有其他模式或舊版啟動紀錄；請先依原流程停止。不接管或重啟。'
        }
        Assert-DemoOwnedPort $state.processes[0] 8000
        Assert-DemoOwnedPort $state.processes[1] 5173
        $ready = Invoke-DemoJson 'http://127.0.0.1:8000/health'
        Invoke-WebRequest 'http://127.0.0.1:5173/' -UseBasicParsing -TimeoutSec 5 | Out-Null
        if (-not $ready.database_ready -or $ready.rag_mode -ne 'document' -or
            ($SupportDemo -and ($ready.email_mode -ne 'demo' -or $ready.quality_enabled -ne $false -or
              $ready.access_required -ne [bool]$ProtectedSupportDemo -or $ready.local_no_auth -eq [bool]$ProtectedSupportDemo))) {
            Stop-DemoWithMessage '既有服務健康或安全設定不符；未重啟、未要求密碼，請人工確認。'
        }
        Write-Host 'READY：沿用已核對身分的前後端；資料庫可連線。未重啟、未呼叫 AI。'
        return
    }
    $backendDemoEnv = @{ LOCAL_DEMO_NO_AUTH = 'false' }
    $frontendDemoEnv = @{ VITE_API_BASE_URL = '/api'; VITE_SUPPORT_NO_AUTH = 'false' }
    $agentHeaders = @{}
    if ($SupportDemo -and $ProtectedSupportDemo) {
        Write-Host '設定本次本機展示的兩組獨立憑證；不寫入檔案。'
        $formSecure = Read-Host '客戶表單展示提交碼（至少16字元）' -AsSecureString
        $agentSecure = Read-Host '客服工作台密碼（至少16字元，須不同於提交碼）' -AsSecureString
        $formCode = [System.Net.NetworkCredential]::new('', $formSecure).Password
        $agentCode = [System.Net.NetworkCredential]::new('', $agentSecure).Password
        $formSecure = $null; $agentSecure = $null
        if ($formCode.Length -lt 16 -or $agentCode.Length -lt 16 -or $formCode -eq $agentCode) { Stop-DemoWithMessage '兩組憑證須至少16字元且不同；未啟動服務。' }
        $backendDemoEnv = @{ LOCAL_DEMO_NO_AUTH = 'false'; SUPPORT_FORM_ENABLED = 'true'; SUPPORT_FORM_CODE = $formCode
            DEMO_ACCESS_ENABLED = 'true'; DEMO_ACCESS_USERNAME = 'demo_agent'; DEMO_ACCESS_PASSWORD = $agentCode
            EMAIL_MODE = 'demo'; QUALITY_EVALUATION_ENABLED = 'false'; APP_ENV = 'local'; AUTO_DRAFT_ON_CREATE = 'true' }
        $frontendDemoEnv.VITE_DEMO_AUTH = 'true'
        $frontendDemoEnv.VITE_EMAIL_MODE = 'demo'
        $agentHeaders.Authorization = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("demo_agent:$agentCode"))
    } elseif ($SupportDemo) {
        $backendDemoEnv = @{ LOCAL_DEMO_NO_AUTH = 'true'; SUPPORT_FORM_ENABLED = 'true'; SUPPORT_FORM_CODE = ''
            DEMO_ACCESS_ENABLED = 'false'; DEMO_ACCESS_USERNAME = ''; DEMO_ACCESS_PASSWORD = ''
            EMAIL_MODE = 'demo'; QUALITY_EVALUATION_ENABLED = 'false'; APP_ENV = 'local'; AUTO_DRAFT_ON_CREATE = 'true' }
        $frontendDemoEnv.VITE_DEMO_AUTH = 'false'
        $frontendDemoEnv.VITE_SUPPORT_NO_AUTH = 'true'
        $frontendDemoEnv.VITE_EMAIL_MODE = 'demo'
    }
    # Separate opt-in integration flag; never re-enable retired v3/v1 runtime.
    $backendDemoEnv.ENABLE_QUALITY_EVAL_DEMO = ([bool]$QualityEvalDemo).ToString().ToLowerInvariant()
    $backendDemoEnv.QUALITY_EVAL_DEMO_LIVE = ([bool]$QualityEvalLive).ToString().ToLowerInvariant()
    $backendDemoEnv.QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS = $QualityEvalTicketIds
    $backendDemoEnv.QUALITY_EVAL_DEMO_CONTROLLED_INTAKE = ([bool]$QualityEvalNewTicketDemo).ToString().ToLowerInvariant()
    $frontendDemoEnv.VITE_ENABLE_QUALITY_EVAL_DEMO = ([bool]$QualityEvalDemo).ToString().ToLowerInvariant()
    Write-Host '展示啟動工具已開始；正在檢查 Docker。'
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
    $backendEnv = @{
        DATABASE_URL = $dbUrl; RAG_MODE = 'document'; PGOPTIONS = $pgOptions; PYTHONUTF8 = '1'
        DEMO_OPERATION_LOG = (Join-Path $DemoState 'operations.jsonl')
    }
    foreach ($key in $backendDemoEnv.Keys) { $backendEnv[$key] = $backendDemoEnv[$key] }
    $backendEntry = 'main:app'
    if ($QualityEvalDemo) { $backendEntry = 'quality_demo_main:app' }
    $backend = Start-DemoProcess $python "-m uvicorn $backendEntry --host 127.0.0.1 --port 8000" (Join-Path $DemoRoot 'backend') $backendEnv
    $owned += $backend
    # Start independent frontend compilation while backend imports/DB checks run.
    $frontend = Start-DemoProcess $node "`"$vite`" --host 127.0.0.1 --port 5173 --strictPort" $DemoRoot $frontendDemoEnv
    $owned += $frontend
    @{ processes = $owned; interactive = [bool]$Interactive; support_demo = [bool]$SupportDemo; protected_support_demo = [bool]$ProtectedSupportDemo; quality_eval_demo = [bool]$QualityEvalDemo; quality_eval_live = [bool]$QualityEvalLive; quality_eval_ticket_ids = $QualityEvalTicketIds; quality_new_ticket_mode = [bool]$QualityEvalNewTicketDemo; fingerprint = $before.fingerprint } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $DemoStateFile -Encoding UTF8
    $health = Wait-DemoHttp 'http://127.0.0.1:8000/health' $backend
    Assert-DemoOwnedPort $backend 8000
    if ($health.status -ne 'ok' -or $health.rag_mode -ne 'document') { Stop-DemoWithMessage '後端不是已就緒的文件模式；已停止。' }
    if ($SupportDemo) {
        $demoConfig = Invoke-DemoJson 'http://127.0.0.1:8000/demo/config' -Headers $agentHeaders
        if ($demoConfig.email_mode -ne 'demo' -or $demoConfig.quality_enabled -ne $false) { Stop-DemoWithMessage '展示安全設定未生效：須為模擬發送且品質評估關閉。' }
    }
    $tickets = @(Invoke-DemoJson 'http://127.0.0.1:8000/tickets' -Headers $agentHeaders)
    $refund = @($tickets | Where-Object {
        $_.subject -eq '重複扣款那筆說退款了，但錢還沒回來' -and $_.ai_suggested_reply -and
        $_.document_context -and $_.document_context.generation_id -and @($_.document_context.sources).Count -gt 0
    })
    if ($refund.Count -eq 0) { Stop-DemoWithMessage '找不到已有草稿與來源的退款展示案件；未生成或修改任何資料。' }
    Write-Host '正在啟動與查驗前端。'
    Wait-DemoHttp 'http://127.0.0.1:5173/' $frontend | Out-Null
    Assert-DemoOwnedPort $frontend 5173
    try {
        $env:DATABASE_URL = $dbUrl
        $afterJson = & $python "$PSScriptRoot/demo-readiness.py" @readinessArgs
        if ($LASTEXITCODE -ne 0 -or ($afterJson | ConvertFrom-Json).fingerprint -ne $before.fingerprint) { Stop-DemoWithMessage '資料指紋檢查未通過；停止展示，請人工確認。' }
    } finally { $env:DATABASE_URL = $previousUrl }
    if ($Interactive) {
        Write-Host 'READY：Interactive；文件模式；7／7／12／12；正式知識指紋未變。'
        if ($SupportDemo -and $ProtectedSupportDemo) { Write-Host '受保護展示：表單 /support 需提交碼；客服帳號 demo_agent。品質預檢關閉；僅模擬發送。新工單保存後會自動呼叫 AI，可能產生費用；未批准驗收前請勿送出新工單。' }
        elseif ($SupportDemo) { Write-Host '本機免登入展示：客戶表單不需提交碼，客服不需帳密。僅限本機與合成資料；只模擬發送。新工單會自動呼叫 AI，可能產生費用；未批准驗收前請勿送出新工單。' }
        else { Write-Host '可建立合成工單並產生 AI 建議。不要收信、寄信或結案；系統並未禁用這些 API。' }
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
    $formCode = $null; $agentCode = $null; $formSecure = $null; $agentSecure = $null
    $backendDemoEnv = $null; $backendEnv = $null; $agentHeaders = $null
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
