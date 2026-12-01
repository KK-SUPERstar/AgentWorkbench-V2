# A11 screenshot: launch app on workbench page, capture via CopyFromScreen
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Native3 {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

function Capture-Window([IntPtr]$hWnd, [string]$path) {
  $rect = New-Object Native3+RECT
  [Native3]::GetWindowRect($hWnd, [ref]$rect) | Out-Null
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

$cap = 'G:\AW-GROUP\artifacts\acceptance\groups\ui-e2e-a11\captures'
New-Item $cap -ItemType Directory -Force | Out-Null

$env:AW_BASE_DIR = 'G:\AW-GROUP\artifacts\acceptance\groups\ui-e2e-a9\appdata'
$env:AW_REPO_ROOT = 'G:\AW-GROUP'
$env:AW_PYTHON = 'G:\AgentWorkbench\.venv\Scripts\python.exe'
$exe = 'G:\AW-GROUP\frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe'
$proc = Start-Process $exe -ArgumentList '--page=0' -PassThru
Write-Host "launched pid=$($proc.Id)"

$h = 'G:\AW-GROUP\artifacts\acceptance\groups\ui-e2e-a9\appdata\runtime\backend.json'
$deadline = (Get-Date).AddSeconds(90)
while (-not (Test-Path $h) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
$hwnd = [IntPtr]::Zero
$deadline = (Get-Date).AddSeconds(60)
while ($hwnd -eq [IntPtr]::Zero -and (Get-Date) -lt $deadline) {
  Start-Sleep -Seconds 2
  $p = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
  if ($p -and $p.MainWindowHandle -ne 0) { $hwnd = $p.MainWindowHandle }
}
Write-Host "window hwnd=$hwnd"
Start-Sleep -Seconds 10

[Native3]::SetForegroundWindow($hwnd) | Out-Null
Start-Sleep -Seconds 2
Capture-Window $hwnd "$cap\page0-workbench.png" | Write-Host

Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
Write-Host "done"
