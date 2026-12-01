# 盯 A 线交接：每 15 秒比对一次信箱与 A 的 HEAD，变化追加到 .events.log
# 用法：pwsh -NoProfile -File G:\AgentWorkbench\scripts\watch_handoff.ps1
# 停止：结束该 pwsh 进程，或删除 .handoff\.watch-stop

$ErrorActionPreference = 'SilentlyContinue'
$root    = 'G:\AgentWorkbench'
$inbox   = Join-Path $root '.handoff\A-to-B'
$outbox  = Join-Path $root '.handoff\B-to-A'
$log     = Join-Path $root '.handoff\.events.log'
$stop    = Join-Path $root '.handoff\.watch-stop'
$aTree   = 'G:\AW-GROUP'
$gitDir  = 'C:\Program Files\Git\cmd'

New-Item -ItemType Directory -Force -Path $inbox, $outbox | Out-Null

function Write-Event([string]$kind, [string]$detail) {
    $line = @{ at = (Get-Date).ToString('o'); kind = $kind; detail = $detail } | ConvertTo-Json -Compress
    Add-Content -LiteralPath $log -Value $line -Encoding utf8
}

function Get-AHead {
    if (-not (Test-Path (Join-Path $aTree '.git'))) { return '' }
    $env:PATH = "$gitDir;C:\Windows\System32;" + $env:PATH
    (git -C $aTree rev-parse --short HEAD 2>$null | Out-String).Trim()
}

Write-Event 'watch-start' "pid=$PID"

$seenFiles = @{}
Get-ChildItem -LiteralPath $inbox -File | ForEach-Object { $seenFiles[$_.Name] = $_.LastWriteTimeUtc.Ticks }
$aHead = Get-AHead
Write-Event 'baseline' "files=$($seenFiles.Count) a_head=$aHead"

while (-not (Test-Path $stop)) {
    Start-Sleep -Seconds 15

    Get-ChildItem -LiteralPath $inbox -File | ForEach-Object {
        $ticks = $_.LastWriteTimeUtc.Ticks
        if (-not $seenFiles.ContainsKey($_.Name)) {
            $seenFiles[$_.Name] = $ticks
            Write-Event 'new-handoff' $_.Name
        } elseif ($seenFiles[$_.Name] -ne $ticks) {
            $seenFiles[$_.Name] = $ticks
            Write-Event 'updated-handoff' $_.Name
        }
    }

    $now = Get-AHead
    if ($now -and $now -ne $aHead) {
        Write-Event 'a-new-commit' "$aHead -> $now"
        $aHead = $now
    }
}

Write-Event 'watch-stop' "pid=$PID"
Remove-Item -LiteralPath $stop -Force
