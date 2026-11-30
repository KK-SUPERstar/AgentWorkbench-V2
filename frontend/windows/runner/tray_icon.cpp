#include "tray_icon.h"

#include <shlobj.h>
#include <shellapi.h>

#include <string>

#include "resource.h"

namespace {

constexpr UINT kIconId = 1;
constexpr wchar_t kTooltip[] = L"AgentWorkbench";

// UI strings are escaped so the file stays pure ASCII and compiles under the
// MSVC codepage-936 default without C4819 (which is treated as an error here).
constexpr wchar_t kInfoTitle[] = L"AgentWorkbench \u4ecd\u5728\u8fd0\u884c";
constexpr wchar_t kInfoText[] =
    L"\u7a97\u53e3\u5df2\u6700\u5c0f\u5316\u5230\u6258\u76d8\u3002"
    L"\u53cc\u51fb\u56fe\u6807\u53ef\u6062\u590d\uff0c"
    L"\u53f3\u952e\u53ef\u9009\u62e9\u9000\u51fa\u3002";
constexpr wchar_t kMenuShowLabel[] = L"\u663e\u793a\u4e3b\u7a97\u53e3";
constexpr wchar_t kMenuExitLabel[] = L"\u9000\u51fa";

// %LOCALAPPDATA%\AgentWorkbench\tray_hint_shown
std::wstring HintMarkerPath() {
  PWSTR local_app_data = nullptr;
  std::wstring path;
  if (SUCCEEDED(::SHGetKnownFolderPath(FOLDERID_LocalAppData, 0, nullptr,
                                       &local_app_data))) {
    path = local_app_data;
    ::CoTaskMemFree(local_app_data);
  }
  if (path.empty()) {
    return path;
  }
  path += L"\\AgentWorkbench";
  ::CreateDirectoryW(path.c_str(), nullptr);
  path += L"\\tray_hint_shown";
  return path;
}

bool FileExists(const std::wstring& path) {
  if (path.empty()) {
    return false;
  }
  const DWORD attributes = ::GetFileAttributesW(path.c_str());
  return attributes != INVALID_FILE_ATTRIBUTES;
}

void TouchFile(const std::wstring& path) {
  if (path.empty()) {
    return;
  }
  HANDLE handle = ::CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr,
                                CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
  if (handle != INVALID_HANDLE_VALUE) {
    ::CloseHandle(handle);
  }
}

}  // namespace

TrayIcon::TrayIcon(HWND window) : window_(window) {}

TrayIcon::~TrayIcon() { Remove(); }

bool TrayIcon::Add() {
  if (added_ || window_ == nullptr) {
    return added_;
  }
  data_ = {};
  data_.cbSize = sizeof(NOTIFYICONDATAW);
  data_.hWnd = window_;
  data_.uID = kIconId;
  data_.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
  data_.uCallbackMessage = kCallbackMessage;
  data_.hIcon = ::LoadIconW(::GetModuleHandleW(nullptr),
                            MAKEINTRESOURCEW(IDI_APP_ICON));
  if (data_.hIcon == nullptr) {
    data_.hIcon = ::LoadIconW(nullptr, IDI_APPLICATION);
  }
  wcscpy_s(data_.szTip, kTooltip);
  added_ = ::Shell_NotifyIconW(NIM_ADD, &data_) != FALSE;
  return added_;
}

void TrayIcon::Remove() {
  if (!added_) {
    return;
  }
  ::Shell_NotifyIconW(NIM_DELETE, &data_);
  added_ = false;
}

void TrayIcon::ShowBalloonOnce() {
  if (!added_) {
    return;
  }
  const std::wstring marker = HintMarkerPath();
  if (FileExists(marker)) {
    return;
  }
  data_.uFlags = NIF_INFO;
  data_.dwInfoFlags = NIIF_INFO;
  wcscpy_s(data_.szInfoTitle, kInfoTitle);
  wcscpy_s(data_.szInfo, kInfoText);
  ::Shell_NotifyIconW(NIM_MODIFY, &data_);
  data_.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
  TouchFile(marker);
}

void TrayIcon::ShowMainWindow() {
  if (window_ == nullptr) {
    return;
  }
  if (::IsIconic(window_)) {
    ::ShowWindow(window_, SW_RESTORE);
  } else {
    ::ShowWindow(window_, SW_SHOW);
  }
  ::SetForegroundWindow(window_);
}

void TrayIcon::RequestQuit() {
  quit_requested_ = true;
  Remove();
  if (window_ != nullptr) {
    ::DestroyWindow(window_);
  }
}

bool TrayIcon::HandleCommand(WPARAM wparam) {
  const UINT command = LOWORD(wparam);
  if (command == kMenuShow) {
    ShowMainWindow();
    return true;
  }
  if (command == kMenuExit) {
    RequestQuit();
    return true;
  }
  return false;
}

bool TrayIcon::HandleMessage(WPARAM wparam, LPARAM lparam) {
  if (static_cast<UINT>(wparam) != kIconId) {
    return false;
  }
  switch (LOWORD(lparam)) {
    case WM_LBUTTONDBLCLK:
      ShowMainWindow();
      return true;
    case WM_RBUTTONUP:
    case WM_CONTEXTMENU: {
      HMENU menu = ::CreatePopupMenu();
      if (menu == nullptr) {
        return true;
      }
      ::AppendMenuW(menu, MF_STRING, kMenuShow, kMenuShowLabel);
      ::AppendMenuW(menu, MF_SEPARATOR, 0, nullptr);
      ::AppendMenuW(menu, MF_STRING, kMenuExit, kMenuExitLabel);
      POINT cursor;
      ::GetCursorPos(&cursor);
      ::SetForegroundWindow(window_);
      const UINT command = ::TrackPopupMenu(
          menu, TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_NONOTIFY, cursor.x,
          cursor.y, 0, window_, nullptr);
      ::DestroyMenu(menu);
      ::PostMessageW(window_, WM_NULL, 0, 0);
      HandleCommand(command);
      return true;
    }
    default:
      return true;
  }
}
