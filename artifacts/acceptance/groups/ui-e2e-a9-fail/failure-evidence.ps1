# A9 failure-three-state evidence: kill backend mid-run -> group page shows error+retry -> restart backend -> recovers
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Native2 {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern IntPtr SendMessageW(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

function Capture-Window([IntPtr]$hWnd, [string]$path) {
  $rect = New-Object Native2+RECT
  [Native2]::GetWindowRect($hWnd, [ref]$rect) | Out-Null
  $w = $rect.Right - $rect.Left
  $h = $rect.Bottom - $rect.Top
  $bmp = New-Object System.Drawing.Bitmap($w, $h)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen([int]$rect.Left, [int]$rect.Top, 0, 0, (New-Object System.Drawing.Size($w, $h)))
  $g.Dispose()
  $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
  return "$path ($w x $h)"
}

function Send-Click([IntPtr]$hWnd, [int]$x, [int]$y) {
  $lParam = [IntPtr](($y -shl 16) -bor $x)
  [Native2]::SendMessageW($hWnd, 0x0201, [IntPtr]1, $lParam) | Out-Null
  Start-Sleep -Milliseconds 60
  [Native2]::SendMessageW($hWnd, 0x0222, [IntPtr]0, $lParam) | Out-Null
}

$cap = 'G:\AW-GROUP\artifacts\acceptance\groups\ui-e2e-a9-fail\captures'
New-Item $cap -ItemType Directory -Force | Out-Null

$env:AW_BASE_DIR = 'G:\AW-GROUP\artifacts\acceptance\groups\ui-e2e-a9-fail\appdata'
$env:AW_REPO_ROOT = 'G:\AW-GROUP'
$env:AW_PYTHON = 'G:\AgentWorkbench\.venv\Scripts\python.exe'
$exe = 'G:\AW-GROUP\frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe'
$proc = Start-Process $exe -ArgumentList '--page=5' -PassThru
Write-Host "launched pid=$($proc.Id)"

$handshake = 'G:\AW-GROUP\artifacts\acceptance\groups\ui-e2e-a9-fail\appdata\runtime\backend.json'
$deadline = (Get-Date).AddSeconds(90)
while (-not (Test-Path $handshake) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
$hwnd = [IntPtr]::Zero
$deadline = (Get-Date).AddSeconds(60)
while ($hwnd -eq [IntPtr]::Zero -and (Get-Date) -lt $deadline) {
  Start-Sleep -Seconds 2
  $p = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
  if ($p -and $p.MainWindowHandle -ne 0) { $hwnd = $p.MainWindowHandle }
}
Write-Host "window hwnd=$hwnd"
Start-Sleep -Seconds 8

[Native2]::SetForegroundWindow($hwnd) | Out-Null
Start-Sleep -Seconds 1
Capture-Window $hwnd "$cap\01-group-page-loads.png" | Write-Host

# 2) 杀掉后端进程（app 拉起的 api.server python）
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*agent_workbench.api.server*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Write-Host "backend killed"

# 3) 等 UI 健康探测发现 down（healthInterval=5s）+ 渲染 banner
Start-Sleep -Seconds 9
Capture-Window $hwnd "$cap\02-backend-down-error-retry.png" | Write-Host

# 4) 点「重启后端」（banner 右侧按钮：client ≈ (1350, 95)，固定坐标）
Send-Click $hwnd 1350 95
Write-Host "restart clicked"

# 5) 等后端重启 + 群组恢复（restart: shutdown+start+handshake+health）
Start-Sleep -Seconds 25
Capture-Window $hwnd "$cap\03-recovered-after-restart.png" | Write-Host

Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
Write-Host "done"
