param(
  [string]$Exe = "G:\AgentWorkbench\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe",
  [string]$OutDir = "G:\AgentWorkbench\artifacts\migration\s2\capture",
  [int]$WaitSec = 60
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$env:AW_REPO_ROOT = "G:\AgentWorkbench"

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Cap {
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern IntPtr FindWindow(string cls, string title);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

[Cap]::SetProcessDPIAware() | Out-Null
$fw = [Cap]::FindWindow($null, "Windows 安全中心警报")
if ($fw -ne [IntPtr]::Zero) { [Cap]::SendMessage($fw, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null }

$start = Get-Date
$readyFile = Join-Path $env:LOCALAPPDATA "AgentWorkbench\runtime\ui_ready.json"
$backendFile = Join-Path $env:LOCALAPPDATA "AgentWorkbench\runtime\backend.json"

$proc = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -PassThru

$payload = $null
for ($i = 0; $i -lt $WaitSec * 2; $i++) {
  Start-Sleep -Milliseconds 500
  if (Test-Path $readyFile) {
    $info = Get-Item $readyFile
    if ($info.LastWriteTime -gt $start) {
      $raw = Get-Content $readyFile -Raw
      if ($raw -match '"sessions_loaded":\s*true') { $payload = $raw; break }
    }
  }
  $proc.Refresh(); if ($proc.HasExited) { break }
}

$proc.Refresh()
$hwnd = if (-not $proc.HasExited) { $proc.MainWindowHandle } else { [IntPtr]::Zero }
$printOk = $false
if ($hwnd -ne [IntPtr]::Zero) {
  [Cap]::ShowWindow($hwnd, 9) | Out-Null
  [Cap]::SetWindowPos($hwnd, [IntPtr](-1), 40, 40, 1440, 900, 0x0040) | Out-Null
  Start-Sleep -Seconds 3
  $rect = New-Object Cap+RECT
  [Cap]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
  $w = [Math]::Max($rect.Right - $rect.Left, 200)
  $h = [Math]::Max($rect.Bottom - $rect.Top, 200)

  $bmp = New-Object System.Drawing.Bitmap($w, $h)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $hdc = $g.GetHdc()
  $printOk = [Cap]::PrintWindow($hwnd, $hdc, 2)
  $g.ReleaseHdc($hdc)
  $g.Dispose()
  $bmp.Save((Join-Path $OutDir "printwindow.png"), [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()

  $bmp2 = New-Object System.Drawing.Bitmap($w, $h)
  $g2 = [System.Drawing.Graphics]::FromImage($bmp2)
  $g2.CopyFromScreen($rect.Left, $rect.Top, 0, 0, (New-Object System.Drawing.Size($w, $h)))
  $g2.Dispose()
  $bmp2.Save((Join-Path $OutDir "screen.png"), [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp2.Dispose()

  [Cap]::SendMessage($hwnd, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
}
for ($i = 0; $i -lt 40; $i++) {
  Start-Sleep -Milliseconds 500
  $proc.Refresh(); if ($proc.HasExited) { break }
}

$result = [ordered]@{
  ui_pid = $proc.Id
  ui_ready_payload = if ($payload) { ConvertFrom-Json $payload } else { $null }
  window_found = ($hwnd -ne [IntPtr]::Zero)
  printwindow_ok = $printOk
  printwindow_bytes = if (Test-Path (Join-Path $OutDir "printwindow.png")) { (Get-Item (Join-Path $OutDir "printwindow.png")).Length } else { 0 }
  screen_bytes = if (Test-Path (Join-Path $OutDir "screen.png")) { (Get-Item (Join-Path $OutDir "screen.png")).Length } else { 0 }
  closed = $proc.HasExited
  backend_json_removed = -not (Test-Path $backendFile)
}
$result | ConvertTo-Json -Depth 6
if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }