param([int]$ApiPort = 8000, [int]$WebPort = 8081, [switch]$KeepDatabase)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$workspace = Split-Path -Parent $root
$dbRoot = Join-Path $workspace 'GRP_DB'
$temp = Join-Path $root '.tmp'
if ($ApiPort -lt 1 -or $ApiPort -gt 65535 -or $WebPort -lt 1 -or $WebPort -gt 65535) { throw 'API and web ports must be in the range 1..65535.' }
$apiName = if ($ApiPort -eq 8000) { 'api' } else { "api-$ApiPort" }
$webName = if ($WebPort -eq 8081) { 'web' } else { "web-$WebPort" }
$workerName = 'worker'
$webCli = Join-Path $workspace 'GRP_UI/node_modules/expo/bin/cli'
$services = @(
  @{ Name = $webName; Expected = "$webCli*--port $WebPort" },
  @{ Name = $workerName; Expected = 'grp_app.workers.grievance_worker' },
  @{ Name = $apiName; Expected = "grp_app.main:app*--port $ApiPort" }
)
foreach ($service in $services) {
  $pidFile = Join-Path $temp "$($service.Name).pid"
  if (-not (Test-Path -LiteralPath $pidFile)) { continue }
  $id = 0
  if (-not [int]::TryParse((Get-Content -LiteralPath $pidFile -Raw).Trim(), [ref]$id)) { throw "Invalid process ownership file: $pidFile" }
  $process = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue
  if (-not $process) { Remove-Item -LiteralPath $pidFile -Force; continue }
  if (-not $process.CommandLine -or $process.CommandLine -notlike "*$($service.Expected)*") {
    Write-Warning "PID $id in $pidFile now belongs to another process. It was left running and the ownership file was preserved."
    continue
  }
  if ($service.Name -eq $apiName) {
    # Uvicorn's reloader owns a Python worker. Stop only direct Python children
    # after validating the recorded reloader, before stopping the parent.
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $id" -ErrorAction SilentlyContinue
    foreach ($child in $children) {
      if ($child.Name -in @('python.exe','pythonw.exe') -and $child.CommandLine -like '*multiprocessing.spawn*') {
        Stop-Process -Id $child.ProcessId -Force -ErrorAction SilentlyContinue
      }
    }
  }
  Stop-Process -Id $id -Force
  $deadline = (Get-Date).AddSeconds(5)
  do { Start-Sleep -Milliseconds 100; $remaining = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue } until (-not $remaining -or (Get-Date) -gt $deadline)
  if ($remaining) { throw "Owned $($service.Name) process $id did not stop." }
  Remove-Item -LiteralPath $pidFile -Force
}
if (-not $KeepDatabase) {
  & (Join-Path $dbRoot 'scripts/local-db.ps1') -Action stop
  if ($LASTEXITCODE -ne 0) { throw 'Could not stop local PostgreSQL.' }
}
Write-Host 'Selected owned local GRP processes stopped. PostgreSQL volume data is retained.'
