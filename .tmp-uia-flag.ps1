Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class W3 {
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
}
'@
$env:AW_REPO_ROOT='G:\AgentWorkbench'
$env:AW_PYTHON='G:\AgentWorkbench\.venv\Scripts\python.exe'
if ($args[0] -eq 'off') { $env:AW_DISABLE_UIA='1' } else { Remove-Item Env:AW_DISABLE_UIA -ErrorAction SilentlyContinue }
$exe = 'G:\AW-UIA\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe'
$p = Start-Process -FilePath $exe -WorkingDirectory 'G:\AgentWorkbench' -PassThru
Start-Sleep -Seconds 15
$p.Refresh()
if ($p.HasExited) { Write-Output ("[{0}] exited before test: {1}" -f $args[0], $p.ExitCode); exit }
Write-Output ("[{0}] pid={1}" -f $args[0], $p.Id)
$root = [System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
Start-Sleep -Seconds 2
$n = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition).Count
Write-Output ("[{0}] uia descendants={1}" -f $args[0], $n)
for ($i=0; $i -lt 8; $i++) {
  $p.Refresh(); if ($p.HasExited) { break }
  [void][W3]::SetWindowPos($p.MainWindowHandle, [IntPtr]::Zero, 40, 40, (1200 + ($i % 2) * 80), 800, 0x0004)
  Start-Sleep -Milliseconds 700
}
Start-Sleep -Seconds 3
$p.Refresh()
if ($p.HasExited) { Write-Output ("[{0}] CRASHED exit={1}" -f $args[0], $p.ExitCode) }
else { Write-Output ("[{0}] SURVIVED" -f $args[0]); Stop-Process -Id $p.Id -Force }
