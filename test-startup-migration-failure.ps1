$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$tempRoot = [System.IO.Path]::GetFullPath((Join-Path $root '.tmp'))
$fixture = [System.IO.Path]::GetFullPath((Join-Path $tempRoot 'startup-migration-failure-fixture'))
if (-not $fixture.StartsWith($tempRoot + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)) { throw 'Test fixture path escaped the local .tmp directory.' }
$fakeAi = Join-Path $fixture 'GRP_AIENGINE'
$fakeDb = Join-Path $fixture 'GRP_DB'
$fakeUi = Join-Path $fixture 'GRP_UI'
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Python environment is required for the startup failure test.' }
try {
  New-Item -ItemType Directory -Force -Path (Join-Path $fakeAi '.venv/Scripts'), (Join-Path $fakeDb 'scripts'), (Join-Path $fakeUi 'node_modules/expo/bin/cli') | Out-Null
  Copy-Item -LiteralPath (Join-Path $root 'start-local.ps1') -Destination (Join-Path $fakeAi 'start-local.ps1')
  Copy-Item -LiteralPath $python -Destination (Join-Path $fakeAi '.venv/Scripts/python.exe')
  Set-Content -LiteralPath (Join-Path $fakeAi '.env') -Encoding ascii -Value 'APP_ENV=development'
  Set-Content -LiteralPath (Join-Path $fakeDb '.env') -Encoding ascii -Value @('POSTGRES_DB=grp_dev','POSTGRES_HOST_PORT=5433','APP_DB_PASSWORD=local-test-only')
  Set-Content -LiteralPath (Join-Path $fakeDb 'scripts/local-db.ps1') -Encoding ascii -Value 'cmd /c exit 17'
  $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
  $listener.Start()
  $port = $listener.LocalEndpoint.Port
  $listener.Stop()
  $rejected = $false
  try { & (Join-Path $fakeAi 'start-local.ps1') -ApiPort $port -WebPort ($port + 1) }
  catch { if ($_.Exception.Message -like '*Local database initialization failed*') { $rejected = $true } else { throw } }
  if (-not $rejected) { throw 'Startup did not stop after the migration command returned exit code 17.' }
  if ((Test-Path (Join-Path $fakeAi '.tmp/api.pid')) -or (Test-Path (Join-Path $fakeAi '.tmp/web.pid'))) { throw 'API or frontend process ownership was written after migration failure.' }
  Write-Host 'Startup failed fast on migration exit code 17 and launched neither API nor frontend.'
} finally {
  if (Test-Path -LiteralPath $fixture) { Remove-Item -LiteralPath $fixture -Recurse -Force }
}
