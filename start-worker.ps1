param([switch]$Foreground)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$workspace = Split-Path -Parent $root
$dbRoot = Join-Path $workspace 'GRP_DB'
$temp = Join-Path $root '.tmp'
New-Item -ItemType Directory -Force -Path $temp | Out-Null
foreach ($path in @((Join-Path $root '.env'), (Join-Path $dbRoot '.env'))) {
  if (-not (Test-Path -LiteralPath $path)) { throw 'Backend and local database .env files are required.' }
  Get-Content -LiteralPath $path | ForEach-Object {
    if ($_ -match '^\s*([^#=\s]+)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process') }
  }
}
if ($env:POSTGRES_DB -and $env:POSTGRES_DB -ne 'grp_dev') { throw 'The local worker supports only grp_dev.' }
if (-not $env:POSTGRES_HOST_PORT -or $env:POSTGRES_HOST_PORT -notmatch '^\d+$' -or -not $env:APP_DB_PASSWORD) {
  throw 'Local PostgreSQL port and application password are required.'
}
$encodedPassword = [uri]::EscapeDataString($env:APP_DB_PASSWORD)
$env:DATABASE_URL = "postgresql+psycopg://grp_app:${encodedPassword}@127.0.0.1:$($env:POSTGRES_HOST_PORT)/grp_dev"
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create the backend environment with uv sync --frozen --extra dev.' }
$pidFile = Join-Path $temp 'worker.pid'
if (Test-Path -LiteralPath $pidFile) {
  $id = 0
  if ([int]::TryParse((Get-Content -LiteralPath $pidFile).Trim(), [ref]$id)) {
    $existing = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue
    if ($existing -and $existing.CommandLine -like '*grp_app.workers.grievance_worker*') {
      Write-Host "Grievance worker is already running (PID $id)."
      exit 0
    }
  }
  Remove-Item -LiteralPath $pidFile -Force
}
Push-Location $root
try {
  if ($Foreground) { & $python -m grp_app.workers.grievance_worker; exit $LASTEXITCODE }
  $process = Start-Process -FilePath $python -ArgumentList @('-m','grp_app.workers.grievance_worker') `
    -WorkingDirectory $root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $temp 'worker.log') -RedirectStandardError (Join-Path $temp 'worker-error.log')
  $process.Id | Set-Content -LiteralPath $pidFile
  Write-Host "Grievance worker started (PID $($process.Id)). Health: /health/workers"
} finally { Pop-Location }
