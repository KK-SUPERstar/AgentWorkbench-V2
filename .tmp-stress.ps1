Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class W7 {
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
$p = Start-Process -FilePath 'G:\AW-UIA\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe' -WorkingDirectory 'G:\AgentWorkbench' -PassThru
Start-Sleep -Seconds 15
$p.Refresh(); if ($p.HasExited) { Write-Output "exited early"; exit }
[void][W7]::SetForegroundWindow($p.MainWindowHandle)
Start-Sleep -Milliseconds 600
function Shot($name) {
  $r = New-Object W7+RECT; [void][W7]::GetWindowRect($p.MainWindowHandle, [ref]$r)
  $w = $r.R-$r.L; $h = $r.B-$r.T
  $b = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($b); $g.CopyFromScreen($r.L,$r.T,0,0,$b.Size)
  $b.Save("G:\AgentWorkbench\.tmp-stress-$name.png",[System.Drawing.Imaging.ImageFormat]::Png); $g.Dispose(); $b.Dispose()
  return @($r,$w,$h)
}
$r,$w,$h = Shot '0'
$pts = @('0.11,0.30','0.11,0.55','0.55,0.30','0.834,0.067','0.02,0.85','0.35,0.95','0.55,0.75','0.11,0.72','0.90,0.05','0.30,0.30')
$i = 0
foreach ($pt in $pts) {
  $fx,$fy = $pt.Split(','); $cx=[int]($r.L+$w*[double]$fx); $cy=[int]($r.T+$h*[double]$fy)
  [void][W7]::SetCursorPos($cx,$cy); Start-Sleep -Milliseconds 120
  [W7]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 50
  [W7]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 900
  $p.Refresh(); $i++
  if ($p.HasExited) { Write-Output "CRASHED after click #$i ($pt) exit=$($p.ExitCode)"; exit }
  Shot "click$i" | Out-Null
}
Write-Output "survived $i clicks"
for ($k=0; $k -lt 10; $k++) {
  $nw = 1000 + $k*35; $nh = 700 + $k*18
  [void][W7]::SetWindowPos($p.MainWindowHandle,[IntPtr]::Zero,20,20,$nw,$nh,0x0004); Start-Sleep -Milliseconds 600
  $p.Refresh(); if ($p.HasExited) { Write-Output "CRASHED at resize $k exit=$($p.ExitCode)"; exit }
}
Write-Output "survived 10 resizes"
Shot 'final' | Out-Null
Stop-Process -Id $p.Id -Force
