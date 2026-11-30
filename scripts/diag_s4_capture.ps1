param(
  [Parameter(Mandatory = $true)][string]$Exe,
  [Parameter(Mandatory = $true)][string]$Root,
  [Parameter(Mandatory = $true)][string]$Out,
  [string]$Label = "diag",
  [int]$Page = 2,
  [string]$Capture = ""
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $Out | Out-Null
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class DCap {
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
[DCap]::SetProcessDPIAware() | Out-Null

$env:AW_BASE_DIR = $Root
$runtime = Join-Path $Root "runtime"
$readyFile = Join-Path $runtime "ui_ready.json"
$backendFile = Join-Path $runtime "backend.json"
if (Test-Path $readyFile) { [System.IO.File]::Delete($readyFile) }
if (Test-Path $backendFile) { [System.IO.File]::Delete($backendFile) }

$uiArgs = @("--page=$Page")
if ($Capture -ne "") { $uiArgs += "--capture=$Capture" }
$proc = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -ArgumentList $uiArgs -PassThru
$deadline = (Get-Date).AddSeconds(45)
$ready = $null
while ((Get-Date) -lt $deadline) {
  if (Test-Path $readyFile) {
    try {
      $candidate = Get-Content $readyFile -Raw | ConvertFrom-Json
      if ($candidate.pid -eq $proc.Id -and $candidate.sessions_loaded -eq $true) { $ready = $candidate; break }
      if ($candidate.pid -eq $proc.Id) { $ready = $candidate }
    } catch { }
  }
  Start-Sleep -Milliseconds 400
}

$readyAtReturn = $ready
Start-Sleep -Seconds 3
$proc.Refresh()
$hwnd = $proc.MainWindowHandle
$result = [ordered]@{
  label = $Label
  exe = $Exe
  ui_pid = $proc.Id
  hwnd = "$hwnd"
  ready_when_returned = $readyAtReturn
  ready_after_3s = if (Test-Path $readyFile) { (Get-Content $readyFile -Raw | ConvertFrom-Json) } else { $null }
  screenshot = $null
  screenshot_bytes = 0
}

if ($hwnd -ne [IntPtr]::Zero) {
  [DCap]::ShowWindow($hwnd, 9) | Out-Null
  [DCap]::SetWindowPos($hwnd, [IntPtr](-1), 40, 40, 1440, 900, 0x0040) | Out-Null
  Start-Sleep -Seconds 3
  $rect = New-Object DCap+RECT
  [DCap]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
  $w = [Math]::Max($rect.Right - $rect.Left, 200)
  $h = [Math]::Max($rect.Bottom - $rect.Top, 200)
  $bmp = New-Object System.Drawing.Bitmap($w, $h)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($rect.Left, $rect.Top, 0, 0, (New-Object System.Drawing.Size($w, $h)))
  $g.Dispose()
  $path = Join-Path $Out ("$Label-screen.png")
  $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
  $result.screenshot = $path
  $result.screenshot_bytes = (Get-Item $path).Length

  $bmp2 = New-Object System.Drawing.Bitmap($w, $h)
  $g2 = [System.Drawing.Graphics]::FromImage($bmp2)
  $hdc = $g2.GetHdc()
  [DCap]::PrintWindow($hwnd, $hdc, 2) | Out-Null
  $g2.ReleaseHdc($hdc)
  $g2.Dispose()
  $path2 = Join-Path $Out ("$Label-printwindow.png")
  $bmp2.Save($path2, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp2.Dispose()
  $result.printwindow = $path2
  $result.printwindow_bytes = (Get-Item $path2).Length
}

[DCap]::SendMessage($hwnd, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
$deadline = (Get-Date).AddSeconds(20)
while ((Get-Date) -lt $deadline) { $proc.Refresh(); if ($proc.HasExited) { break }; Start-Sleep -Milliseconds 400 }
if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
$result.ui_exited = $proc.HasExited
$result | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $Out "$Label.json") -Encoding UTF8
$result | ConvertTo-Json -Depth 6