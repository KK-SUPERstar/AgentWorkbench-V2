param(
  [string]$Exe = "G:\AgentWorkbench\frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe",
  [string]$OutDir = "G:\AgentWorkbench\artifacts\migration\s4"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$env:AW_REPO_ROOT = "G:\AgentWorkbench"

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class S4Cap {
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
[S4Cap]::SetProcessDPIAware() | Out-Null

$root = Join-Path $env:TEMP ("aw_s4_ui_" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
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
$readyFile = Join-Path $runtimeDir "ui_ready.json"
$backendFile = Join-Path $runtimeDir "backend.json"

function Clear-Markers {
  if (Test-Path $readyFile) { [System.IO.File]::Delete($readyFile) }
  if (Test-Path $backendFile) { [System.IO.File]::Delete($backendFile) }
}

function Start-Ui([int]$page) {
  Clear-Markers
  $capDir = Join-Path $OutDir "capture"
  New-Item -ItemType Directory -Force -Path $capDir | Out-Null
  foreach ($ext in @("png", "json")) {
    $stale = Join-Path $capDir "page$page.$ext"
    if (Test-Path $stale) { [System.IO.File]::Delete($stale) }
  }
  $uiArgs = @("--page=$page", "--capture=$capDir")
  return Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -ArgumentList $uiArgs -PassThru
}

function Wait-UiReady([int]$uiPid, [int]$timeoutSec) {
  $deadline = (Get-Date).AddSeconds($timeoutSec)
  $last = $null
  while ((Get-Date) -lt $deadline) {
    if ((Test-Path $backendFile) -and (Test-Path $readyFile)) {
      try {
        $ready = Get-Content $readyFile -Raw | ConvertFrom-Json
        if ($ready.pid -eq $uiPid) {
          $last = $ready
          if ($ready.sessions_loaded -eq $true) { return $ready }
        }
      } catch { }
    }
    Start-Sleep -Milliseconds 400
  }
  if ($last) { return $last }
  throw "ui_ready timeout for pid $uiPid"
}

function Wait-Capture([int]$page, [int]$timeoutSec) {
  $capDir = Join-Path $OutDir "capture"
  $file = Join-Path $capDir "page$page.png"
  $meta = Join-Path $capDir "page$page.json"
  $deadline = (Get-Date).AddSeconds($timeoutSec)
  while ((Get-Date) -lt $deadline) {
    if ((Test-Path $file) -and (Test-Path $meta)) {
      try {
        return [ordered]@{
          path = $file
          bytes = (Get-Item $file).Length
          meta = (Get-Content $meta -Raw | ConvertFrom-Json)
        }
      } catch { }
    }
    Start-Sleep -Milliseconds 500
  }
  return $null
}

function Get-Handshake([int]$uiPid) {
  $handshake = Get-Content $backendFile -Raw | ConvertFrom-Json
  $pyChild = Get-CimInstance Win32_Process -Filter "ParentProcessId=$uiPid" | Where-Object { $_.Name -like "python*" } | Select-Object -First 1
  $token = $null
  if ($pyChild -and $pyChild.CommandLine -match "--token\s+(\S+)") { $token = $Matches[1] }
  if (-not $token) { throw "backend token not found" }
  return [ordered]@{ port = $handshake.port; token = $token; pyPid = $pyChild.ProcessId }
}

function Capture-Window($proc, [string]$path) {
  $proc.Refresh()
  $hwnd = $proc.MainWindowHandle
  if ($hwnd -eq [IntPtr]::Zero) { return 0 }
  [S4Cap]::ShowWindow($hwnd, 9) | Out-Null
  [S4Cap]::SetWindowPos($hwnd, [IntPtr](-1), 40, 40, 1440, 900, 0x0040) | Out-Null
  Start-Sleep -Seconds 3
  $rect = New-Object S4Cap+RECT
  [S4Cap]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
  $w = [Math]::Max($rect.Right - $rect.Left, 200)
  $h = [Math]::Max($rect.Bottom - $rect.Top, 200)
  $bmp = New-Object System.Drawing.Bitmap($w, $h)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($rect.Left, $rect.Top, 0, 0, (New-Object System.Drawing.Size($w, $h)))
  $g.Dispose()
  $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
  return (Get-Item $path).Length
}

function Close-Ui($proc, $handshake) {
  $proc.Refresh()
  $hwnd = $proc.MainWindowHandle
  if ($hwnd -ne [IntPtr]::Zero) { [S4Cap]::SendMessage($hwnd, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null }
  $deadline = (Get-Date).AddSeconds(25)
  while ((Get-Date) -lt $deadline) {
    $proc.Refresh()
    if ($proc.HasExited) { break }
    Start-Sleep -Milliseconds 400
  }
  if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
  if ($handshake -and $handshake.pyPid) {
    $deadline = (Get-Date).AddSeconds(15)
    while ((Get-Date) -lt $deadline) {
      if (-not (Get-Process -Id $handshake.pyPid -ErrorAction SilentlyContinue)) { break }
      Start-Sleep -Milliseconds 300
    }
    if (Get-Process -Id $handshake.pyPid -ErrorAction SilentlyContinue) {
      Stop-Process -Id $handshake.pyPid -Force -ErrorAction SilentlyContinue
    }
  }
  return [ordered]@{
    ui_exited = $proc.HasExited
    backend_json_removed = -not (Test-Path $backendFile)
  }
}

# ---- phase 1: seed real data through the running UI's backend -----------
$ui = Start-Ui 0
$ready = Wait-UiReady $ui.Id 90
$hs = Get-Handshake $ui.Id
$base = "http://127.0.0.1:$($hs.port)"
$headers = @{ Authorization = "Bearer $($hs.token)" }

$modelObj = [ordered]@{
  display_name = "S4 Fake"
  provider = "openai"
  base_url = "http://127.0.0.1:$fakePort/v1"
  model_id = "fake-s4"
  context_limit = 32000
  max_output = 4096
  timeout_s = 60
  api_key = "test-key"
}
$model = Invoke-RestMethod -Method Post -Uri "$base/models" -Headers $headers -ContentType "application/json" -Body ($modelObj | ConvertTo-Json)

$sessions = @()
foreach ($name in @("S4 alpha", "S4 beta", "S4 gamma")) {
  # No explicit permissions: elevation requires a separate authorization and
  # the task/topology/memory pages only need the session to exist.
  $sessionObj = [ordered]@{
    name = $name
    model_config_id = $model.id
    adapter_type = "pydantic_ai"
    workspace_path = $workspace
  }
  $sessions += Invoke-RestMethod -Method Post -Uri "$base/sessions" -Headers $headers -ContentType "application/json" -Body ($sessionObj | ConvertTo-Json)
}

$spaceObj = [ordered]@{
  kind = "project"
  owner_id = "s4-project"
  name = "S4 memory space"
}
$space = Invoke-RestMethod -Method Post -Uri "$base/memory/spaces" -Headers $headers -ContentType "application/json" -Body ($spaceObj | ConvertTo-Json)

# Writing a memory entry requires an independent write grant for the actor.
$grantObj = [ordered]@{
  session_id = $sessions[0].id
  space_id = $space.id
  permission = "write"
  mode = "persistent"
}
$grant = Invoke-RestMethod -Method Post -Uri "$base/memory/grants" -Headers $headers -ContentType "application/json" -Body ($grantObj | ConvertTo-Json)

$entryObj = [ordered]@{
  space_id = $space.id
  title = "S4 entry"
  content = "Memory entry written by the S4 acceptance run."
  kind = "note"
  contributed_session_id = $sessions[0].id
}
$entry = Invoke-RestMethod -Method Post -Uri "$base/memory/entries" -Headers $headers -ContentType "application/json" -Body ($entryObj | ConvertTo-Json)

$supervisorObj = [ordered]@{
  values = [ordered]@{
    name = "S4 supervisor"
    model_config_id = $model.id
    target_session_ids = @($sessions[0].id, $sessions[1].id)
    mode = "remind"
    auto_pause = $false
  }
}
$supervisor = Invoke-RestMethod -Method Post -Uri "$base/supervisors" -Headers $headers -ContentType "application/json" -Body ($supervisorObj | ConvertTo-Json -Depth 5)

$collabObj = [ordered]@{
  member_session_ids = @($sessions[1].id, $sessions[2].id)
  initiator_session_id = $sessions[1].id
  partner_session_id = $sessions[2].id
  mode = "relay"
  direction = "one_way"
  objective = "S4 topology check"
  max_deliveries = 5
  edges = @(@{ from = $sessions[1].id; to = $sessions[2].id })
}
$collab = Invoke-RestMethod -Method Post -Uri "$base/collaborations" -Headers $headers -ContentType "application/json" -Body ($collabObj | ConvertTo-Json -Depth 5)

$taskObj = [ordered]@{
  title = "S4 task with budget"
  goal = "Verify task budget bars and recovery surface"
  owner_session_id = $sessions[0].id
  session_ids = @($sessions[0].id, $sessions[1].id)
  budget = @{ max_tokens = 200000; max_model_calls = 100; max_tool_calls = 100; max_wall_seconds = 3600 }
  status = "running"
}
$task = Invoke-RestMethod -Method Post -Uri "$base/tasks" -Headers $headers -ContentType "application/json" -Body ($taskObj | ConvertTo-Json -Depth 5)

$positions = [ordered]@{}
$index = 0
foreach ($s in $sessions) {
  $positions[$s.id] = @{ x = (120 + ($index % 3) * 290); y = (100 + [Math]::Floor($index / 3) * 170) }
  $index += 1
}
$layoutJson = $positions | ConvertTo-Json -Compress
$layoutBody = @{ value = $layoutJson } | ConvertTo-Json
Invoke-RestMethod -Method Put -Uri "$base/settings/topology.layout" -Headers $headers -ContentType "application/json" -Body $layoutBody | Out-Null

Start-Sleep -Seconds 2
$seed = [ordered]@{
  model_id = $model.id
  session_ids = @($sessions | ForEach-Object { $_.id })
  task_id = $task.id
  space_id = $space.id
  entry_id = $entry.id
  grant_id = $grant.id
  supervisor_id = $supervisor.id
  collaboration_id = $collab.id
  layout_sessions = $positions.Keys.Count
}
$close1 = Close-Ui $ui $hs

# ---- phase 2: one screenshot per page ----------------------------------
$pages = @(
  @{ index = 1; name = "topology"; file = "s4_topology.png" },
  @{ index = 2; name = "tasks"; file = "s4_tasks.png" },
  @{ index = 3; name = "supervision"; file = "s4_supervision.png" },
  @{ index = 4; name = "memory"; file = "s4_memory.png" },
  @{ index = 5; name = "settings"; file = "s4_settings.png" }
)
$shots = @()
$lastHandshake = $null
foreach ($page in $pages) {
  $proc = Start-Ui $page.index
  $pageReady = Wait-UiReady $proc.Id 90
  $cap = Wait-Capture $page.index 45
  $handshake = Get-Handshake $proc.Id
  $lastHandshake = $handshake
  $shots += [ordered]@{
    page = $page.index
    name = $page.name
    ui_ready_page = $pageReady.page
    sessions = $pageReady.sessions
    sessions_loaded = $pageReady.sessions_loaded
    tree_chars = $pageReady.tree_chars
    tree_has_shell = $pageReady.tree_has_shell
    view_physical = $pageReady.view_physical
    capture = if ($cap) { $cap.path } else { $null }
    capture_bytes = if ($cap) { $cap.bytes } else { 0 }
    capture_meta = if ($cap) { $cap.meta } else { $null }
    backend_port = $handshake.port
  }
  $closing = Close-Ui $proc $handshake
  $entry = $shots[-1]
  $entry["closed"] = $closing.ui_exited
  $entry["backend_json_removed"] = $closing.backend_json_removed
}

# ---- phase 3: assertions against the last backend's data ---------------
$finalUi = Start-Ui 5
$finalReady = Wait-UiReady $finalUi.Id 90
$finalCap = Wait-Capture 5 45
$hs3 = Get-Handshake $finalUi.Id
$base3 = "http://127.0.0.1:$($hs3.port)"
$headers3 = @{ Authorization = "Bearer $($hs3.token)" }
$layout = Invoke-RestMethod -Uri "$base3/settings/topology.layout" -Headers $headers3
$tasks = Invoke-RestMethod -Uri "$base3/tasks" -Headers $headers3
$budget = Invoke-RestMethod -Uri "$base3/tasks/$($task.id)/budget" -Headers $headers3
$supervisors = Invoke-RestMethod -Uri "$base3/supervisors" -Headers $headers3
$entries = Invoke-RestMethod -Uri "$base3/memory/entries?space_id=$($space.id)&include_deleted=true" -Headers $headers3
$grants = Invoke-RestMethod -Uri "$base3/memory/grants?include_revoked=true" -Headers $headers3
$edges = Invoke-RestMethod -Uri "$base3/collaborations/$($collab.id)/edges" -Headers $headers3
$guard = Invoke-RestMethod -Uri "$base3/harness/guard/settings" -Headers $headers3
$sessionList = Invoke-RestMethod -Uri "$base3/sessions" -Headers $headers3

# real write paths used by the new pages
$pause = Invoke-RestMethod -Method Post -Uri "$base3/tasks/$($task.id)/pause" -Headers $headers3
$resumed = Invoke-RestMethod -Method Post -Uri "$base3/tasks/$($task.id)/resume" -Headers $headers3 -ContentType "application/json" -Body (@{ budget_percent = 50 } | ConvertTo-Json)
$supervisorEdit = Invoke-RestMethod -Method Patch -Uri "$base3/supervisors/$($supervisor.id)" -Headers $headers3 -ContentType "application/json" -Body (@{ values = @{ name = "S4 supervisor edited"; mode = "auto" } } | ConvertTo-Json -Depth 5)
$guardBody = @{ max_steps = 55 } | ConvertTo-Json
$guardUpdated = Invoke-RestMethod -Method Patch -Uri "$base3/harness/guard/settings" -Headers $headers3 -ContentType "application/json" -Body $guardBody
$entryUpdate = Invoke-RestMethod -Method Post -Uri "$base3/memory/entries" -Headers $headers3 -ContentType "application/json" -Body (@{ space_id = $space.id; entry_id = $entry.id; title = "S4 entry edited"; content = "Edited by S4 acceptance."; kind = "note"; contributed_session_id = $sessions[0].id } | ConvertTo-Json)
$themeWrite = Invoke-RestMethod -Method Put -Uri "$base3/settings/theme" -Headers $headers3 -ContentType "application/json" -Body (@{ value = "light" } | ConvertTo-Json)
$close3 = Close-Ui $finalUi $hs3

$result = [ordered]@{
  ok = $false
  state_root = $root
  seed = $seed
  seed_close = $close1
  pages = $shots
  checks = [ordered]@{
    layout_value_present = [bool]($layout.value -and $layout.value.Length -gt 10)
    layout_sessions = if ($layout.value) { ($layout.value | ConvertFrom-Json).PSObject.Properties.Count } else { 0 }
    tasks = $tasks.items.Count
    budget_limits = ($budget.limits.PSObject.Properties.Count)
    budget_blocked = $budget.blocked
    supervisors = $supervisors.items.Count
    supervisor_edited_name = $supervisorEdit.name
    supervisor_edited_mode = $supervisorEdit.mode
    memory_entries = $entries.items.Count
    memory_grants = $grants.items.Count
    entry_title_after_edit = $entryUpdate.title
    collaboration_edges = $edges.items.Count
    guard_max_steps_before = $guard.max_steps
    guard_max_steps_after = $guardUpdated.max_steps
    sessions = $sessionList.items.Count
    task_paused_status = $pause.status
    task_resumed_status = $resumed.status
    theme_setting = $themeWrite.value
    final_ui_page = $finalReady.page
    final_capture_bytes = if ($finalCap) { $finalCap.bytes } else { 0 }
    final_close = $close3
  }
}
$result.ok = ($result.checks.layout_value_present -and
  $result.checks.tasks -ge 1 -and
  $result.checks.supervisors -ge 1 -and
  $result.checks.memory_entries -ge 1 -and
  $result.checks.collaboration_edges -ge 1 -and
  $result.checks.guard_max_steps_after -eq 55 -and
  $result.checks.task_paused_status -eq "paused" -and
  $result.checks.theme_setting -eq "light" -and
  ($shots | Where-Object { $_.capture_bytes -lt 20000 }).Count -eq 0 -and
  ($shots | Where-Object { $_.ui_ready_page -ne $_.page }).Count -eq 0 -and
  ($shots | Where-Object { $_.sessions_loaded -ne $true }).Count -eq 0)

$result | ConvertTo-Json -Depth 8 | Set-Content (Join-Path $OutDir "s4_ui_result.json") -Encoding UTF8
$result | ConvertTo-Json -Depth 8

if ($fake -and -not $fake.HasExited) { Stop-Process -Id $fake.Id -Force }