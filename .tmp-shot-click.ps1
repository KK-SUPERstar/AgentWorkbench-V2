Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class W4 {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
}
'@
$env:AW_REPO_ROOT='G:\AgentWorkbench'
$env:AW_PYTHON='G:\AgentWorkbench\.venv\Scripts\python.exe'
$mode = $args[0]
if ($mode -eq 'off') { $env:AW_DISABLE_UIA='1' } else { Remove-Item Env:AW_DISABLE_UIA -ErrorAction SilentlyContinue }
$p = Start-Process -FilePath 'G:\AW-UIA\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe' -WorkingDirectory 'G:\AgentWorkbench' -PassThru
Start-Sleep -Seconds 15
$p.Refresh()
if ($p.HasExited) { Write-Output "exited early $($p.ExitCode)"; exit }
[void][W4]::SetForegroundWindow($p.MainWindowHandle)
Start-Sleep -Milliseconds 500
$r = New-Object W4+RECT
[void][W4]::GetWindowRect($p.MainWindowHandle, [ref]$r)
$w = $r.R - $r.L; $h = $r.B - $r.T
$bmp = New-Object System.Drawing.Bitmap $w, $h
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($r.L, $r.T, 0, 0, $bmp.Size)
$out = "G:\AgentWorkbench\.tmp-shot-$mode.png"
$bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
Write-Output "shot=$out size=${w}x${h} pid=$($p.Id)"
# optional click at fraction
if ($args[1]) {
  $fx, $fy = $args[1].Split(',')
  $cx = [int]($r.L + $w * [double]$fx); $cy = [int]($r.T + $h * [double]$fy)
  [void][W4]::SetCursorPos($cx, $cy); Start-Sleep -Milliseconds 150
  [W4]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 60
  [W4]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
  Start-Sleep -Seconds 4
  $p.Refresh()
  if ($p.HasExited) { Write-Output "CRASHED after click at $cx,$cy exit=$($p.ExitCode)" } else { Write-Output "SURVIVED click" }
}
if (-not $p.HasExited -and $args[2] -eq 'kill') { Stop-Process -Id $p.Id -Force }
