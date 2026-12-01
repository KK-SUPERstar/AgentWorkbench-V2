Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class W5 {
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
}
'@
$exe = $args[0]
$doResize = $args[1]
$p = Start-Process -FilePath $exe -PassThru
Start-Sleep -Seconds 12
$p.Refresh()
if ($p.HasExited) { Write-Output "exited early $($p.ExitCode)"; exit }
Write-Output "started pid=$($p.Id) hwnd=$($p.MainWindowHandle)"
if ($doResize -eq 'resize') {
  [void][W5]::SetForegroundWindow($p.MainWindowHandle)
  for ($i=0; $i -lt 8; $i++) {
    $w = 900 + $i * 40; $h = 600 + $i * 30
    [void][W5]::SetWindowPos($p.MainWindowHandle, [IntPtr]::Zero, 40, 40, $w, $h, 0x0004)
    Start-Sleep -Milliseconds 700
    $p.Refresh()
    if ($p.HasExited) { Write-Output "CRASHED at resize $i exit=$($p.ExitCode)"; exit }
  }
  Write-Output "SURVIVED resize"
} else {
  Start-Sleep -Seconds 20
  $p.Refresh()
  if ($p.HasExited) { Write-Output "CRASHED idle exit=$($p.ExitCode)" } else { Write-Output "SURVIVED idle"; Stop-Process -Id $p.Id -Force }
}
