from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SECRETS_DIR = Path("/run/secrets")


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Settings:
    max_bot_token: str
    bot_api_key: str
    api_base_url: str
    managers_chat_id: int | None
    draft_ttl_hours: int
    log_level: str

    @classmethod
    def from_env(cls) -> Settings:
        max_bot_token = _require_secret("MAX_BOT_TOKEN", "max_bot_token", min_length=10)
        bot_api_key = _require_secret("BOT_API_KEY", "bot_api_key", min_length=24)
        api_base_url = os.environ.get("API_BASE_URL", "http://localhost:8000").rstrip("/")
        managers_chat_id = _read_optional_int("MANAGERS_CHAT_ID")
        draft_ttl_hours = _read_positive_int("DRAFT_TTL_HOURS", 168)
        log_level = os.environ.get("LOG_LEVEL", "INFO").upper()

        return cls(
            max_bot_token=max_bot_token,
            bot_api_key=bot_api_key,
            api_base_url=api_base_url,
            managers_chat_id=managers_chat_id,
            draft_ttl_hours=draft_ttl_hours,
            log_level=log_level,
        )


def _require_secret(env_name: str, secret_name: str, *, min_length: int) -> str:
    value = _read_optional_secret(env_name, secret_name)
    if not value:
        raise ConfigError(
            f"Required secret '{env_name}' is not set "
            f"(checked {env_name}_FILE, /run/secrets/{secret_name}, and {env_name})"
        )
    if len(value) < min_length:
        raise ConfigError(f"Secret '{env_name}' must be at least {min_length} characters long")
    return value


def _read_optional_secret(env_name: str, secret_name: str) -> str | None:
    file_env = os.environ.get(f"{env_name}_FILE", "").strip()
    if file_env:
        return _read_secret_file(Path(file_env), env_name)

    podman_secret = SECRETS_DIR / secret_name
    if podman_secret.is_file():
        return _read_secret_file(podman_secret, env_name)

    env_val = os.environ.get(env_name, "").strip()
    return env_val or None


def _read_secret_file(path: Path, env_name: str) -> str:
    try:
        content = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ConfigError(f"Failed to read secret file '{path}' for '{env_name}': {exc}") from exc
    if not content:
        raise ConfigError(f"Secret file '{path}' for '{env_name}' is empty")
    return content


def _read_optional_int(env_name: str) -> int | None:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"Environment variable '{env_name}' must be an integer") from exc


def _read_positive_int(env_name: str, default: int) -> int:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"Environment variable '{env_name}' must be an integer") from exc
    if value <= 0:
        raise ConfigError(f"Environment variable '{env_name}' must be positive")
    return value
