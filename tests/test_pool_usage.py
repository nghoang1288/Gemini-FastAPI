import asyncio

from app.services.pool import GeminiClientPool
from app.utils import g_config
from app.utils.config import GeminiClientSettings
from app.utils.singleton import Singleton


def test_pool_round_robin_updates_usage(monkeypatch):
    original_clients = list(g_config.gemini.clients)
    try:
        g_config.gemini.clients = [
            GeminiClientSettings(id="a1", secure_1psid="x", secure_1psidts="y"),
            GeminiClientSettings(id="a2", secure_1psid="x", secure_1psidts="y"),
        ]

        monkeypatch.setattr("app.services.client.GeminiClientWrapper.running", lambda self: True)

        Singleton._instances.pop(GeminiClientPool, None)
        pool = GeminiClientPool()

        first = asyncio.run(pool.acquire())
        second = asyncio.run(pool.acquire())
        assert first.id == "a1"
        assert second.id == "a2"

        usage = pool.usage_stats()["per_client"]
        assert usage["a1"]["selected"] == 1
        assert usage["a2"]["selected"] == 1
    finally:
        g_config.gemini.clients = original_clients
        Singleton._instances.pop(GeminiClientPool, None)
