Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

[StructLayout(LayoutKind.Sequential)]
public struct SYMBOL_INFO {
    public uint SizeOfStruct;
    public uint TypeIndex;
    public ulong Reserved0;
    public ulong Reserved1;
    public uint Index;
    public uint Size;
    public ulong ModBase;
    public uint Flags;
    public ulong Value;
    public ulong Address;
    public uint Register;
    public uint Scope;
    public uint Tag;
    public uint NameLen;
    public uint MaxNameLen;
    [MarshalAs(UnmanagedType.ByValArray, SizeConst = 2048)]
    public byte[] Name;
}

[StructLayout(LayoutKind.Sequential)]
public struct IMAGEHLP_LINE64 {
    public uint SizeOfStruct;
    public uint Key;
    public uint LineNumber;
    public IntPtr FileName;
    public ulong Address;
}

public static class Dbg {
    [DllImport("dbghelp.dll", SetLastError = true)]
    public static extern bool SymInitialize(IntPtr h, string path, bool invade);
    [DllImport("dbghelp.dll", SetLastError = true)]
    public static extern ulong SymLoadModuleEx(IntPtr h, IntPtr file, string image, string module, ulong baseAddr, uint size, IntPtr data, uint flags);
    [DllImport("dbghelp.dll", SetLastError = true)]
    public static extern bool SymFromAddr(IntPtr h, ulong addr, out ulong disp, ref SYMBOL_INFO info);
    [DllImport("dbghelp.dll", SetLastError = true)]
    public static extern bool SymGetLineFromAddr64(IntPtr h, ulong addr, out uint disp, ref IMAGEHLP_LINE64 line);
    [DllImport("dbghelp.dll")]
    public static extern uint SymSetOptions(uint opts);
}
'@

$dll = "G:\AgentWorkbench\.tools\flutter\bin\cache\artifacts\engine\windows-x64\flutter_windows.dll"
$pdbDir = Split-Path $dll
$h = [IntPtr]::Zero
[void][Dbg]::SymSetOptions(0x00000002 -bor 0x00000004 -bor 0x00000010) # UNDNAME|DEFERRED_LOADS|LOAD_LINES
[void][Dbg]::SymInitialize($h, $pdbDir, $false)
$baseAddr = [uint64]0x7ffbf6420000
$size = [uint32]46605312
$mod = [Dbg]::SymLoadModuleEx($h, [IntPtr]::Zero, $dll, "flutter_windows", $baseAddr, $size, [IntPtr]::Zero, 0)
Write-Output ("module base loaded: 0x{0:X} err={1}" -f $mod, [Runtime.InteropServices.Marshal]::GetLastWin32Error())

foreach ($off in 0x3cf46, 0x3c916, 0x3fb5c, 0x3c0ec, 0x1a2f8, 0xddf79, 0xec901, 0x7741) {
    $addr = $baseAddr + $off
    $info = New-Object SYMBOL_INFO
    $info.SizeOfStruct = [uint32](88)
    $info.MaxNameLen = 2000
    $info.Name = New-Object byte[] 2048
    $disp = [uint64]0
    $ok = [Dbg]::SymFromAddr($h, $addr, [ref]$disp, [ref]$info)
    if ($ok) {
        $name = [Text.Encoding]::UTF8.GetString($info.Name, 0, [int]$info.NameLen)
        Write-Output ("0x{0:X} -> {1}+0x{2:X}  ({3})" -f $off, $name, $disp, $addr)
    } else {
        Write-Output ("0x{0:X} -> <no symbol> err={1}" -f $off, [Runtime.InteropServices.Marshal]::GetLastWin32Error())
    }
}
