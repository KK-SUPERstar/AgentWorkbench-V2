Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class W8 {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
}
'@
$env:AW_REPO_ROOT='G:\AgentWorkbench'
$env:AW_PYTHON='G:\AgentWorkbench\.venv\Scripts\python.exe'
if ($args[0] -eq 'off') { $env:AW_DISABLE_UIA='1' } else { Remove-Item Env:AW_DISABLE_UIA -ErrorAction SilentlyContinue }
$log = "G:\AgentWorkbench\.tmp-sem-$($args[0]).log"
Remove-Item $log -ErrorAction SilentlyContinue
$p = Start-Process -FilePath 'G:\AW-UIA\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe' -ArgumentList '--sem-probe' -WorkingDirectory 'G:\AgentWorkbench' -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.err"
Start-Sleep -Seconds 16
$p.Refresh(); if ($p.HasExited) { Write-Output "exited early"; Get-Content $log -ErrorAction SilentlyContinue | Select-String SEM_PROBE; exit }
[void][W8]::SetForegroundWindow($p.MainWindowHandle)
Start-Sleep -Milliseconds 600
$r = New-Object W8+RECT; [void][W8]::GetWindowRect($p.MainWindowHandle, [ref]$r)
$w=$r.R-$r.L; $h=$r.B-$r.T
$b = New-Object System.Drawing.Bitmap $w,$h; $g=[System.Drawing.Graphics]::FromImage($b); $g.CopyFromScreen($r.L,$r.T,0,0,$b.Size)
$b.Save("G:\AgentWorkbench\.tmp-sem-before.png",[System.Drawing.Imaging.ImageFormat]::Png); $g.Dispose(); $b.Dispose()
# click 新建会话
$cx=[int]($r.L+$w*0.834); $cy=[int]($r.T+$h*0.067)
[void][W8]::SetCursorPos($cx,$cy); Start-Sleep -Milliseconds 150
[W8]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 60; [W8]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero)
Start-Sleep -Seconds 3
$p.Refresh(); if ($p.HasExited) { Write-Output "CRASHED on click"; Get-Content $log | Select-String SEM_PROBE; exit }
$b2 = New-Object System.Drawing.Bitmap $w,$h; $g2=[System.Drawing.Graphics]::FromImage($b2); $g2.CopyFromScreen($r.L,$r.T,0,0,$b2.Size)
$b2.Save("G:\AgentWorkbench\.tmp-sem-after.png",[System.Drawing.Imaging.ImageFormat]::Png); $g2.Dispose(); $b2.Dispose()
# resize while dialog open
[void][W8]::SetWindowPos($p.MainWindowHandle,[IntPtr]::Zero,20,20,1250,780,0x0004)
Start-Sleep -Milliseconds 1200
$p.Refresh()
if ($p.HasExited) { Write-Output "CRASHED on resize-after-dialog exit=$($p.ExitCode)" } else { Write-Output "SURVIVED dialog+resize"; Stop-Process -Id $p.Id -Force }
Get-Content $log -ErrorAction SilentlyContinue | Select-String SEM_PROBE
