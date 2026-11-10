Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$DemoRoot = Split-Path $PSScriptRoot -Parent
$DemoState = Join-Path $env:LOCALAPPDATA 'TicketCopilotDemo'
$DemoStateFile = Join-Path $DemoState 'processes.json'

function Stop-DemoWithMessage([string]$Message) {
    $failure = [System.Exception]::new($Message)
    $failure.Data['DemoSafeMessage'] = $Message
    throw $failure
}

function Stop-DemoOwnedProcess($Entry) {
    $process = Get-Process -Id $Entry.pid -ErrorAction SilentlyContinue
    if (-not $process) { return }
    if ($process.StartTime.ToUniversalTime().Ticks.ToString() -ne $Entry.started -or $process.Path -ne $Entry.path) {
        throw '程序身分不符合啟動紀錄；為安全起見，不停止此程序。'
    }
    # Keep an open process handle while addressing the verified PID, not an image name.
    $null = $process.Handle
    & "$env:SystemRoot/System32/taskkill.exe" /PID $process.Id /T /F 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0 -and -not $process.HasExited) { throw '無法停止本工具程序；保留紀錄，請人工確認。' }
}

function Start-DemoProcess($Executable, $Arguments, $Directory, $Environment) {
    $info = [System.Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $Executable
    $info.Arguments = $Arguments
    $info.WorkingDirectory = $Directory
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    foreach ($key in $Environment.Keys) { $info.EnvironmentVariables[$key] = $Environment[$key] }
    $process = [System.Diagnostics.Process]::Start($info)
    return [pscustomobject]@{ pid = $process.Id; started = $process.StartTime.ToUniversalTime().Ticks.ToString(); path = $Executable }
}

function Test-DemoOwnedListener($Entry, [int]$ListenerId) {
    # Windows venv python.exe is a launcher; the socket may belong to its child.
    # Fail closed unless a live parent chain reaches the recorded process identity.
    $rootProcess = Get-Process -Id $Entry.pid -ErrorAction SilentlyContinue
    if (-not $rootProcess) { return $false }
    if ($rootProcess.StartTime.ToUniversalTime().Ticks.ToString() -ne $Entry.started -or $rootProcess.Path -ne $Entry.path) { return $false }
    $visited = @{}
    $currentId = $ListenerId
    $childStarted = [datetime]::MaxValue
    for ($depth = 0; $depth -lt 64; $depth++) {
        if ($visited.ContainsKey($currentId)) { return $false }
        $visited[$currentId] = $true
        $current = Get-CimInstance Win32_Process -Filter "ProcessId = $currentId" -ErrorAction Stop
        if (-not $current) { return $false }
        $started = $current.CreationDate.ToUniversalTime()
        if ($started -gt $childStarted) { return $false }
        if ($currentId -eq [int]$Entry.pid) {
            # Recheck after traversal to reject an exited/reused launcher PID.
            $verified = Get-Process -Id $Entry.pid -ErrorAction SilentlyContinue
            return ($null -ne $verified -and $verified.StartTime.ToUniversalTime().Ticks.ToString() -eq $Entry.started -and $verified.Path -eq $Entry.path)
        }
        if ($started -lt $rootProcess.StartTime.ToUniversalTime()) { return $false }
        $childStarted = $started
        $currentId = [int]$current.ParentProcessId
        if ($currentId -le 0) { return $false }
    }
    return $false
}

function Assert-DemoOwnedPort($Entry, [int]$Port) {
    try {
        $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction Stop)
        if ($listeners.Count -eq 0) { Stop-DemoWithMessage "連接埠 $Port 沒有監聽程序；已停止。" }
        foreach ($listener in $listeners) {
            if (-not (Test-DemoOwnedListener $Entry ([int]$listener.OwningProcess))) {
                Stop-DemoWithMessage "連接埠 $Port 不是本工具程序或已核對的子程序；停止，不接管其他服務。"
            }
        }
    } catch {
        if ($_.Exception.Data.Contains('DemoSafeMessage')) { throw }
        Stop-DemoWithMessage "無法查驗連接埠 $Port 的程序身分；已停止，請確認目前使用者可查詢本機程序。"
    }
}

function Invoke-DemoJson([string]$Url, [int]$TimeoutSec = 15, [hashtable]$Headers = @{}) {
    # JSON is UTF-8 even without a charset header. Windows PowerShell 5.1
    # Invoke-RestMethod can decode such responses as a legacy code page.
    $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec $TimeoutSec -Headers $Headers
    $response.RawContentStream.Position = 0
    $utf8 = [System.Text.UTF8Encoding]::new($false, $true)
    $reader = [System.IO.StreamReader]::new($response.RawContentStream, $utf8, $false)
    try {
        $json = $reader.ReadToEnd()
        return ($json | ConvertFrom-Json -ErrorAction Stop)
    } finally { $reader.Dispose() }
}

function Wait-DemoHttp($Url, $Entry) {
    $deadline = (Get-Date).AddSeconds(60)
    do {
        if (-not (Get-Process -Id $Entry.pid -ErrorAction SilentlyContinue)) { throw '展示程序已停止；請檢查本機套件與設定。' }
        try { return Invoke-RestMethod -Uri $Url -TimeoutSec 3 } catch { Start-Sleep -Milliseconds 500 }
    } while ((Get-Date) -lt $deadline)
    throw '等待服務逾時；已停止本次啟動的程序，請檢查環境。'
}
