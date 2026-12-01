from __future__ import annotations

from agent_workbench.security import dpapi
from agent_workbench.storage.repositories import SecretRepository


class CredentialError(RuntimeError):
    pass


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "••••"
    return f"{value[:4]}…{value[-4:]}"


class CredentialStore:
    """API keys are encrypted with Windows DPAPI and stored as opaque blobs."""

    def __init__(self, secrets: SecretRepository):
        self.secrets = secrets

    def save(self, secret_id: str, plaintext: str) -> str:
        if not plaintext:
            raise CredentialError("API Key 不能为空")
        try:
            ciphertext = dpapi.protect(plaintext.encode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise CredentialError(f"凭据加密失败: {exc}") from exc
        self.secrets.put(secret_id, ciphertext)
        return secret_id

    def load(self, secret_id: str | None) -> str | None:
        if not secret_id:
            return None
        blob = self.secrets.get(secret_id)
        if blob is None:
            return None
        try:
            return dpapi.unprotect(blob).decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            raise CredentialError(f"凭据解密失败: {exc}") from exc

    def delete(self, secret_id: str | None) -> None:
        if secret_id:
            self.secrets.delete(secret_id)
