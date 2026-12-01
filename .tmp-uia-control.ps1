Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class W2 {
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
}
'@
$env:AW_REPO_ROOT='G:\AgentWorkbench'
$env:AW_PYTHON='G:\AgentWorkbench\.venv\Scripts\python.exe'
$p = Start-Process -FilePath "G:\AgentWorkbench\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe" -WorkingDirectory "G:\AgentWorkbench" -PassThru
Start-Sleep -Seconds 14
$p.Refresh()
if ($p.HasExited) { Write-Output "exited early: $($p.ExitCode)"; exit }
Write-Output "pid=$($p.Id) (no UIA attach)"
for ($i=0; $i -lt 6; $i++) {
  $p.Refresh(); if ($p.HasExited) { break }
  $w = 1200 + ($i % 2) * 60
  [void][W2]::SetWindowPos($p.MainWindowHandle, [IntPtr]::Zero, 40, 40, $w, 800, 0x0004)
  Start-Sleep -Milliseconds 700
}
Start-Sleep -Seconds 3
$p.Refresh()
if ($p.HasExited) { Write-Output ("CRASHED exit={0}" -f $p.ExitCode) } else { Write-Output "SURVIVED"; Stop-Process -Id $p.Id -Force }
