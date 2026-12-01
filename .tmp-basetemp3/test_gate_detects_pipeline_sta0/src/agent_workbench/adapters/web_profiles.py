"""Web 账号（浏览器 Profile）与 Web 会话绑定。

一个"Web 账号"= 一个独立的 Chromium persistent profile 目录。登录由用户在
可见浏览器窗口里完成，程序不读取、不导出 Cookie；不同账号 = 不同目录，
因此天然隔离。平台差异只体现在选择器预设里，通用交互仍在
`web_playwright.WebPlaywrightAdapter`。

这里只放持久化，不启动浏览器；浏览器生命周期见 `web_browser.py`。
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from agent_workbench.adapters.web_playwright import WebChatProfile
from agent_workbench.config import app_data_dir

# --------------------------------------------------------------------------
# platform presets
# --------------------------------------------------------------------------
OPEN_WEBUI_SELECTORS: dict[str, Any] = dict(
    input_selector="#chat-input",                       # tiptap contenteditable
    send_selector="",                                   # 用 Enter 发送，避免依赖按钮状态
    stop_selector='button[aria-label="停止"]',
    assistant_selector='div[id^="message-"]:not(.user-message):not(#message-input-container)',
    assistant_text_selector=".markdown-prose",
    user_selector=".user-message",
    copy_selector='button[aria-label="复制"]',
    new_chat_selector='button[aria-label="新对话"]',
    login_selector="#chat-input",
    model_button_selector="#model-selector-model-button",
    dismiss_texts=("确认，开始使用！",),
)

PLATFORM_PRESETS: dict[str, dict[str, Any]] = {
    "open-webui": {
        "label": "Open WebUI",
        "default_url": "http://127.0.0.1:8080",
        "selectors": OPEN_WEBUI_SELECTORS,
        "note": "本机或自建 Open WebUI；账号由用户在该页面自行登录。",
    },
}


def web_profiles_root() -> Path:
    return app_data_dir() / "web_profiles"


def _slug(text: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-").lower()
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]
    if not base:
        return f"web-{digest}"
    if re.search(r"[^\x00-\x7F]", text):
        # 中文名不能只靠 ASCII 部分区分（否则"管理员/测试账号"会撞成同一个 id）
        return f"{base[:32]}-{digest}"
    return base[:40]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# --------------------------------------------------------------------------
# account record
# --------------------------------------------------------------------------
@dataclass
class WebAccount:
    id: str
    label: str
    platform: str
    url: str
    user_data_dir: str
    headless: bool = True
    created_at: str = field(default_factory=_now)
    last_used_at: str = ""

    def to_web_profile(self) -> WebChatProfile:
        preset = PLATFORM_PRESETS.get(self.platform) or PLATFORM_PRESETS["open-webui"]
        selectors = dict(preset["selectors"])
        return WebChatProfile(
            name=self.platform,
            url=self.url,
            headless=self.headless,
            user_data_dir=self.user_data_dir,
            **selectors,
        )

    def public(self) -> dict[str, Any]:
        return asdict(self)


class WebAccountStore:
    """账号清单（JSON），与浏览器目录分开保存。"""

    def __init__(self, path: Path | None = None, root: Path | None = None):
        self.path = path or (app_data_dir() / "web_accounts.json")
        self.root = root or web_profiles_root()

    def _load(self) -> list[WebAccount]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []
        items = raw.get("accounts") if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            return []
        accounts: list[WebAccount] = []
        for item in items:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            try:
                accounts.append(
                    WebAccount(
                        id=str(item["id"]),
                        label=str(item.get("label") or item["id"]),
                        platform=str(item.get("platform") or "open-webui"),
                        url=str(item.get("url") or ""),
                        user_data_dir=str(item.get("user_data_dir") or ""),
                        headless=bool(item.get("headless", True)),
                        created_at=str(item.get("created_at") or ""),
                        last_used_at=str(item.get("last_used_at") or ""),
                    )
                )
            except Exception:
                continue
        return accounts

    def _save(self, accounts: list[WebAccount]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"accounts": [a.public() for a in accounts]}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def existing_profile_dirs(self) -> list[str]:
        """已有浏览器目录名（用于"复用之前登录过的账号"）。"""
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir() if p.is_dir() and not p.name.startswith("."))

    def list(self) -> list[WebAccount]:
        return self._load()

    def get(self, account_id: str) -> WebAccount | None:
        for account in self._load():
            if account.id == account_id:
                return account
        return None

    def create(
        self,
        *,
        label: str,
        url: str,
        platform: str = "open-webui",
        user_data_dir: str | None = None,
        headless: bool = True,
    ) -> WebAccount:
        label = label.strip()
        url = url.strip().rstrip("/")
        if not label:
            raise ValueError("账号名称不能为空")
        if not re.match(r"^https?://", url):
            raise ValueError("地址必须以 http:// 或 https:// 开头")
        if platform not in PLATFORM_PRESETS:
            raise ValueError(f"暂不支持该平台：{platform}")

        accounts = self._load()
        account_id = _slug(label)
        if any(a.id == account_id for a in accounts):
            raise ValueError(f"账号已存在：{label}")
        directory = Path(user_data_dir).expanduser() if user_data_dir else self.root / account_id
        directory.mkdir(parents=True, exist_ok=True)
        account = WebAccount(
            id=account_id,
            label=label,
            platform=platform,
            url=url,
            user_data_dir=str(directory),
            headless=headless,
        )
        accounts.append(account)
        self._save(accounts)
        return account

    def delete(self, account_id: str) -> bool:
        accounts = self._load()
        kept = [a for a in accounts if a.id != account_id]
        if len(kept) == len(accounts):
            return False
        self._save(kept)
        return True

    def touch(self, account_id: str) -> None:
        accounts = self._load()
        changed = False
        for account in accounts:
            if account.id == account_id:
                account.last_used_at = _now()
                changed = True
        if changed:
            self._save(accounts)


# --------------------------------------------------------------------------
# session -> account / conversation url
# --------------------------------------------------------------------------
class WebSessionStore:
    """记住某个会话用哪个 Web 账号、上次停在哪个对话地址。

    会话恢复靠两件事：账号目录（浏览器登录态）与对话 URL（平台侧历史）。
    不在本地复制网页消息，避免两套上下文不一致。
    """

    def __init__(self, path: Path | None = None):
        self.path = path or (app_data_dir() / "web_sessions.json")

    def _load(self, *, strict: bool = False) -> dict[str, dict[str, str]]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            if strict:
                raise
            return {}
        return {
            str(k): {str(vk): str(vv) for vk, vv in v.items()}
            for k, v in raw.items()
            if isinstance(v, dict)
        }

    def _save(self, data: dict[str, dict[str, str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def bind(self, session_id: str, account_id: str) -> None:
        data = self._load()
        data.setdefault(session_id, {})["account_id"] = account_id
        self._save(data)

    def get(self, session_id: str) -> dict[str, str]:
        return dict(self._load().get(session_id) or {})

    def set_conversation_url(self, session_id: str, url: str) -> None:
        data = self._load()
        if not url:
            return
        data.setdefault(session_id, {})["conversation_url"] = url
        self._save(data)

    def clear(self, session_id: str) -> None:
        data = self._load(strict=True)
        if data.pop(session_id, None) is not None:
            self._save(data)


def open_webui_profile(
    base_url: str, user_data_dir: str | None = None, headless: bool = True
) -> WebChatProfile:
    """兼容旧脚本的构造入口；GUI 走 WebAccount.to_web_profile()。"""
    return WebChatProfile(
        name="open-webui",
        url=base_url.rstrip("/") + "/",
        headless=headless,
        user_data_dir=user_data_dir,
        **OPEN_WEBUI_SELECTORS,
    )
