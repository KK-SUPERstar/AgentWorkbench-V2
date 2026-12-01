#include "flutter_window.h"

#include <commctrl.h>

#include <optional>
#include <string>
#include <utility>
#include <vector>

#include "flutter/generated_plugin_registrant.h"

namespace {

// Posted by a SessionWindow once it is destroyed so the owner can free it
// outside of that window's own message dispatch.
constexpr UINT kSessionWindowClosed = WM_APP + 103;

// Acceptance runs pass test hooks (--capture= / --page=) and expect the window
// to exit on WM_CLOSE; AW_TRAY=0 forces the same behaviour for probes.
bool TrayEnabled() {
  wchar_t value[8] = {};
  if (::GetEnvironmentVariableW(L"AW_TRAY", value, 8) > 0 &&
      wcscmp(value, L"0") == 0) {
    return false;
  }
  const std::wstring command_line = ::GetCommandLineW();
  if (command_line.find(L"--capture=") != std::wstring::npos ||
      command_line.find(L"--page=") != std::wstring::npos) {
    return false;
  }
  return true;
}

// Independent session windows are gated: creating a second Flutter engine in
// this toolchain faults with 0xC0000005 (ISSUE-022), so the shipped build must
// never enter that path. AW_SESSION_WINDOWS=1 enables it for diagnostics.
bool SessionWindowsEnabled() {
  wchar_t value[8] = {};
  return ::GetEnvironmentVariableW(L"AW_SESSION_WINDOWS", value, 8) > 0 &&
         wcscmp(value, L"1") == 0;
}

// ISSUE-024: the Windows accessibility bridge inside flutter_windows.dll
// crashes with a null dereference (0xC0000005, read at 0x48) in
// AccessibilityBridge::CreateRemoveReparentedNodesUpdate whenever a UIA client
// (screen reader, automation, desktop assistant) is attached and a semantics
// update arrives. AW_DISABLE_UIA=1 stops exposing a UIA/MSAA provider so the
// failure can be isolated and temporarily worked around.
bool UiaDisabled() {
  wchar_t value[8] = {};
  return ::GetEnvironmentVariableW(L"AW_DISABLE_UIA", value, 8) > 0 &&
         wcscmp(value, L"1") == 0;
}

std::wstring ToWide(const std::string& value) {
  if (value.empty()) {
    return std::wstring();
  }
  const int size = ::MultiByteToWideChar(CP_UTF8, 0, value.c_str(),
                                         static_cast<int>(value.size()), nullptr,
                                         0);
  std::wstring out(static_cast<size_t>(size), L'\0');
  ::MultiByteToWideChar(CP_UTF8, 0, value.c_str(),
                        static_cast<int>(value.size()), out.data(), size);
  return out;
}

std::string ToUtf8(const std::wstring& value) {
  if (value.empty()) {
    return std::string();
  }
  const int size = ::WideCharToMultiByte(CP_UTF8, 0, value.c_str(),
                                         static_cast<int>(value.size()), nullptr,
                                         0, nullptr, nullptr);
  std::string out(static_cast<size_t>(size), '\0');
  ::WideCharToMultiByte(CP_UTF8, 0, value.c_str(),
                        static_cast<int>(value.size()), out.data(), size,
                        nullptr, nullptr);
  return out;
}

std::string StringArg(const flutter::EncodableMap& args, const char* key) {
  const auto it = args.find(flutter::EncodableValue(key));
  if (it == args.end()) {
    return std::string();
  }
  const auto* value = std::get_if<std::string>(&it->second);
  return value == nullptr ? std::string() : *value;
}

// UIA queries the child view window, not only the top-level one; swallow its
// provider request as well when the workaround is on.
LRESULT CALLBACK ViewSubclassProc(HWND hwnd, UINT message, WPARAM wparam,
                                  LPARAM lparam, UINT_PTR id,
                                  DWORD_PTR ref_data) {
  if (UiaDisabled() && message == WM_GETOBJECT) {
    return 0;
  }
  return ::DefSubclassProc(hwnd, message, wparam, lparam);
}

}  // namespace

FlutterWindow::FlutterWindow(const flutter::DartProject& project)
    : project_(project) {}

FlutterWindow::~FlutterWindow() {}

bool FlutterWindow::OnCreate() {
  if (!Win32Window::OnCreate()) {
    return false;
  }

  RECT frame = GetClientArea();

  // The size here must match the window dimensions to avoid unnecessary surface
  // creation / destruction in the startup path.
  flutter_controller_ = std::make_unique<flutter::FlutterViewController>(
      frame.right - frame.left, frame.bottom - frame.top, project_);
  // Ensure that basic setup of the controller was successful.
  if (!flutter_controller_->engine() || !flutter_controller_->view()) {
    return false;
  }
  RegisterPlugins(flutter_controller_->engine());
  SetChildContent(flutter_controller_->view()->GetNativeWindow());

  if (UiaDisabled()) {
    ::SetWindowSubclass(flutter_controller_->view()->GetNativeWindow(),
                        ViewSubclassProc, 1, 0);
  }

  flutter_controller_->engine()->SetNextFrameCallback([&]() {
    this->Show();
  });

  // Flutter can complete the first frame before the "show window" callback is
  // registered. The following call ensures a frame is pending to ensure the
  // window is shown. It is a no-op if the first frame hasn't completed yet.
  flutter_controller_->ForceRedraw();

  if (TrayEnabled()) {
    tray_ = std::make_unique<TrayIcon>(GetHandle());
    if (tray_->Add()) {
      tray_->ShowBalloonOnce();
    } else {
      tray_.reset();
    }
  }

  RegisterWindowChannel();

  return true;
}

