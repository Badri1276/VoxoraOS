param(
    [string]$WorkerDirectory = 'D:\voxoraos-livekit-agent'
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backendDirectory = (Resolve-Path (Join-Path $projectRoot 'backend')).Path
$workerPython = Join-Path $WorkerDirectory '.venv\Scripts\python.exe'
$workerEntrypoint = Join-Path $WorkerDirectory 'agent.py'
$backendPython = Join-Path $backendDirectory 'venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $workerPython -PathType Leaf)) {
    throw "LiveKit worker Python environment was not found under '$WorkerDirectory'."
}
if (-not (Test-Path -LiteralPath $workerEntrypoint -PathType Leaf)) {
    throw "LiveKit worker entrypoint was not found under '$WorkerDirectory'."
}

# Refuse to start alongside either a stale backend-venv worker or another worker.
# This keeps the process that accepts jobs tied to the dedicated worker environment.
try {
    $pythonProcesses = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'")
} catch {
    throw 'Cannot verify LiveKit worker process identity; refusing to start another worker.'
}
$backendWorkerPattern = [regex]::Escape($backendPython) + '.*agent\.py'
$dedicatedWorkerPattern = [regex]::Escape($workerPython) + '.*agent\.py'
$staleWorkers = @($pythonProcesses | Where-Object {
    $_.CommandLine -match $backendWorkerPattern -and $_.CommandLine -notmatch 'uvicorn'
})
if ($staleWorkers.Count -gt 0) {
    $processIds = ($staleWorkers | ForEach-Object { $_.ProcessId }) -join ', '
    throw "Backend-venv LiveKit worker process(es) are still running (PID $processIds). Stop those workers before launching the dedicated worker."
}
$existingWorkers = @($pythonProcesses | Where-Object {
    $_.CommandLine -match $dedicatedWorkerPattern
})
if ($existingWorkers.Count -gt 0) {
    $processIds = ($existingWorkers | ForEach-Object { $_.ProcessId }) -join ', '
    throw "Dedicated LiveKit worker process(es) are already running (PID $processIds). Stop them before restarting."
}

$preflightCode = @'
import base64, hashlib, inspect, importlib.metadata as md, json, pathlib, subprocess, sys
from livekit.plugins import gnani
plugin = md.distribution("livekit-plugins-gnani")
source = pathlib.Path(inspect.getsourcefile(gnani.STT))
recorded = next(item for item in plugin.files if str(item).replace("\\", "/").endswith("livekit/plugins/gnani/stt.py"))
actual = base64.urlsafe_b64encode(hashlib.sha256(source.read_bytes()).digest()).decode().rstrip("=")
expected = recorded.hash.value if recorded.hash else None
child_executable = subprocess.check_output([sys.executable, "-c", "import sys; print(sys.executable)"], text=True).strip()
print(json.dumps({"executable": str(pathlib.Path(sys.executable).resolve()), "child_executable": str(pathlib.Path(child_executable).resolve()), "prefix": str(pathlib.Path(sys.prefix).resolve()), "plugin_version": plugin.version, "record_matches": actual == expected, "accepts_model": "model" in inspect.signature(gnani.STT).parameters}))
'@
$preflightEncoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($preflightCode))
$preflightOutput = & $workerPython -c "import base64; exec(base64.b64decode('$preflightEncoded'))"
if ($LASTEXITCODE -ne 0) {
    throw 'Dedicated worker environment preflight failed while loading Gnani.'
}
try {
    $preflight = ($preflightOutput -join [Environment]::NewLine) | ConvertFrom-Json
} catch {
    throw 'Dedicated worker environment returned invalid preflight data.'
}
$expectedWorkerPython = (Resolve-Path -LiteralPath $workerPython).Path
if ([IO.Path]::GetFullPath($preflight.executable) -ne [IO.Path]::GetFullPath($expectedWorkerPython)) {
    throw "Worker interpreter mismatch: expected '$expectedWorkerPython', got '$($preflight.executable)'."
}
if ([IO.Path]::GetFullPath($preflight.child_executable) -ne [IO.Path]::GetFullPath($expectedWorkerPython)) {
    throw "Worker child interpreter mismatch: expected '$expectedWorkerPython', got '$($preflight.child_executable)'."
}
if ($preflight.plugin_version -ne '1.9.0' -or -not $preflight.record_matches -or -not $preflight.accepts_model) {
    throw "Gnani preflight failed: version=$($preflight.plugin_version), RECORD_match=$($preflight.record_matches), STT_model_parameter=$($preflight.accepts_model). Install the locked worker dependencies before starting."
}

$oldBackendDirectory = $env:VOXORA_BACKEND_DIR
$oldBackendApiUrl = $env:VOXORA_BACKEND_API_URL
$oldDeployment = $env:LIVEKIT_AGENT_DEPLOYMENT
$env:VOXORA_BACKEND_DIR = $backendDirectory
# Keep an explicit endpoint override; otherwise use the documented loopback backend.
if ([string]::IsNullOrWhiteSpace($env:VOXORA_BACKEND_API_URL)) {
    $env:VOXORA_BACKEND_API_URL = 'http://127.0.0.1:8000'
}
# Keep local development worker registrations separate from production dispatches.
$env:LIVEKIT_AGENT_DEPLOYMENT = 'local-dev'

Push-Location $WorkerDirectory
try {
    & $workerPython 'agent.py' 'dev' '--no-reload'
    $workerExitCode = $LASTEXITCODE
}
finally {
    Pop-Location
    if ($null -eq $oldBackendDirectory) {
        Remove-Item Env:VOXORA_BACKEND_DIR -ErrorAction SilentlyContinue
    } else {
        $env:VOXORA_BACKEND_DIR = $oldBackendDirectory
    }
    if ($null -eq $oldBackendApiUrl) {
        Remove-Item Env:VOXORA_BACKEND_API_URL -ErrorAction SilentlyContinue
    } else {
        $env:VOXORA_BACKEND_API_URL = $oldBackendApiUrl
    }
    if ($null -eq $oldDeployment) {
        Remove-Item Env:LIVEKIT_AGENT_DEPLOYMENT -ErrorAction SilentlyContinue
    } else {
        $env:LIVEKIT_AGENT_DEPLOYMENT = $oldDeployment
    }
}

exit $workerExitCode
