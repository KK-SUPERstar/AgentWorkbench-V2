param(
  [int]$Port = 8765,
  [switch]$Background,
  [switch]$NoBrowser,
  [string]$DataDir = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$dist = Join-Path $root "web\dist"

if (-not (Test-Path $python)) {
  throw "Python venv not found: $python"
}
if (-not (Test-Path (Join-Path $dist "index.html"))) {
  $npm = Get-Command npm -ErrorAction SilentlyContinue
  if (-not $npm) { throw "web/dist missing and npm not found; build web/ manually" }
  Push-Location (Join-Path $root "web")
  try { & npm run build } finally { Pop-Location }
  if ($LASTEXITCODE -ne 0) { throw "web build failed" }
}

$arguments = @("-m", "agent_workbench.web", "--port", $Port)
if ($Background) { $arguments += "--background" }
if ($NoBrowser) { $arguments += "--no-browser" }
if ($DataDir) { $arguments += @("--data-dir", $DataDir) }

& $python @arguments
exit $LASTEXITCODE
