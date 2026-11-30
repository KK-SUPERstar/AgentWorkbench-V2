#ifndef RUNNER_TRAY_ICON_H_
#define RUNNER_TRAY_ICON_H_

#include <windows.h>

// Win32 notification-area icon for the main window.
//
// Owned by FlutterWindow: the window forwards its callback message here. The
// class is intentionally dependency-free (Shell_NotifyIconW only) because the
// pub.dev tray plugins moved to the nativeapi runtime and no longer register a
// Windows CMake plugin (ISSUE-019).
class TrayIcon {
 public:
  // Custom window message used by the shell to notify icon events.
  static constexpr UINT kCallbackMessage = WM_APP + 101;

  // Context-menu command ids.
  static constexpr UINT kMenuShow = 40001;
  static constexpr UINT kMenuExit = 40002;

  explicit TrayIcon(HWND window);
  ~TrayIcon();

  TrayIcon(const TrayIcon&) = delete;
  TrayIcon& operator=(const TrayIcon&) = delete;

  // Adds the icon; returns false when the shell refuses it.
  bool Add();

  // Removes the icon (safe to call more than once).
  void Remove();

  // Shows the "still running in the tray" balloon the first time only.
  // The marker lives in %LOCALAPPDATA%\AgentWorkbench\tray_hint_shown.
  void ShowBalloonOnce();

  // Handles kCallbackMessage payloads. Returns true when the message belonged
  // to the tray icon.
  bool HandleMessage(WPARAM wparam, LPARAM lparam);

  // Handles WM_COMMAND menu ids (kMenuShow / kMenuExit) so the same commands
  // work from the popup menu and from keyboard/automation paths.
  bool HandleCommand(WPARAM wparam);

  // True once the user chose the tray "exit" entry.
  bool quit_requested() const { return quit_requested_; }

 private:
  void ShowMainWindow();
  void RequestQuit();

  HWND window_;
  bool added_ = false;
  bool quit_requested_ = false;
  NOTIFYICONDATAW data_{};
};

#endif  // RUNNER_TRAY_ICON_H_
