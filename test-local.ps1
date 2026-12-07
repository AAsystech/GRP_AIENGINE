param([int]$ApiPort = 8000, [int]$WebPort = 8082)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PSNativeCommandUseErrorActionPreference = $false
$workspace = Split-Path -Parent $root
$dbRoot = Join-Path $workspace 'GRP_DB'
$uiRoot = Join-Path $workspace 'GRP_UI'
$python = Join-Path $root '.venv/Scripts/python.exe'
foreach ($tool in @('npm','docker')) { if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Required tool not found: $tool" } }
if (-not (Test-Path -LiteralPath $python)) { throw 'Python environment is missing; run uv sync --frozen --extra dev.' }
if (-not (Test-Path (Join-Path $uiRoot 'node_modules/@playwright/test'))) { throw 'UI test dependencies are missing; run npm ci in GRP_UI.' }
function Import-DotEnv([string]$path) {
  if (-not (Test-Path -LiteralPath $path)) { throw "Required local config is missing: $path" }
  foreach ($line in Get-Content -LiteralPath $path) {
    if ($line -match '^\s*([^#=\s]+)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process') }
  }
}
if ($ApiPort -lt 1 -or $ApiPort -gt 65535 -or $WebPort -lt 1 -or $WebPort -gt 65535) { throw 'API and web ports must be in the range 1..65535.' }
Import-DotEnv (Join-Path $root '.env')
Import-DotEnv (Join-Path $dbRoot '.env')
if (-not $env:POSTGRES_DB) { $env:POSTGRES_DB = 'grp_dev' }
if ($env:POSTGRES_HOST_PORT -notmatch '^\d+$' -or [int]$env:POSTGRES_HOST_PORT -lt 1 -or [int]$env:POSTGRES_HOST_PORT -gt 65535) { throw 'POSTGRES_HOST_PORT must be a valid local TCP port.' }
$appPassword = [uri]::EscapeDataString($env:APP_DB_PASSWORD)
$migrationPassword = [uri]::EscapeDataString($env:MIGRATION_DB_PASSWORD)
$env:GRP_TEST_DATABASE_URL = "postgresql://grp_app:${appPassword}@127.0.0.1:$($env:POSTGRES_HOST_PORT)/$($env:POSTGRES_DB)"
$env:GRP_MIGRATION_TEST_DATABASE_URL = "postgresql://grp_migration:${migrationPassword}@127.0.0.1:$($env:POSTGRES_HOST_PORT)/$($env:POSTGRES_DB)"
$env:GRP_API_PORT = "$ApiPort"
$env:GRP_WEB_PORT = "$WebPort"
$env:EXPO_PUBLIC_API_URL = "http://127.0.0.1:$ApiPort"
try {
  $ready = Invoke-RestMethod "http://127.0.0.1:$ApiPort/health/ready" -TimeoutSec 3
  if ($ready.status -ne 'ready') { throw 'Backend readiness response was not ready.' }
} catch { throw "Required API is not ready at 127.0.0.1:$ApiPort. Start local services first. $($_.Exception.Message)" }
Push-Location $root
try { & $python -m pytest tests/test_workflow.py tests/test_api.py -p no:cacheprovider; if ($LASTEXITCODE -ne 0) { throw 'Backend tests failed.' } } finally { Pop-Location }
Push-Location $dbRoot
try { & $python -m unittest discover -s tests -v; if ($LASTEXITCODE -ne 0) { throw 'Database tests failed; required PostgreSQL configuration may be unavailable.' } } finally { Pop-Location }
Push-Location $uiRoot
try {
  npm run typecheck
  if ($LASTEXITCODE -ne 0) { throw 'TypeScript check failed.' }
  $env:EXPO_OFFLINE = '1'
  npm run e2e
  if ($LASTEXITCODE -ne 0) { throw 'Browser integration tests failed.' }
} finally { Pop-Location }
