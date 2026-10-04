# Tool-only tests. No DB, Docker, browser or external service calls.
. "$PSScriptRoot/demo-common.ps1"
$python = Join-Path $DemoRoot 'backend/.venv/Scripts/python.exe'
$ours = $null
$other = $null
$childFile = Join-Path ([System.IO.Path]::GetTempPath()) ("copilot-test-child-" + [guid]::NewGuid().ToString() + '.txt')
try {
    foreach ($file in Get-ChildItem $PSScriptRoot -Filter '*.ps1') {
        $tokens = $null; $errors = $null
        [System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors) | Out-Null
        if ($errors.Count) { throw "Syntax failed: $($file.Name)" }
    }
    $code = "import os,subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(120)']); open(os.environ['DEMO_TEST_CHILD'],'w').write(str(p.pid)); time.sleep(120)"
    $ours = Start-DemoProcess $python "-c `"$code`"" $DemoRoot @{ DEMO_TEST_CHILD = $childFile }
    $other = Start-DemoProcess $python '-c "import time; time.sleep(120)"' $DemoRoot @{}
    $deadline = (Get-Date).AddSeconds(5)
    while (-not (Test-Path $childFile) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 100 }
    if (-not (Test-Path $childFile)) { throw 'Test child process did not start' }
    $childId = [int](Get-Content $childFile)
    $wrong = [pscustomobject]@{ pid = $ours.pid; started = '0'; path = $ours.path }
    $rejected = $false
    try { Stop-DemoOwnedProcess $wrong } catch { $rejected = $true }
    if (-not $rejected -or -not (Get-Process -Id $ours.pid -ErrorAction SilentlyContinue)) { throw 'Identity mismatch protection failed' }
    if (-not (Test-DemoOwnedListener $ours ([int]$ours.pid))) { throw 'Recorded launcher ownership failed' }
    if (-not (Test-DemoOwnedListener $ours $childId)) { throw 'Venv descendant ownership failed' }
    if (Test-DemoOwnedListener $ours ([int]$other.pid)) { throw 'Unrelated listener accepted' }
    if (Test-DemoOwnedListener $wrong $childId) { throw 'Wrong launcher identity accepted' }
    Stop-DemoOwnedProcess $ours
    Start-Sleep -Milliseconds 300
    if (Get-Process -Id $ours.pid -ErrorAction SilentlyContinue) { throw 'Owned process still running' }
    if (Get-Process -Id $childId -ErrorAction SilentlyContinue) { throw 'Owned child process still running' }
    if (-not (Get-Process -Id $other.pid -ErrorAction SilentlyContinue)) { throw 'Unrelated process was stopped' }
    Stop-DemoOwnedProcess $ours
    Write-Host 'PASS: syntax, launcher/descendant ownership, unrelated listener rejected, identity guard, owned process and child shutdown, unrelated process preserved, repeat stop.'
} finally {
    foreach ($entry in @($ours, $other)) { if ($entry) { Stop-DemoOwnedProcess $entry } }
    if (Test-Path $childFile) { Remove-Item -LiteralPath $childFile }
}
