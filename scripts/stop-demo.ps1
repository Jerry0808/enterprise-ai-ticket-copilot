[CmdletBinding()]
param([switch]$ConsoleCredential)
. "$PSScriptRoot/demo-common.ps1"
$mutex = [System.Threading.Mutex]::new($false, 'Local\TicketCopilotDemoTool')
$locked = $false
try {
    $locked = $mutex.WaitOne(0)
    if (-not $locked) { throw '展示啟動工具正在執行；請等待完成後再停止。' }
    if (-not (Test-Path $DemoStateFile)) { Write-Host '沒有本工具啟動的展示程序。'; return }
    $state = Get-Content -LiteralPath $DemoStateFile -Raw | ConvertFrom-Json
    foreach ($entry in $state.processes) { Stop-DemoOwnedProcess $entry }
    if ($state.PSObject.Properties['interactive'] -and $state.interactive) {
        Write-Host '應用程序已停止；請再次輸入 DB 密碼，唯讀確認正式知識沒有改變。'
        $credential = [PSCredential]::new('rag_phase5', (Read-Host 'rag_phase5 密碼（不會保存）' -AsSecureString))
        if (-not $credential -or $credential.UserName -ne 'rag_phase5') { Stop-DemoWithMessage '未完成停止後知識驗證；保留紀錄，請再執行停止工具。' }
        $previousUrl = $env:DATABASE_URL
        try {
            $encoded = [uri]::EscapeDataString($credential.GetNetworkCredential().Password)
            $env:DATABASE_URL = "postgresql+psycopg://rag_phase5:$encoded@127.0.0.1:5433/ticket_copilot_rag_phase5"
            $json = & (Join-Path $DemoRoot 'backend/.venv/Scripts/python.exe') "$PSScriptRoot/demo-readiness.py" --corpus-only
            if ($LASTEXITCODE -ne 0 -or ($json | ConvertFrom-Json).fingerprint -ne $state.fingerprint) { Stop-DemoWithMessage '正式知識指紋檢查失敗；保留紀錄，請人工確認。' }
            Write-Host '7／7／12／12 與正式文件／向量指紋未變。'
        } finally { $env:DATABASE_URL = $previousUrl; $credential = $null; $encoded = $null }
    }
    Remove-Item -LiteralPath $DemoStateFile
    Write-Host '展示程序已停止。Docker 容器及資料卷保持不變。'
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
