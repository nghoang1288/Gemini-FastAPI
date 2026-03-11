from pathlib import Path

import pytest

from app.services import account_manager
from app.utils import g_config
from app.utils.config import GeminiClientSettings


def test_save_accounts_writes_config_and_updates_memory(tmp_path: Path, monkeypatch):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("gemini:\n  clients: []\n", encoding="utf-8")
    monkeypatch.setattr(account_manager, "_CONFIG_PATH", config_file)

    original_clients = list(g_config.gemini.clients)
    try:
        accounts = [
            GeminiClientSettings(id="id-1", secure_1psid="p1", secure_1psidts="ts1"),
            GeminiClientSettings(id="id-2", secure_1psid="p2", secure_1psidts="ts2"),
        ]
        account_manager.save_accounts(accounts)
        saved = config_file.read_text(encoding="utf-8")
        assert "id-1" in saved
        assert "id-2" in saved
        assert len(g_config.gemini.clients) == 2
    finally:
        g_config.gemini.clients = original_clients


def test_save_accounts_rejects_duplicate_ids():
    with pytest.raises(ValueError):
        account_manager.save_accounts(
            [
                GeminiClientSettings(id="same", secure_1psid="a", secure_1psidts="b"),
                GeminiClientSettings(id="same", secure_1psid="c", secure_1psidts="d"),
            ]
        )
