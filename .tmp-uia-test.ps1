Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class W {
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
}
'@
$env:AW_REPO_ROOT='G:\AgentWorkbench'
$env:AW_PYTHON='G:\AgentWorkbench\.venv\Scripts\python.exe'
$p = Start-Process -FilePath "G:\AgentWorkbench\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe" -WorkingDirectory "G:\AgentWorkbench" -PassThru
Start-Sleep -Seconds 14
$p.Refresh()
if ($p.HasExited) { Write-Output "exited before test: $($p.ExitCode)"; exit }
Write-Output "pid=$($p.Id) hwnd=$($p.MainWindowHandle)"
$root = [System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
Start-Sleep -Seconds 2
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
Write-Output "uia descendants=$($all.Count)"
for ($i=0; $i -lt 6; $i++) {
  $p.Refresh(); if ($p.HasExited) { break }
  $w = 1200 + ($i % 2) * 60
  [void][W]::SetWindowPos($p.MainWindowHandle, [IntPtr]::Zero, 40, 40, $w, 800, 0x0004)
  Start-Sleep -Milliseconds 700
}
Start-Sleep -Seconds 3
$p.Refresh()
if ($p.HasExited) {
  Write-Output "CRASHED exit=$($p.ExitCode) (0x{0:X})" -f $p.ExitCode
} else {
  $all2 = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
  Write-Output "SURVIVED uia descendants=$($all2.Count)"
}
