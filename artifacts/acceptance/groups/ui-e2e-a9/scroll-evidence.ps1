# A9 scroll evidence v3: real desktop app + direct window messages + CopyFromScreen capture
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Native {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern IntPtr SendMessageW(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

function Capture-Window([IntPtr]$hWnd, [string]$path) {
  $rect = New-Object Native+RECT
  [Native]::GetWindowRect($hWnd, [ref]$rect) | Out-Null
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

function Send-Wheel([IntPtr]$hWnd, [int]$notches) {
  $x = 720
  $y = 400
  for ($i = 0; $i -lt $notches; $i++) {
    $wParam = [IntPtr]120
    $lParam = [IntPtr](($y -shl 16) -bor $x)
    [Native]::SendMessageW($hWnd, 0x020A, $wParam, $lParam) | Out-Null
    Start-Sleep -Milliseconds 15
  }
}

function Send-Click([IntPtr]$hWnd, [int]$x, [int]$y) {
  $lParam = [IntPtr](($y -shl 16) -bor $x)
  [Native]::SendMessageW($hWnd, 0x0201, [IntPtr]1, $lParam) | Out-Null
  Start-Sleep -Milliseconds 60
  [Native]::SendMessageW($hWnd, 0x0222, [IntPtr]0, $lParam) | Out-Null
}

$cap = 'G:\AW-GROUP\artifacts\acceptance\groups\ui-e2e-a9\captures'
New-Item $cap -ItemType Directory -Force | Out-Null

$env:AW_BASE_DIR = 'G:\AW-GROUP\artifacts\acceptance\groups\ui-e2e-a9\appdata'
$env:AW_REPO_ROOT = 'G:\AW-GROUP'
$env:AW_PYTHON = 'G:\AgentWorkbench\.venv\Scripts\python.exe'
$exe = 'G:\AW-GROUP\frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe'
$proc = Start-Process $exe -ArgumentList '--page=0' -PassThru
Write-Host "launched pid=$($proc.Id)"

$handshake = 'G:\AW-GROUP\artifacts\acceptance\groups\ui-e2e-a9\appdata\runtime\backend.json'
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

[Native]::SetForegroundWindow($hwnd) | Out-Null
Start-Sleep -Seconds 1
Capture-Window $hwnd "$cap\01-initial-bottom-stuck.png" | Write-Host

Send-Wheel $hwnd 400
Start-Sleep -Seconds 2
Capture-Window $hwnd "$cap\02-scrolled-top-jump-latest-visible.png" | Write-Host

Send-Click $hwnd 720 765
Start-Sleep -Seconds 2
Capture-Window $hwnd "$cap\03-back-to-bottom.png" | Write-Host

Send-Click $hwnd 720 780
Start-Sleep -Seconds 2
Capture-Window $hwnd "$cap\03b-back-to-bottom-confirm.png" | Write-Host

Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
Write-Host "done"
