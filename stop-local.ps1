$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$dbRoot = Join-Path (Split-Path -Parent $root) 'GRP_DB'
$temp = Join-Path $root '.tmp'
foreach ($name in @('web','api')) {
  $pidFile = Join-Path $temp "$name.pid"
  if (Test-Path -LiteralPath $pidFile) {
    $processId = [int](Get-Content -LiteralPath $pidFile -Raw)
    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if ($process) { Stop-Process -Id $processId -Force }
    Remove-Item -LiteralPath $pidFile -Force
  }
}
& (Join-Path $dbRoot 'scripts/local-db.ps1') -Action stop
if ($LASTEXITCODE -ne 0) { throw 'Could not stop local PostgreSQL.' }
Write-Host 'Local GRP processes stopped. PostgreSQL data volume was retained.'
