$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$dbRoot = Join-Path (Split-Path -Parent $root) 'GRP_DB'
$uiRoot = Join-Path (Split-Path -Parent $root) 'GRP_UI'
$python = Join-Path $root '.venv/Scripts/python.exe'
function Import-DotEnv([string]$path) {
  if (Test-Path -LiteralPath $path) {
    foreach ($line in Get-Content -LiteralPath $path) {
      if ($line -match '^\s*([^#=\s]+)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process') }
    }
  }
}
Import-DotEnv (Join-Path $root '.env')
$env:DATABASE_URL = [Environment]::GetEnvironmentVariable('DATABASE_URL', 'Process')
Push-Location $root
try { & $python -m pytest tests/test_workflow.py tests/test_api.py -p no:cacheprovider; if ($LASTEXITCODE -ne 0) { throw 'Backend tests failed.' } } finally { Pop-Location }
Import-DotEnv (Join-Path $dbRoot '.env')
$port = $env:POSTGRES_HOST_PORT
$env:GRP_TEST_DATABASE_URL = "postgresql://grp_app:$($env:APP_DB_PASSWORD)@127.0.0.1:$port/$($env:POSTGRES_DB)"
$env:GRP_MIGRATION_TEST_DATABASE_URL = "postgresql://grp_migration:$($env:MIGRATION_DB_PASSWORD)@127.0.0.1:$port/$($env:POSTGRES_DB)"
Push-Location $dbRoot
try { & $python -m unittest discover -s tests -v; if ($LASTEXITCODE -ne 0) { throw 'Database tests failed.' } } finally { Pop-Location }
Push-Location $uiRoot
try { npm run typecheck; if ($LASTEXITCODE -ne 0) { throw 'TypeScript check failed.' }; $env:EXPO_OFFLINE='1'; npm run e2e; if ($LASTEXITCODE -ne 0) { throw 'Browser integration tests failed.' } } finally { Pop-Location }
