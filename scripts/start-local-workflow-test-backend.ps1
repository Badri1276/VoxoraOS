$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backendDirectory = Join-Path $projectRoot 'backend'
$python = Join-Path $backendDirectory 'venv\Scripts\python.exe'
$databasePath = Join-Path $backendDirectory 'voxoraos_idempotency_test_20261203.db'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'The backend virtual environment was not found.'
}
if (-not (Test-Path -LiteralPath $databasePath -PathType Leaf)) {
    throw 'The isolated idempotency database was not found; refusing to fall back to the main database.'
}

$portProbe = [System.Net.Sockets.TcpClient]::new()
$portInUse = $false
try {
    $pending = $portProbe.BeginConnect('127.0.0.1', 8001, $null, $null)
    if ($pending.AsyncWaitHandle.WaitOne(1500)) {
        try { $portProbe.EndConnect($pending); $portInUse = $true } catch { }
    }
} finally {
    $portProbe.Dispose()
}
if ($portInUse) {
    throw 'Port 8001 already has a listener. Verify its process and database before reusing it; refusing to start a duplicate backend.'
}

$oldDatabaseUrl = $env:VOXORA_DATABASE_URL
$oldEnvironment = $env:VOXORA_ENVIRONMENT
$env:VOXORA_DATABASE_URL = 'sqlite:///' + ($databasePath.Replace('\', '/'))
$env:VOXORA_ENVIRONMENT = 'development'

Push-Location $backendDirectory
try {
    & $python -m uvicorn main:app --reload --host 127.0.0.1 --port 8001
    $serverExitCode = $LASTEXITCODE
}
finally {
    Pop-Location
    if ($null -eq $oldDatabaseUrl) {
        Remove-Item Env:VOXORA_DATABASE_URL -ErrorAction SilentlyContinue
    } else {
        $env:VOXORA_DATABASE_URL = $oldDatabaseUrl
    }
    if ($null -eq $oldEnvironment) {
        Remove-Item Env:VOXORA_ENVIRONMENT -ErrorAction SilentlyContinue
    } else {
        $env:VOXORA_ENVIRONMENT = $oldEnvironment
    }
}

exit $serverExitCode
