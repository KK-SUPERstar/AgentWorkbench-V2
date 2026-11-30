param(
  [string]$Exe = "G:\AgentWorkbench\frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe",
  [string]$OutDir = "G:\AgentWorkbench\artifacts\migration\s5"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$env:AW_REPO_ROOT = "G:\AgentWorkbench"

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class S5Cap {
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
[S5Cap]::SetProcessDPIAware() | Out-Null

$root = Join-Path $env:TEMP ("aw_s5_ui_" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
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
$fake = Start-Process -FilePath $python -ArgumentList @("G:\AgentWorkbench\scripts\fake_openai_stream.py", "$fakePort") -WorkingDirectory "G:\AgentWorkbench" -PassThru -WindowStyle Hidden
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
$capDir = Join-Path $OutDir "capture"
New-Item -ItemType Directory -Force -Path $capDir | Out-Null

function Clear-Markers {
  if (Test-Path $readyFile) { [System.IO.File]::Delete($readyFile) }
  if (Test-Path $backendFile) { [System.IO.File]::Delete($backendFile) }
}

function Start-Ui([string]$dialog) {
  Clear-Markers
  $dir = $capDir
  if ($dialog -ne "") {
    $dir = Join-Path $capDir $dialog
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
  }
  foreach ($ext in @("png", "json")) {
    $stale = Join-Path $dir "page0.$ext"
    if (Test-Path $stale) { [System.IO.File]::Delete($stale) }
  }
  $uiArgs = @("--page=0", "--capture=$dir")
  if ($dialog -ne "") { $uiArgs += "--dialog=$dialog" }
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

function Wait-Capture([int]$page, [int]$timeoutSec, [string]$dir) {
  $file = Join-Path $dir "page$page.png"
  $meta = Join-Path $dir "page$page.json"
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

function Close-Ui($proc, $handshake) {
  $proc.Refresh()
  $hwnd = $proc.MainWindowHandle
  if ($hwnd -ne [IntPtr]::Zero) { [S5Cap]::SendMessage($hwnd, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null }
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

# ---- phase 1: seed data -------------------------------------------------
$ui = Start-Ui ""
$ready = Wait-UiReady $ui.Id 90
$hs = Get-Handshake $ui.Id
$base = "http://127.0.0.1:$($hs.port)"
$headers = @{ Authorization = "Bearer $($hs.token)" }

$modelObj = [ordered]@{
  display_name = "S5 Fake"
  provider = "openai"
  base_url = "http://127.0.0.1:$fakePort/v1"
  model_id = "fake-s5"
  context_limit = 32000
  max_output = 4096
  timeout_s = 60
  api_key = "test-key"
}
$model = Invoke-RestMethod -Method Post -Uri "$base/models" -Headers $headers -ContentType "application/json" -Body ($modelObj | ConvertTo-Json)

$sessions = @()
foreach ($name in @("S5 alpha", "S5 beta")) {
  $sessionObj = [ordered]@{
    name = $name
    model_config_id = $model.id
    adapter_type = "pydantic_ai"
    workspace_path = $workspace
  }
  $sessions += Invoke-RestMethod -Method Post -Uri "$base/sessions" -Headers $headers -ContentType "application/json" -Body ($sessionObj | ConvertTo-Json)
}

$spaceObj = [ordered]@{ kind = "project"; owner_id = "s5-project"; name = "S5 memory space" }
$space = Invoke-RestMethod -Method Post -Uri "$base/memory/spaces" -Headers $headers -ContentType "application/json" -Body ($spaceObj | ConvertTo-Json)

$collabObj = [ordered]@{
  member_session_ids = @($sessions[0].id, $sessions[1].id)
  initiator_session_id = $sessions[0].id
  partner_session_id = $sessions[1].id
  mode = "relay"
  direction = "one_way"
  objective = "S5 dialog check"
  max_deliveries = 5
  edges = @(@{ from = $sessions[0].id; to = $sessions[1].id })
}
$collab = Invoke-RestMethod -Method Post -Uri "$base/collaborations" -Headers $headers -ContentType "application/json" -Body ($collabObj | ConvertTo-Json -Depth 5)

$seed = [ordered]@{
  model_id = $model.id
  session_ids = @($sessions | ForEach-Object { $_.id })
  space_id = $space.id
  collaboration_id = $collab.id
}
$seedClose = Close-Ui $ui $hs

# ---- phase 2: one capture per dialog -----------------------------------
$dialogs = @("model", "agent", "new_session", "collaboration", "subscription", "accounts", "memory_archive", "session_delete")
$shots = @()
foreach ($dialog in $dialogs) {
  $proc = Start-Ui $dialog
  $pageReady = Wait-UiReady $proc.Id 90
  $cap = Wait-Capture 0 45 (Join-Path $capDir $dialog)
  $handshake = Get-Handshake $proc.Id
  $closing = Close-Ui $proc $handshake
  $shots += [ordered]@{
    dialog = $dialog
    ui_ready_page = $pageReady.page
    sessions = $pageReady.sessions
    sessions_loaded = $pageReady.sessions_loaded
    capture = if ($cap) { $cap.path } else { $null }
    capture_bytes = if ($cap) { $cap.bytes } else { 0 }
    closed = $closing.ui_exited
    backend_json_removed = $closing.backend_json_removed
  }
}

# ---- phase 3: real write paths ----------------------------------------
$ui2 = Start-Ui ""
$ready2 = Wait-UiReady $ui2.Id 90
$hs2 = Get-Handshake $ui2.Id
$base2 = "http://127.0.0.1:$($hs2.port)"
$headers2 = @{ Authorization = "Bearer $($hs2.token)" }

$checks = [ordered]@{}

# model probe through the fake OpenAI-compatible server
$probeModel = [ordered]@{
  display_name = "S5 Probe"
  provider = "openai"
  base_url = "http://127.0.0.1:$fakePort/v1"
  model_id = "fake-probe"
  context_limit = 16000
  max_output = 2048
  timeout_s = 30
  enabled = $true
}
$probeResult = Invoke-RestMethod -Method Post -Uri "$base2/models/probe" -Headers $headers2 -ContentType "application/json" -Body (@{ model = $probeModel; api_key = "test-key" } | ConvertTo-Json -Depth 5)
$probeChecks = @($probeResult.checks)
# Probe checks are ordered: text stream, tool call, error return.
$probeText = if ($probeChecks.Count -ge 1) { $probeChecks[0] } else { $null }
$probeTool = if ($probeChecks.Count -ge 2) { $probeChecks[1] } else { $null }
$checks["model_probe_ok"] = [bool]$probeResult.ok
$checks["model_probe_check_count"] = $probeChecks.Count
$checks["model_probe_text_ok"] = [bool]$probeText.ok
$checks["model_probe_tool_call_ok"] = [bool]$probeTool.ok
$checks["model_probe_capabilities"] = $null -ne $probeResult.capabilities
$checks["model_probe_text_detail"] = "$($probeText.detail)"

# agent create / patch / archive / unarchive / delete
$agentObj = [ordered]@{
  name = "S5 Agent"
  model_config_id = $model.id
  role = "worker"
  description = "created by S5 acceptance"
  system_prompt = "be concise"
  permissions = @{ read = $true; write = $false; terminal = $false; dangerous = $false }
  adapter_type = "pydantic_ai"
  memory_scope = "session"
}
$agent = Invoke-RestMethod -Method Post -Uri "$base2/agents" -Headers $headers2 -ContentType "application/json" -Body ($agentObj | ConvertTo-Json -Depth 5)
$agentPatched = Invoke-RestMethod -Method Patch -Uri "$base2/agents/$($agent.id)" -Headers $headers2 -ContentType "application/json" -Body (@{ description = "patched"; role = "reviewer" } | ConvertTo-Json)
Invoke-RestMethod -Method Post -Uri "$base2/agents/$($agent.id)/archive" -Headers $headers2 | Out-Null
Invoke-RestMethod -Method Post -Uri "$base2/agents/$($agent.id)/unarchive" -Headers $headers2 | Out-Null
$agentDeleted = Invoke-RestMethod -Method Delete -Uri "$base2/agents/$($agent.id)" -Headers $headers2
$checks["agent_created"] = [bool]$agent.id
$checks["agent_patched_role"] = $agentPatched.role
$checks["agent_deleted"] = [bool]$agentDeleted.ok

# new API session then delete with memory archiving
$newSessionObj = [ordered]@{
  name = "S5 created session"
  model_config_id = $model.id
  adapter_type = "pydantic_ai"
  workspace_path = $workspace
  memory_enabled = $false
}
$newSession = Invoke-RestMethod -Method Post -Uri "$base2/sessions" -Headers $headers2 -ContentType "application/json" -Body ($newSessionObj | ConvertTo-Json)
$deleted = Invoke-RestMethod -Method Delete -Uri "$base2/sessions/$($newSession.id)?memory_mode=purge_all" -Headers $headers2
$checks["session_created"] = [bool]$newSession.id
$checks["session_deleted"] = [bool]$deleted.ok

# collaboration edges and subscription lifecycle
$collab2Obj = [ordered]@{
  member_session_ids = @($sessions[0].id, $sessions[1].id)
  initiator_session_id = $sessions[0].id
  partner_session_id = $sessions[1].id
  mode = "relay"
  direction = "two_way"
  objective = "S5 subscription check"
  max_deliveries = 3
  edges = @(@{ from = $sessions[0].id; to = $sessions[1].id }, @{ from = $sessions[1].id; to = $sessions[0].id })
}
$collab2 = Invoke-RestMethod -Method Post -Uri "$base2/collaborations" -Headers $headers2 -ContentType "application/json" -Body ($collab2Obj | ConvertTo-Json -Depth 5)
$edges = Invoke-RestMethod -Uri "$base2/collaborations/$($collab2.id)/edges" -Headers $headers2
$checks["collaboration_edges"] = $edges.items.Count

try { Invoke-RestMethod -Method Post -Uri "$base2/collaborations/$($collab2.id)/pause" -Headers $headers2 | Out-Null } catch { }
$subObj = [ordered]@{
  collaboration_id = $collab2.id
  source_session_ids = @($sessions[1].id)
  event_kinds = @("turn_finished", "delivery")
  trigger_mode = "observe"
  wake_authorized = $false
  batch_window_ms = 500
  max_events_per_wake = 10
  max_wakes_per_minute = 3
  cooldown_s = 5
  max_chain_depth = 4
  max_inbox_pending = 100
  priority = 1
}
try {
  $subscription = Invoke-RestMethod -Method Post -Uri "$base2/sessions/$($sessions[0].id)/subscriptions" -Headers $headers2 -ContentType "application/json" -Body ($subObj | ConvertTo-Json -Depth 5)
  $subPatched = Invoke-RestMethod -Method Patch -Uri "$base2/subscriptions/$($subscription.id)" -Headers $headers2 -ContentType "application/json" -Body (@{ enabled = $false } | ConvertTo-Json)
  $subDeleted = Invoke-RestMethod -Method Delete -Uri "$base2/subscriptions/$($subscription.id)" -Headers $headers2
  $checks["subscription_created"] = [bool]$subscription.id
  $checks["subscription_disabled"] = [bool]$subPatched.ok
  $checks["subscription_deleted"] = [bool]$subDeleted.ok
} catch {
  $checks["subscription_created"] = $false
  $checks["subscription_deleted"] = $false
  $checks["subscription_error"] = "$($_.Exception.Message)"
}

# web account lifecycle
try {
  $webObj = [ordered]@{ label = "S5 Web"; url = "https://example.invalid"; platform = "open-webui" }
  $web = Invoke-RestMethod -Method Post -Uri "$base2/web-accounts" -Headers $headers2 -ContentType "application/json" -Body ($webObj | ConvertTo-Json)
  $webList = Invoke-RestMethod -Uri "$base2/web-accounts" -Headers $headers2
  $webDeleted = Invoke-RestMethod -Method Delete -Uri "$base2/web-accounts/$($web.id)" -Headers $headers2
  $checks["web_account_created"] = [bool]$web.id
  $checks["web_account_listed"] = ($webList.items | Measure-Object).Count -ge 1
  $checks["web_account_deleted"] = [bool]$webDeleted.ok
} catch {
  $checks["web_account_created"] = $false
  $checks["web_account_deleted"] = $false
  $checks["web_error"] = "$($_.Exception.Message)"
}

# codex status without waiting for the CLI
try {
  $codex = Invoke-RestMethod -Uri "$base2/codex/accounts?with_status=false" -Headers $headers2
  $checks["codex_status_readable"] = $null -ne $codex
} catch {
  $checks["codex_status_readable"] = $false
  $checks["codex_error"] = "$($_.Exception.Message)"
}

# archived session memory surface
try {
  $archives = Invoke-RestMethod -Uri "$base2/memory/archives" -Headers $headers2
  $checks["memory_archives_readable"] = $null -ne $archives.items
  $checks["memory_archives_count"] = ($archives.items | Measure-Object).Count
} catch {
  $checks["memory_archives_readable"] = $false
  $checks["memory_error"] = "$($_.Exception.Message)"
}

$closeFinal = Close-Ui $ui2 $hs2

$result = [ordered]@{
  ok = $false
  state_root = $root
  seed = $seed
  seed_close = $seedClose
  dialogs = $shots
  checks = $checks
  final_close = $closeFinal
}
$result.ok = (
  ($shots | Where-Object { $_.capture_bytes -lt 20000 }).Count -eq 0 -and
  ($shots | Where-Object { $_.sessions_loaded -ne $true }).Count -eq 0 -and
  $checks["model_probe_ok"] -eq $true -and
  $checks["agent_created"] -eq $true -and
  $checks["agent_deleted"] -eq $true -and
  $checks["session_created"] -eq $true -and
  $checks["session_deleted"] -eq $true -and
  $checks["collaboration_edges"] -ge 1 -and
  $checks["subscription_created"] -eq $true -and
  $checks["subscription_deleted"] -eq $true -and
  $checks["web_account_created"] -eq $true -and
  $checks["web_account_deleted"] -eq $true -and
  $checks["memory_archives_readable"] -eq $true
)

$result | ConvertTo-Json -Depth 8 | Set-Content (Join-Path $OutDir "s5_ui_result.json") -Encoding UTF8
$result | ConvertTo-Json -Depth 8

if ($fake -and -not $fake.HasExited) { Stop-Process -Id $fake.Id -Force }