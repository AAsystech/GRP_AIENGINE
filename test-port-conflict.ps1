param([int]$ApiPort = 8765)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Python environment is required for this port-conflict test.' }
if ($ApiPort -lt 1 -or $ApiPort -gt 65535) { throw 'Test API port must be in 1..65535.' }
if (Get-NetTCPConnection -State Listen -LocalPort $ApiPort -ErrorAction SilentlyContinue) { throw "Test port $ApiPort is already in use; choose another unused port." }
$listener = Start-Process -FilePath $python -ArgumentList @('-m','http.server',"$ApiPort",'--bind','127.0.0.1') -WindowStyle Hidden -PassThru
$rejected = $false
try {
  $deadline = (Get-Date).AddSeconds(5)
  do { Start-Sleep -Milliseconds 100 } until ((Get-NetTCPConnection -State Listen -LocalPort $ApiPort -ErrorAction SilentlyContinue) -or (Get-Date) -gt $deadline)
  if (-not (Get-NetTCPConnection -State Listen -LocalPort $ApiPort -ErrorAction SilentlyContinue)) { throw 'The controlled local listener did not bind.' }
  try {
    & (Join-Path $root 'start-local.ps1') -ApiPort $ApiPort -SkipWeb
  } catch {
    if ($_.Exception.Message -like '*occupied by an unrelated process*') { $rejected = $true } else { throw }
  }
  if (-not $rejected) { throw 'Startup did not reject the occupied API port.' }
  Write-Host "Startup safely rejected occupied API port $ApiPort without replacing a PID file or terminating the listener."
} finally {
  Stop-Process -Id $listener.Id -Force -ErrorAction SilentlyContinue
}
