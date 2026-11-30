param(
  [string]$Exe = "G:\AgentWorkbench\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe"
)

$ErrorActionPreference = "Stop"
$env:AW_REPO_ROOT = "G:\AgentWorkbench"

Add-Type @"
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class Tree {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr parent, EnumProc cb, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder sb, int max);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  public static List<string> Describe(IntPtr parent) {
    var rows = new List<string>();
    EnumChildWindows(parent, (h, l) => {
      var sb = new StringBuilder(256);
      GetClassName(h, sb, 256);
      RECT wr; GetWindowRect(h, out wr);
      RECT cr; GetClientRect(h, out cr);
      rows.Add(String.Format("class={0} visible={1} rect={2}x{3} client={4}x{5}",
        sb.ToString(), IsWindowVisible(h), wr.Right-wr.Left, wr.Bottom-wr.Top, cr.Right-cr.Left, cr.Bottom-cr.Top));
      return true;
    }, IntPtr.Zero);
    return rows;
  }
}
"@

[Tree]::SetProcessDPIAware() | Out-Null
$proc = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -PassThru
Start-Sleep -Seconds 12
$proc.Refresh()
$hwnd = $proc.MainWindowHandle
"main_hwnd=$hwnd"
$rect = New-Object Tree+RECT
[Tree]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
"main_rect=$($rect.Right - $rect.Left)x$($rect.Bottom - $rect.Top)"
[Tree]::Describe($hwnd) | ForEach-Object { $_ }
[Tree]::SendMessage($hwnd, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
Start-Sleep -Seconds 6
if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }