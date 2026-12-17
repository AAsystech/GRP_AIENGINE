param([int]$ApiPort = 8000, [int]$WebPort = 8081, [switch]$SkipWeb)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PSNativeCommandUseErrorActionPreference = $false
$workspace = Split-Path -Parent $root
$dbRoot = Join-Path $workspace 'GRP_DB'
$uiRoot = Join-Path $workspace 'GRP_UI'
$temp = Join-Path $root '.tmp'
New-Item -ItemType Directory -Force -Path $temp | Out-Null
function Import-DotEnv([string]$path) {
  if (-not (Test-Path -LiteralPath $path)) { throw "Missing $path. Copy the example file and set local-only passwords first." }
  foreach ($line in Get-Content -LiteralPath $path) {
    if ($line -match '^\s*([^#=\s]+)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process') }
  }
}
function Test-PortListening([int]$port) {
  return [bool](Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1)
}
function Get-OwnedProcess([string]$name, [string]$expected) {
  $file = Join-Path $temp "$name.pid"
  if (-not (Test-Path -LiteralPath $file)) { return $null }
  $id = 0
  if (-not [int]::TryParse((Get-Content -LiteralPath $file -Raw).Trim(), [ref]$id)) { throw "Invalid process ownership file: $file" }
  $process = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue
  if (-not $process) { Remove-Item -LiteralPath $file -Force; return $null }
  if (-not $process.CommandLine -or $process.CommandLine -notlike "*$expected*") { throw "PID $id in $file belongs to another process; refusing to replace its ownership record." }
  return $process
}
function Wait-Http([string]$url, [int]$seconds) {
  $deadline = (Get-Date).AddSeconds($seconds)
  do { Start-Sleep -Milliseconds 500; try { $response = Invoke-RestMethod -Uri $url -TimeoutSec 3; if ($null -ne $response) { return $true } } catch { } } until ((Get-Date) -gt $deadline)
  return $false
}
if ($ApiPort -lt 1 -or $ApiPort -gt 65535 -or $WebPort -lt 1 -or $WebPort -gt 65535) { throw 'API and web ports must be in the range 1..65535.' }
foreach ($tool in @('uv','node','npm','docker')) { if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Required tool not found: $tool" } }
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create the Python environment first with: uv sync --frozen --extra dev' }
if (-not (Test-Path (Join-Path $uiRoot 'node_modules/expo/bin/cli'))) { throw 'Install UI dependencies first with npm ci in GRP_UI.' }
Import-DotEnv (Join-Path $root '.env')
Import-DotEnv (Join-Path $dbRoot '.env')
if ($env:POSTGRES_HOST_PORT -notmatch '^\d+$' -or [int]$env:POSTGRES_HOST_PORT -lt 1 -or [int]$env:POSTGRES_HOST_PORT -gt 65535) { throw 'POSTGRES_HOST_PORT must be a valid TCP port in GRP_DB/.env.' }
if (-not $env:POSTGRES_DB) { $env:POSTGRES_DB = 'grp_dev' }
$env:APP_ENV = 'development'
$env:CORS_ALLOWED_ORIGINS = "http://localhost:$WebPort,http://127.0.0.1:$WebPort,http://localhost:8082,http://127.0.0.1:8082,http://localhost:19006"
$encodedPassword = [uri]::EscapeDataString($env:APP_DB_PASSWORD)
$env:DATABASE_URL = "postgresql+psycopg://grp_app:${encodedPassword}@127.0.0.1:$($env:POSTGRES_HOST_PORT)/$($env:POSTGRES_DB)"
& (Join-Path $dbRoot 'scripts/local-db.ps1') -Action migrate
if ($LASTEXITCODE -ne 0) { throw 'Local database initialization failed.' }
$apiServiceName = if ($ApiPort -eq 8000) { 'api' } else { "api-$ApiPort" }
$apiExpected = "$python*grp_app.main:app*--port $ApiPort"
$apiExisting = Get-OwnedProcess $apiServiceName $apiExpected
$apiStarted = $null
if ($apiExisting) {
  if (-not (Wait-Http "http://127.0.0.1:$ApiPort/health/ready" 2)) { throw "Recorded API process is not ready on port $ApiPort." }
} else {
  if (Test-PortListening $ApiPort) { throw "API port $ApiPort is occupied by an unrelated process." }
  $apiStarted = Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','grp_app.main:app','--host','127.0.0.1','--port',"$ApiPort",'--reload') -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $temp "$apiServiceName.log") -RedirectStandardError (Join-Path $temp "$apiServiceName-error.log")
  $apiStarted.Id | Set-Content -LiteralPath (Join-Path $temp "$apiServiceName.pid")
}
$workerStarted = $null
$workerName = 'worker'
$workerExpected = "$python*grp_app.workers.grievance_worker*"
$workerExisting = Get-OwnedProcess $workerName $workerExpected
if (-not $workerExisting) {
  $workerStarted = Start-Process -FilePath $python -ArgumentList @('-m','grp_app.workers.grievance_worker') `
    -WorkingDirectory $root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $temp 'worker.log') -RedirectStandardError (Join-Path $temp 'worker-error.log')
  $workerStarted.Id | Set-Content -LiteralPath (Join-Path $temp 'worker.pid')
}
$webStarted = $null
try {
  if (-not $SkipWeb) {
    $webServiceName = if ($WebPort -eq 8081) { 'web' } else { "web-$WebPort" }
    $webCli = Join-Path $uiRoot 'node_modules/expo/bin/cli'
    $webExpected = "$webCli*--port $WebPort"
    $webExisting = Get-OwnedProcess $webServiceName $webExpected
    if ($webExisting) {
      if (-not (Wait-Http "http://127.0.0.1:$WebPort" 2)) { throw "Recorded Expo process is not ready on port $WebPort." }
    } else {
      if (Test-PortListening $WebPort) { throw "Web port $WebPort is occupied by an unrelated process." }
      $env:EXPO_OFFLINE = '1'
      $env:EXPO_PUBLIC_API_URL = "http://127.0.0.1:$ApiPort"
      $webStarted = Start-Process -FilePath 'node' -ArgumentList @($webCli,'start','--web','--port',"$WebPort") -WorkingDirectory $uiRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $temp "$webServiceName.log") -RedirectStandardError (Join-Path $temp "$webServiceName-error.log")
      $webStarted.Id | Set-Content -LiteralPath (Join-Path $temp "$webServiceName.pid")
    }
  }
  if (-not (Wait-Http "http://127.0.0.1:$ApiPort/health/ready" 45)) { throw "API did not become ready. See $temp/$apiServiceName-error.log" }
  if (-not $SkipWeb -and -not (Wait-Http "http://127.0.0.1:$WebPort" 90)) { throw "Frontend did not become ready. See $temp/$webServiceName-error.log" }
} catch {
  foreach ($process in @($webStarted, $workerStarted, $apiStarted)) { if ($process) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue } }
  throw
}
Write-Host 'Local GRP services are ready:'
if (-not $SkipWeb) { Write-Host "  Expo:      http://127.0.0.1:$WebPort" }
Write-Host "  FastAPI:   http://127.0.0.1:$ApiPort"
Write-Host "  Swagger:   http://127.0.0.1:$ApiPort/docs"
Write-Host "  Readiness: http://127.0.0.1:$ApiPort/health/ready"
Write-Host "  Worker:    http://127.0.0.1:$ApiPort/health/workers"
