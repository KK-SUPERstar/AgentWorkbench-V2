# CGC 离线安装（Windows，PowerShell）—— T5 部署工程化
# 用法：powershell -ExecutionPolicy Bypass -File scripts\install_cgc_offline.ps1
param(
  [string]$VenvDir = "$env:LOCALAPPDATA\AgentWorkbench\tools\cgc-venv",
  [string]$PythonExe = "G:\AgentWorkbench\.venv\Scripts\python.exe",
  [switch]$SkipGrammar
)

$ErrorActionPreference = "Stop"
$grammarUrl = "https://github.com/xberg-io/tree-sitter-language-pack/releases/download/v1.29.0/parsers-windows-x86_64.tar.zst"
$grammarCache = Join-Path $env:LOCALAPPDATA "tree-sitter-language-pack\v1.29.0\libs"

Write-Host "== 1/5 创建独立 venv =="
if (-not (Test-Path (Join-Path $VenvDir "Scripts\python.exe"))) {
    & $PythonExe -m venv $VenvDir
}
$cgPy = Join-Path $VenvDir "Scripts\python.exe"

Write-Host "== 2/5 安装锁定依赖 =="
& $cgPy -m pip install --disable-pip-version-check `
    "codegraphcontext==0.6.13" "kuzu==0.11.3" "ladybug==0.19.1" "falkorDB==1.2.0" `
    "tree-sitter==0.25.2" "tree-sitter-languages==1.10.2" "zstandard==0.25.0"

Write-Host "== 3/5 下载 grammar 归档 =="
if (-not $SkipGrammar) {
    $archive = Join-Path $env:TEMP "cgc-grammar.tar.zst"
    Invoke-WebRequest -Uri $grammarUrl -OutFile $archive -TimeoutSec 600 -UseBasicParsing
    $hash = (Get-FileHash -Path $archive -Algorithm SHA256).Hash
    Write-Host "SHA-256: $hash"
    $hash | Out-File (Join-Path (Split-Path $MyInvocation.MyCommand.Path -Parent) "..\docs\canvas\v2\grammar.sha256") -Encoding ascii
    Write-Host "== 4/5 解压到缓存目录 =="
    New-Item -ItemType Directory -Force -Path $grammarCache | Out-Null
    & $cgPy -c "import zstandard, tarfile, sys; f=open(sys.argv[1],'rb'); d=zstandard.ZstdDecompressor(); tarfile.open(fileobj=d.stream_reader(f),mode='r|').extractall(sys.argv[2]); print('grammar extracted')" $archive $grammarCache
}

Write-Host "== 5/5 自检 =="
$cgc = Join-Path $VenvDir "Scripts\cgc.exe"
& $cgc --version
if ($LASTEXITCODE -ne 0) { throw "cgc --version 失败" }
& $cgc context list
Write-Host "DONE: $VenvDir"