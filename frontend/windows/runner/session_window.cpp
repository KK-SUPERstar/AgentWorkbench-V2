#include "session_window.h"

#include <string>
#include <vector>

#include <cstdio>
#include <optional>

namespace {

// Diagnostic breadcrumbs (AW_SESSION_TRACE=1) so a native crash can be located
// from a plain file instead of a debugger.
void Trace(const char* step) {
  char enabled[4] = {};
  if (::GetEnvironmentVariableA("AW_SESSION_TRACE", enabled, 4) == 0 ||
      enabled[0] != '1') {
    return;
  }
  char path[MAX_PATH] = {};
  if (::GetEnvironmentVariableA("TEMP", path, MAX_PATH) == 0) {
    return;
  }
  std::string file = std::string(path) + "\\aw_session_trace.log";
  FILE* handle = nullptr;
  if (fopen_s(&handle, file.c_str(), "a") == 0 && handle != nullptr) {
    fprintf(handle, "%lu %s\n", ::GetCurrentThreadId(), step);
    fflush(handle);
    fclose(handle);
  }
}

// UTF-16 -> UTF-8, used for the entrypoint arguments the embedder expects.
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

}  // namespace

SessionWindow::SessionWindow(std::wstring title, std::wstring session_id)
    : title_(std::move(title)), session_id_(std::move(session_id)) {}

SessionWindow::~SessionWindow() = default;

bool SessionWindow::Open() {
  const std::wstring caption =
      title_.empty() ? L"AgentWorkbench" : title_ + L" - AgentWorkbench";
  if (!Create(caption, Point(80, 80), Size(1100, 820))) {
    return false;
  }
  SetQuitOnClose(false);
  return true;
}

bool SessionWindow::OnCreate() {
  Trace("on_create_begin");
  if (!Win32Window::OnCreate()) {
    return false;
  }
  hwnd_ = GetHandle();

  RECT frame = GetClientArea();
  flutter::DartProject project(L"data");
  char entrypoint[64] = {};
  if (::GetEnvironmentVariableA("AW_SESSION_ENTRYPOINT", entrypoint, 64) > 0) {
    project.set_dart_entrypoint(entrypoint);
  } else {
    project.set_dart_entrypoint("sessionWindowMain");
  }
  std::vector<std::string> args;
  args.push_back("--session-id=" + ToUtf8(session_id_));
  project.set_dart_entrypoint_arguments(std::move(args));

  char impeller[8] = {};
  if (::GetEnvironmentVariableA("AW_SESSION_IMPELLER", impeller, 8) > 0 &&
      impeller[0] == '0') {
    project.set_impeller_switch(flutter::ImpellerSwitch::Disabled);
  }
  char policy[8] = {};
  if (::GetEnvironmentVariableA("AW_SESSION_THREAD", policy, 8) > 0 &&
      policy[0] == '1') {
    project.set_ui_thread_policy(flutter::UIThreadPolicy::RunOnSeparateThread);
  }

  controller_ = std::make_unique<flutter::FlutterViewController>(
      frame.right - frame.left, frame.bottom - frame.top, project);
  Trace("controller_created");
  if (!controller_->engine() || !controller_->view()) {
    Trace("controller_invalid");
    return false;
  }
  SetChildContent(controller_->view()->GetNativeWindow());
  controller_->engine()->SetNextFrameCallback([&]() {
    Trace("first_frame");
    this->Show();
  });
  controller_->ForceRedraw();
  Trace("on_create_end");
  return true;
}

void SessionWindow::OnDestroy() {
  Trace("on_destroy_begin");
  if (controller_) {
    controller_ = nullptr;
  }
  Trace("controller_released");
  if (on_closed_) {
    on_closed_(hwnd_);
  }
  Win32Window::OnDestroy();
  Trace("on_destroy_end");
}

LRESULT SessionWindow::MessageHandler(HWND hwnd,
                                      UINT const message,
                                      WPARAM const wparam,
                                      LPARAM const lparam) noexcept {
  if (controller_) {
    std::optional<LRESULT> result =
        controller_->HandleTopLevelWindowProc(hwnd, message, wparam, lparam);
    if (result) {
      return *result;
    }
  }
  return Win32Window::MessageHandler(hwnd, message, wparam, lparam);
}
