# CGC grammar 启动前兼容性检测（T5）——用法：
#   powershell -ExecutionPolicy Bypass -File scripts\check_cgc_grammar.ps1
# 退出码：0 = 就绪；2 = 缺失/不兼容（附安装指引）。
$ErrorActionPreference = "Stop"
$cgcExe = Join-Path $env:LOCALAPPDATA "AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
$venvPy = Join-Path $env:LOCALAPPDATA "AgentWorkbench\tools\cgc-venv\Scripts\python.exe"

if (-not (Test-Path $cgcExe)) {
    Write-Host "MISSING cgc.exe: $cgcExe"
    Write-Host "Run: powershell -ExecutionPolicy Bypass -File scripts\install_cgc_offline.ps1"
    exit 2
}

& $cgcExe --version 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "cgc --version failed"
    exit 2
}

$probe = Join-Path $PSScriptRoot "cgc_grammar_probe.py"
& $venvPy $probe
if ($LASTEXITCODE -ne 0) {
    Write-Host "grammar missing/incompatible - run install_cgc_offline.ps1 (downloads parsers-windows-x86_64.tar.zst v1.29.0, SHA-256 verified)"
    exit 2
}

$lockFile = Join-Path $PSScriptRoot "..\docs\canvas\v2\grammar.sha256"
if (Test-Path $lockFile) {
    $expected = (Get-Content $lockFile).Trim()
    $archive = Get-ChildItem $env:TEMP -Filter "cgc-grammar*.tar.zst" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($archive) {
        $actual = (Get-FileHash $archive.FullName -Algorithm SHA256).Hash.ToLower()
        if ($actual -ne $expected.ToLower()) {
            Write-Host "SHA-256 MISMATCH: expected $expected got $actual"
            exit 2
        }
        Write-Host "SHA-256 verified: $actual"
    }
}
Write-Host "CGC grammar READY"
exit 0