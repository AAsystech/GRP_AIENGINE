param([int]$ApiPort = 8000, [int]$WebPort = 8081, [switch]$SkipWeb)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$dbRoot = Join-Path (Split-Path -Parent $root) 'GRP_DB'
$temp = Join-Path $root '.tmp'
New-Item -ItemType Directory -Force -Path $temp | Out-Null
function Import-DotEnv([string]$path) {
  if (-not (Test-Path -LiteralPath $path)) { throw "Missing $path. Copy the example file and set local-only passwords first." }
  foreach ($line in Get-Content -LiteralPath $path) {
    if ($line -match '^\s*([^#=\s]+)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process') }
  }
}
Import-DotEnv (Join-Path $root '.env')
if ($ApiPort -lt 1 -or $ApiPort -gt 65535 -or $WebPort -lt 1 -or $WebPort -gt 65535) { throw 'API and web ports must be in the range 1..65535.' }
$env:CORS_ALLOWED_ORIGINS = "http://localhost:$WebPort,http://127.0.0.1:$WebPort,http://localhost:8082,http://127.0.0.1:8082,http://localhost:19006"
& (Join-Path $dbRoot 'scripts/local-db.ps1') -Action migrate
if ($LASTEXITCODE -ne 0) { throw 'Local database initialization failed.' }
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create the Python environment first with: uv sync --frozen --extra dev' }
$api = Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','grp_app.main:app','--host','127.0.0.1','--port',"$ApiPort") -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $temp 'api.log') -RedirectStandardError (Join-Path $temp 'api-error.log')
$api.Id | Set-Content -LiteralPath (Join-Path $temp 'api.pid')
if (-not $SkipWeb) {
  $uiRoot = Join-Path (Split-Path -Parent $root) 'GRP_UI'
  $env:EXPO_OFFLINE = '1'
  $env:EXPO_PUBLIC_API_URL = "http://127.0.0.1:$ApiPort"
  $web = Start-Process -FilePath 'node' -ArgumentList @('node_modules/expo/bin/cli','start','--web','--port',"$WebPort") -WorkingDirectory $uiRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $temp 'web.log') -RedirectStandardError (Join-Path $temp 'web-error.log')
  $web.Id | Set-Content -LiteralPath (Join-Path $temp 'web.pid')
}
$deadline = (Get-Date).AddSeconds(45)
do { Start-Sleep -Milliseconds 500; try { $ready = Invoke-RestMethod "http://127.0.0.1:$ApiPort/health/ready" -TimeoutSec 2 } catch { $ready = $null } } until ($ready -or (Get-Date) -gt $deadline)
if (-not $ready) { throw "API did not become ready. See $temp/api-error.log" }
Write-Host 'Local GRP services are ready:'
Write-Host "  Expo:      http://127.0.0.1:$WebPort"
Write-Host "  FastAPI:   http://127.0.0.1:$ApiPort"
Write-Host "  Swagger:   http://127.0.0.1:$ApiPort/docs"
Write-Host "  Readiness: http://127.0.0.1:$ApiPort/health/ready"
