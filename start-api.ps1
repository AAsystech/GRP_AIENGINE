param([int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$dbEnv = Join-Path (Split-Path -Parent $root) 'GRP_DB/.env'
if ($Port -lt 1 -or $Port -gt 65535) { throw 'Port must be in the range 1..65535.' }
if (-not (Test-Path -LiteralPath $dbEnv)) { throw 'GRP_DB/.env is required.' }
$settings = @{}
Get-Content -LiteralPath $dbEnv | ForEach-Object {
  if ($_ -match '^\s*([^#=\s]+)=(.*)$') { $settings[$Matches[1]] = $Matches[2] }
}
$dbPort = if ($settings['POSTGRES_HOST_PORT']) { $settings['POSTGRES_HOST_PORT'] } else { '5433' }
if ($dbPort -notmatch '^\d+$' -or [int]$dbPort -lt 1 -or [int]$dbPort -gt 65535) { throw 'Invalid POSTGRES_HOST_PORT in GRP_DB/.env.' }
if (-not $settings['APP_DB_PASSWORD']) { throw 'APP_DB_PASSWORD is required in GRP_DB/.env.' }
$databaseName = if ($settings['POSTGRES_DB']) { $settings['POSTGRES_DB'] } else { 'grp_dev' }
if ($databaseName -ne 'grp_dev') { throw 'The local runtime currently supports only grp_dev.' }
$encodedPassword = [uri]::EscapeDataString($settings['APP_DB_PASSWORD'])
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create the backend environment with uv sync --frozen --extra dev.' }
$previousDatabaseUrl = [Environment]::GetEnvironmentVariable('DATABASE_URL', 'Process')
$env:DATABASE_URL = "postgresql+psycopg://grp_app:${encodedPassword}@127.0.0.1:$dbPort/$databaseName"
Push-Location $root
try { & $python -m uvicorn grp_app.main:app --host 127.0.0.1 --port $Port --reload }
finally {
  Pop-Location
  [Environment]::SetEnvironmentVariable('DATABASE_URL', $previousDatabaseUrl, 'Process')
}
