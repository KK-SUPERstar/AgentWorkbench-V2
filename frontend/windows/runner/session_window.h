#ifndef RUNNER_SESSION_WINDOW_H_
#define RUNNER_SESSION_WINDOW_H_

#include <flutter/dart_project.h>
#include <flutter/flutter_view_controller.h>
#include <windows.h>

#include <functional>
#include <memory>
#include <string>

#include "win32_window.h"

// Secondary top-level window that hosts its own Flutter engine.
//
// The engine runs the dedicated entrypoint `sessionWindowMain` with
// --session-id=<id>, so every window owns an independent chat view while
// sharing the single Python backend (attached through runtime/backend.json).
// B8-09: "independent session window, multiple instances allowed".
class SessionWindow : public Win32Window {
 public:
  SessionWindow(std::wstring title, std::wstring session_id);
  ~SessionWindow() override;

  SessionWindow(const SessionWindow&) = delete;
  SessionWindow& operator=(const SessionWindow&) = delete;

  bool Open();

  const std::wstring& session_id() const { return session_id_; }
  HWND handle() const { return hwnd_; }
  void SetOnClosed(std::function<void(HWND)> callback) {
    on_closed_ = std::move(callback);
  }

 protected:
  bool OnCreate() override;
  void OnDestroy() override;
  LRESULT MessageHandler(HWND window,
                         UINT const message,
                         WPARAM const wparam,
                         LPARAM const lparam) noexcept override;

 private:
  std::wstring title_;
  std::wstring session_id_;
  HWND hwnd_ = nullptr;
  std::unique_ptr<flutter::FlutterViewController> controller_;
  std::function<void(HWND)> on_closed_;
};

#endif  // RUNNER_SESSION_WINDOW_H_
