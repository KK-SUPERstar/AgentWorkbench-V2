param(
  [string]$Exe = "G:\AgentWorkbench\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe",
  [string]$OutDir = "G:\AgentWorkbench\artifacts\migration\s2",
  [int]$BackendWaitSec = 90,
  [int]$UiReadyWaitSec = 40
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$env:AW_REPO_ROOT = "G:\AgentWorkbench"

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win32 {
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hwnd);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr hwnd, uint msg, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

[Win32]::SetProcessDPIAware() | Out-Null

function Get-ChildPids([int]$ParentPid) {
  $children = @()
  try {
    $all = Get-CimInstance Win32_Process -Filter "ParentProcessId=$ParentPid"
    foreach ($p in $all) {
      $children += @{ pid = $p.ProcessId; name = $p.Name }
      $children += Get-ChildPids $p.ProcessId
    }
  } catch { }
  return $children
}

$baseDir = Join-Path $env:LOCALAPPDATA "AgentWorkbench"
$backendFile = Join-Path $baseDir "runtime\backend.json"
$readyFile = Join-Path $baseDir "runtime\ui_ready.json"
foreach ($f in @($backendFile, $readyFile)) { if (Test-Path $f) { Remove-Item $f -Force } }

$proc = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -PassThru
"pid=$($proc.Id)" | Set-Content (Join-Path $OutDir "ui_pid.txt")

# 1) wait for the backend handshake written by the spawned python process
$handshake = $null
for ($i = 0; $i -lt $BackendWaitSec * 2; $i++) {
  Start-Sleep -Milliseconds 500
  if (Test-Path $backendFile) { $handshake = Get-Content $backendFile -Raw; break }
  $proc.Refresh(); if ($proc.HasExited) { break }
}

# 2) wait for the first Flutter frame marker
$uiReady = $null
for ($i = 0; $i -lt $UiReadyWaitSec * 2; $i++) {
  if (Test-Path $readyFile) { $uiReady = Get-Content $readyFile -Raw; break }
  Start-Sleep -Milliseconds 500
  $proc.Refresh(); if ($proc.HasExited) { break }
}

$hwnd = [IntPtr]::Zero
$proc.Refresh()
if (-not $proc.HasExited -and $proc.MainWindowHandle -ne 0) { $hwnd = $proc.MainWindowHandle }
$children = Get-ChildPids $proc.Id
$python = $children | Where-Object { $_.name -like "python*" }

# 3) wait until sessions are loaded, then capture the actual screen region (GPU surfaces do not appear in PrintWindow)
$shot = Join-Path $OutDir "s2_window_final.png"
for ($i = 0; $i -lt 30; $i++) {
  if (Test-Path $readyFile) { $uiReady = Get-Content $readyFile -Raw; if ($uiReady -match '"sessions_loaded":\s*true') { break } }
  Start-Sleep -Milliseconds 500
}
if ($hwnd -ne [IntPtr]::Zero) {
  Start-Sleep -Seconds 3
  [Win32]::SetForegroundWindow($hwnd) | Out-Null
  Start-Sleep -Milliseconds 800
  $rect = New-Object Win32+RECT
  [Win32]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
  $w = [Math]::Max($rect.Right - $rect.Left, 200)
  $h = [Math]::Max($rect.Bottom - $rect.Top, 200)
  $bmp = New-Object System.Drawing.Bitmap($w, $h)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($rect.Left, $rect.Top, 0, 0, (New-Object System.Drawing.Size($w, $h)))
  $g.Dispose()
  $bmp.Save($shot, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
}

# 4) graceful close and verify the backend tree is gone
$closed = $false
if ($hwnd -ne [IntPtr]::Zero) {
  [Win32]::SendMessage($hwnd, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
  for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Milliseconds 500
    $proc.Refresh()
    if ($proc.HasExited) { $closed = $true; break }
  }
}
Start-Sleep -Seconds 2
$backendGone = -not (Test-Path $backendFile)
$alive = @()
foreach ($p in $python) {
  if (Get-Process -Id $p.pid -ErrorAction SilentlyContinue) { $alive += $p.pid }
}

$result = [ordered]@{
  ui_pid = $proc.Id
  window_found = ($hwnd -ne [IntPtr]::Zero)
  backend_handshake = [bool]$handshake
  backend_port = if ($handshake) { (ConvertFrom-Json $handshake).port } else { $null }
  backend_pid = if ($handshake) { (ConvertFrom-Json $handshake).pid } else { $null }
  backend_python_child = [bool]$python
  ui_ready = [bool]$uiReady
  ui_ready_payload = if ($uiReady) { ConvertFrom-Json $uiReady } else { $null }
  screenshot = if (Test-Path $shot) { $shot } else { $null }
  screenshot_bytes = if (Test-Path $shot) { (Get-Item $shot).Length } else { 0 }
  closed_gracefully = $closed
  backend_json_removed = $backendGone
  python_child_alive_after_close = ($alive.Count -gt 0)
}
$result | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $OutDir "s2_result.json")
$result | ConvertTo-Json -Depth 6

if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
foreach ($p in $python) { Stop-Process -Id $p.pid -Force -ErrorAction SilentlyContinue }