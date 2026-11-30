param(
  [string]$Exe = "G:\AgentWorkbench\frontend\build\windows\x64\runner\Debug\agent_workbench_ui.exe",
  [string]$OutDir = "G:\AgentWorkbench\artifacts\migration\s3"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$env:AW_REPO_ROOT = "G:\AgentWorkbench"

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class S3Cap {
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
[S3Cap]::SetProcessDPIAware() | Out-Null

$root = Join-Path $env:TEMP ("aw_s3_ui_" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
$dataDir = Join-Path $root "data"
$logDir = Join-Path $root "logs"
$runtimeDir = Join-Path $root "runtime"
$workspace = Join-Path $root "workspace"
New-Item -ItemType Directory -Force -Path $dataDir, $logDir, $runtimeDir, $workspace | Out-Null
"alpha" | Set-Content (Join-Path $workspace "alpha.txt") -Encoding UTF8

$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
$listener.Start()
$fakePort = ([System.Net.IPEndPoint]$listener.LocalEndpoint).Port
$listener.Stop()

$python = "G:\AgentWorkbench\.venv\Scripts\python.exe"
$fakeArgs = @("G:\AgentWorkbench\scripts\fake_openai_stream.py", "$fakePort")
$fake = Start-Process -FilePath $python -ArgumentList $fakeArgs -WorkingDirectory "G:\AgentWorkbench" -PassThru -WindowStyle Hidden

$deadline = (Get-Date).AddSeconds(30)
while ((Get-Date) -lt $deadline) {
  try {
    $probe = Invoke-RestMethod -Uri "http://127.0.0.1:$fakePort/v1/models" -TimeoutSec 2
    if ($probe.object -eq "list") { break }
  } catch { Start-Sleep -Milliseconds 300 }
}

$env:AW_BASE_DIR = $root
$ui = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -PassThru

$backendFile = Join-Path $runtimeDir "backend.json"
$readyFile = Join-Path $runtimeDir "ui_ready.json"
$deadline = (Get-Date).AddSeconds(90)
while ((Get-Date) -lt $deadline) {
  if ((Test-Path $backendFile) -and (Test-Path $readyFile)) { break }
  Start-Sleep -Milliseconds 500
}
$handshake = Get-Content $backendFile -Raw | ConvertFrom-Json
$port = $handshake.port

$pyChild = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($ui.Id)" | Where-Object { $_.Name -like "python*" } | Select-Object -First 1
$token = $null
if ($pyChild -and $pyChild.CommandLine -match "--token\s+(\S+)") { $token = $Matches[1] }
if (-not $token) { throw "token not found on backend command line" }

$headers = @{ Authorization = "Bearer $token" }
$base = "http://127.0.0.1:$port"

$modelObj = [ordered]@{
  display_name = "Fake Stream"
  provider = "openai"
  base_url = "http://127.0.0.1:$fakePort/v1"
  model_id = "fake-stream"
  context_limit = 32000
  max_output = 4096
  timeout_s = 60
  api_key = "test-key"
}
$model = Invoke-RestMethod -Method Post -Uri "$base/models" -Headers $headers -ContentType "application/json" -Body ($modelObj | ConvertTo-Json)

$perms = [ordered]@{ read = $true; write = $false; terminal = $false; dangerous = $false }
$sessionObj = [ordered]@{
  name = "S3 UI stream"
  model_config_id = $model.id
  adapter_type = "pydantic_ai"
  workspace_path = $workspace
  permissions = $perms
}
$session = Invoke-RestMethod -Method Post -Uri "$base/sessions" -Headers $headers -ContentType "application/json" -Body ($sessionObj | ConvertTo-Json)
Start-Sleep -Seconds 3

$pathMessages = "$base/sessions/$($session.id)/messages"
$firstBody = @{ text = "stream please" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri $pathMessages -Headers $headers -ContentType "application/json" -Body $firstBody | Out-Null
Start-Sleep -Seconds 4

$toolBody = @{ text = "TOOL list files" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri $pathMessages -Headers $headers -ContentType "application/json" -Body $toolBody | Out-Null
Start-Sleep -Seconds 6

$ui.Refresh()
$hwnd = $ui.MainWindowHandle
$shot = Join-Path $OutDir "s3_workbench.png"
if ($hwnd -ne [IntPtr]::Zero) {
  [S3Cap]::ShowWindow($hwnd, 9) | Out-Null
  [S3Cap]::SetWindowPos($hwnd, [IntPtr](-1), 40, 40, 1440, 900, 0x0040) | Out-Null
  Start-Sleep -Seconds 3
  $rect = New-Object S3Cap+RECT
  [S3Cap]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
  $w = [Math]::Max($rect.Right - $rect.Left, 200)
  $h = [Math]::Max($rect.Bottom - $rect.Top, 200)
  $bmp = New-Object System.Drawing.Bitmap($w, $h)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($rect.Left, $rect.Top, 0, 0, (New-Object System.Drawing.Size($w, $h)))
  $g.Dispose()
  $bmp.Save($shot, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
}

function Count-Match($path, $pattern) {
  if (-not (Test-Path $path)) { return 0 }
  return (Select-String -Path $path -Pattern $pattern -AllMatches -ErrorAction SilentlyContinue | Measure-Object).Count
}
$agentLog = Join-Path $logDir "agent.log"
$toolLog = Join-Path $logDir "tool.log"
$uiDeltas = Count-Match $agentLog 'ui_stream_delta'
$uiToolCards = Count-Match $toolLog 'ui_tool_card_opened'

$messages = Invoke-RestMethod -Uri "$base/sessions/$($session.id)/messages" -Headers $headers
$toolCalls = Invoke-RestMethod -Uri "$base/sessions/$($session.id)/tool-calls" -Headers $headers
$assistantText = ($messages.items | Where-Object { $_.role -eq "assistant" } | ForEach-Object { $_.content }) -join " | "

if ($hwnd -ne [IntPtr]::Zero) { [S3Cap]::SendMessage($hwnd, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null }
$deadline = (Get-Date).AddSeconds(20)
while ((Get-Date) -lt $deadline) { $ui.Refresh(); if ($ui.HasExited) { break }; Start-Sleep -Milliseconds 500 }
$backendGone = -not (Test-Path $backendFile)
$pyAlive = $false
if ($pyChild) { $pyAlive = [bool](Get-Process -Id $pyChild.ProcessId -ErrorAction SilentlyContinue) }

$toolNames = @()
foreach ($row in $toolCalls.items) { $toolNames += $row.tool_name }

$result = [ordered]@{
  ui_pid = $ui.Id
  backend_port = $port
  session_id = $session.id
  screenshot = if (Test-Path $shot) { $shot } else { $null }
  screenshot_bytes = if (Test-Path $shot) { (Get-Item $shot).Length } else { 0 }
  ui_stream_delta_lines = $uiDeltas
  ui_tool_card_lines = $uiToolCards
  assistant_messages = $assistantText
  persisted_tool_calls = $toolNames
  closed = $ui.HasExited
  backend_json_removed = $backendGone
  python_child_alive_after_close = $pyAlive
  state_root = $root
}
$result | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $OutDir "s3_ui_result.json") -Encoding UTF8
$result | ConvertTo-Json -Depth 6

if (-not $ui.HasExited) { Stop-Process -Id $ui.Id -Force }
if ($pyChild) { Stop-Process -Id $pyChild.ProcessId -Force -ErrorAction SilentlyContinue }
if ($fake -and -not $fake.HasExited) { Stop-Process -Id $fake.Id -Force }