void FlutterWindow::RegisterWindowChannel() {
  window_channel_ =
      std::make_unique<flutter::MethodChannel<flutter::EncodableValue>>(
          flutter_controller_->engine()->messenger(),
          "agent_workbench/windows",
          &flutter::StandardMethodCodec::GetInstance());
  window_channel_->SetMethodCallHandler(
      [this](const flutter::MethodCall<flutter::EncodableValue>& call,
             std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>>
                 result) {
        const auto* args =
            std::get_if<flutter::EncodableMap>(call.arguments());
        if (call.method_name() == "supportsSessionWindows") {
          result->Success(flutter::EncodableValue(SessionWindowsEnabled()));
          return;
        }
        if (call.method_name() == "openSession") {
          OpenSessionWindow(args == nullptr ? flutter::EncodableMap() : *args,
                            std::move(result));
          return;
        }
        if (call.method_name() == "closeSession") {
          const std::string id =
              args == nullptr ? std::string() : StringArg(*args, "session_id");
          CloseSessionWindowFor(id);
          result->Success(flutter::EncodableValue(true));
          return;
        }
        if (call.method_name() == "listSessions") {
          flutter::EncodableList ids;
          for (const auto& entry : session_windows_) {
            ids.push_back(flutter::EncodableValue(
                ToUtf8(entry.second->session_id())));
          }
          result->Success(flutter::EncodableValue(ids));
          return;
        }
        result->NotImplemented();
      });
}

void FlutterWindow::OpenSessionWindow(
    const flutter::EncodableMap& args,
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  const std::string session_id = StringArg(args, "session_id");
  if (session_id.empty()) {
    result->Error("bad_args", "session_id is required");
    return;
  }
  if (!SessionWindowsEnabled()) {
    result->Error("unsupported",
                  "independent session windows are disabled (ISSUE-022)");
    return;
  }
  // Focus the existing window instead of duplicating it.
  for (const auto& entry : session_windows_) {
    if (ToUtf8(entry.second->session_id()) == session_id) {
      ::ShowWindow(entry.first, SW_SHOW);
      ::SetForegroundWindow(entry.first);
      result->Success(flutter::EncodableValue(static_cast<int>(1)));
      return;
    }
  }
  const std::string title = StringArg(args, "title");
  auto window = std::make_unique<SessionWindow>(ToWide(title), ToWide(session_id));
  window->SetOnClosed([this](HWND hwnd) {
    ::PostMessageW(GetHandle(), kSessionWindowClosed,
                   reinterpret_cast<WPARAM>(hwnd), 0);
  });
  if (!window->Open()) {
    result->Error("open_failed", "could not create the session window");
    return;
  }
  const HWND hwnd = window->handle();
  session_windows_[hwnd] = std::move(window);
  result->Success(flutter::EncodableValue(static_cast<int>(
      session_windows_.size())));
}

void FlutterWindow::CloseSessionWindowFor(const std::string& session_id) {
  for (const auto& entry : session_windows_) {
    if (ToUtf8(entry.second->session_id()) == session_id) {
      ::PostMessageW(entry.first, WM_CLOSE, 0, 0);
      return;
    }
  }
}

void FlutterWindow::OnDestroy() {
  session_windows_.clear();
  window_channel_.reset();
  if (tray_) {
    tray_->Remove();
    tray_.reset();
  }
  if (flutter_controller_) {
    flutter_controller_ = nullptr;
  }

  Win32Window::OnDestroy();
}

LRESULT
FlutterWindow::MessageHandler(HWND hwnd, UINT const message,
                              WPARAM const wparam,
                              LPARAM const lparam) noexcept {
  // Must run before Flutter sees the message: once the engine answers
  // WM_GETOBJECT the UIA bridge builds a semantics tree and every later
  // semantics update can hit the ISSUE-024 null dereference.
  if (UiaDisabled() && message == WM_GETOBJECT) {
    return 0;
  }

  // Give Flutter, including plugins, an opportunity to handle window messages.
  if (flutter_controller_) {
    std::optional<LRESULT> result =
        flutter_controller_->HandleTopLevelWindowProc(hwnd, message, wparam,
                                                      lparam);
    if (result) {
      return *result;
    }
  }

  if (message == kSessionWindowClosed) {
    session_windows_.erase(reinterpret_cast<HWND>(wparam));
    return 0;
  }

  if (tray_ && message == WM_COMMAND) {
    if (tray_->HandleCommand(wparam)) {
      return 0;
    }
  }

  if (tray_ && message == TrayIcon::kCallbackMessage) {
    if (tray_->HandleMessage(wparam, lparam)) {
      return 0;
    }
  }

  if (message == WM_CLOSE && tray_ && !tray_->quit_requested()) {
    // Close hides to the tray instead of quitting; the tray menu owns exit.
    ::ShowWindow(hwnd, SW_HIDE);
    tray_->ShowBalloonOnce();
    return 0;
  }

  switch (message) {
    case WM_FONTCHANGE:
      flutter_controller_->engine()->ReloadSystemFonts();
      break;
  }

  return Win32Window::MessageHandler(hwnd, message, wparam, lparam);
}
