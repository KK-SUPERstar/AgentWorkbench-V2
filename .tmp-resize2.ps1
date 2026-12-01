Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class W6 {
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
}
'@
$env:AW_REPO_ROOT='G:\AgentWorkbench'
$env:AW_PYTHON='G:\AgentWorkbench\.venv\Scripts\python.exe'
if ($args[0] -eq 'off') { $env:AW_DISABLE_UIA='1' } else { Remove-Item Env:AW_DISABLE_UIA -ErrorAction SilentlyContinue }
$p = Start-Process -FilePath 'G:\AW-UIA\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe' -WorkingDirectory 'G:\AgentWorkbench' -PassThru
Start-Sleep -Seconds 15
$p.Refresh()
if ($p.HasExited) { Write-Output "exited early $($p.ExitCode)"; exit }
[void][W6]::SetForegroundWindow($p.MainWindowHandle)
for ($i=0; $i -lt 8; $i++) {
  $w = 1200 + $i * 40; $h = 760 + $i * 20
  [void][W6]::SetWindowPos($p.MainWindowHandle, [IntPtr]::Zero, 30, 30, $w, $h, 0x0004)
  Start-Sleep -Milliseconds 800
  $p.Refresh()
  if ($p.HasExited) { Write-Output "CRASHED at resize $i exit=$($p.ExitCode)" ; exit }
}
Write-Output "SURVIVED resize"
Start-Sleep -Seconds 3
$p.Refresh()
if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force }
