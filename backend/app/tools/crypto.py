import os
import json
from typing import Any, Dict
from cryptography.fernet import Fernet, InvalidToken
from app.config.config import settings

_EPHEMERAL_FERNET_KEY: bytes | None = None


def _get_fernet() -> Fernet:
    """
    Returns a Fernet instance backed by MCP_ENCRYPTION_KEY from environment/settings,
    or a freshly generated per-process ephemeral key (never hardcoded in source).
    """
    global _EPHEMERAL_FERNET_KEY
    key_str = (settings.MCP_ENCRYPTION_KEY or os.environ.get("MCP_ENCRYPTION_KEY", "")).strip()
    if key_str:
        return Fernet(key_str.encode("utf-8"))
    if _EPHEMERAL_FERNET_KEY is None:
        _EPHEMERAL_FERNET_KEY = Fernet.generate_key()
    return Fernet(_EPHEMERAL_FERNET_KEY)


def encrypt_credentials(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload).encode("utf-8")
    return _get_fernet().encrypt(raw).decode("utf-8")


def decrypt_credentials(token: str) -> Dict[str, Any]:
    if not token:
        raise ValueError("Connection credentials have been cleared or disconnected.")
    try:
        raw = _get_fernet().decrypt(token.encode("utf-8"))
        return json.loads(raw.decode("utf-8"))
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored connection credentials.") from exc
