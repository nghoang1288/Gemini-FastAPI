import os
from pathlib import Path

import yaml

from app.utils import g_config
from app.utils.config import GeminiClientSettings

_CONFIG_PATH = Path(os.getenv("CONFIG_PATH", "config/config.yaml"))


def list_accounts() -> list[GeminiClientSettings]:
    return [client.model_copy() for client in g_config.gemini.clients]


def save_accounts(accounts: list[GeminiClientSettings]) -> None:
    if not accounts:
        raise ValueError("At least one Gemini account is required.")

    unique_ids = set()
    for account in accounts:
        if account.id in unique_ids:
            raise ValueError(f"Duplicate client id: {account.id}")
        unique_ids.add(account.id)

    if _CONFIG_PATH.exists():
        config_data = yaml.safe_load(_CONFIG_PATH.read_text(encoding="utf-8")) or {}
    else:
        config_data = {}

    gemini_cfg = config_data.setdefault("gemini", {})
    gemini_cfg["clients"] = [account.model_dump(mode="python") for account in accounts]

    _CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    _CONFIG_PATH.write_text(
        yaml.safe_dump(config_data, sort_keys=False, allow_unicode=False),
        encoding="utf-8",
    )

    g_config.gemini.clients = [account.model_copy() for account in accounts]
