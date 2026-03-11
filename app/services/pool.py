import asyncio
from collections import deque
from datetime import UTC, datetime

from loguru import logger

from app.utils import g_config
from app.utils.singleton import Singleton

from .client import GeminiClientWrapper


class GeminiClientPool(metaclass=Singleton):
    """Pool of GeminiClient instances identified by unique ids."""

    def __init__(self) -> None:
        self._clients: list[GeminiClientWrapper] = []
        self._id_map: dict[str, GeminiClientWrapper] = {}
        self._round_robin: deque[GeminiClientWrapper] = deque()
        self._restart_locks: dict[str, asyncio.Lock] = {}
        self._usage: dict[str, dict[str, int | str | None]] = {}

        self._load_clients_from_config()

    def _load_clients_from_config(self) -> None:
        if len(g_config.gemini.clients) == 0:
            raise ValueError("No Gemini clients configured")

        previous_usage = self._usage.copy()

        self._clients = []
        self._id_map = {}
        self._round_robin = deque()
        self._restart_locks = {}
        self._usage = {}

        for config_client in g_config.gemini.clients:
            client = GeminiClientWrapper(
                client_id=config_client.id,
                **config_client.model_dump(exclude={"id"}),
            )
            self._clients.append(client)
            self._id_map[config_client.id] = client
            self._round_robin.append(client)
            self._restart_locks[config_client.id] = asyncio.Lock()
            previous = previous_usage.get(config_client.id, {})
            self._usage[config_client.id] = {
                "selected": int(previous.get("selected", 0) or 0),
                "success": int(previous.get("success", 0) or 0),
                "failure": int(previous.get("failure", 0) or 0),
                "last_used": previous.get("last_used"),
                "last_error": previous.get("last_error"),
            }

    async def init(self) -> None:
        """Initialize all clients in the pool."""
        async def _init_client(client: GeminiClientWrapper) -> bool:
            if client.running():
                return True
            try:
                await client.init()
            except Exception:
                logger.exception(f"Failed to initialize client {client.id}")
            return client.running()

        results = await asyncio.gather(*[_init_client(client) for client in self._clients])
        success_count = sum(1 for is_ready in results if is_ready)

        if success_count == 0:
            raise RuntimeError("Failed to initialize any Gemini clients")

    async def acquire(self, client_id: str | None = None) -> GeminiClientWrapper:
        """Return a healthy client by id or using round-robin."""
        if not self._round_robin:
            raise RuntimeError("No Gemini clients configured")

        if client_id:
            client = self._id_map.get(client_id)
            if not client:
                raise ValueError(f"Client id {client_id} not found")
            if await self._ensure_client_ready(client):
                self._mark_selected(client.id)
                return client
            self.report_request_result(
                client.id,
                success=False,
                error=f"Gemini client {client_id} could not be restarted",
            )
            raise RuntimeError(
                f"Gemini client {client_id} is not running and could not be restarted"
            )

        for _ in range(len(self._round_robin)):
            client = self._round_robin[0]
            self._round_robin.rotate(-1)
            if await self._ensure_client_ready(client):
                self._mark_selected(client.id)
                return client

        raise RuntimeError("No Gemini clients are currently available")

    async def _ensure_client_ready(self, client: GeminiClientWrapper) -> bool:
        """Make sure the client is running, attempting a restart if needed."""
        if client.running():
            return True

        lock = self._restart_locks.get(client.id)
        if lock is None:
            return False

        async with lock:
            if client.running():
                return True

            try:
                await client.init()
                logger.info(f"Restarted Gemini client {client.id} after it stopped.")
                return True
            except Exception:
                logger.exception(f"Failed to restart Gemini client {client.id}")
                return False

    @property
    def clients(self) -> list[GeminiClientWrapper]:
        """Return managed clients."""
        return self._clients

    def status(self) -> dict[str, bool]:
        """Return running status for each client."""
        return {client.id: client.running() for client in self._clients}

    def _mark_selected(self, client_id: str) -> None:
        usage = self._usage.get(client_id)
        if not usage:
            return
        usage["selected"] = int(usage["selected"] or 0) + 1
        usage["last_used"] = datetime.now(tz=UTC).isoformat()

    def report_request_result(self, client_id: str, success: bool, error: str | None = None) -> None:
        usage = self._usage.get(client_id)
        if not usage:
            return
        key = "success" if success else "failure"
        usage[key] = int(usage[key] or 0) + 1
        usage["last_used"] = datetime.now(tz=UTC).isoformat()
        if error:
            usage["last_error"] = error
        elif success:
            usage["last_error"] = None

    def usage_stats(self) -> dict[str, object]:
        return {
            "total_clients": len(self._clients),
            "round_robin_order": [client.id for client in self._round_robin],
            "status": self.status(),
            "per_client": self._usage,
        }

    async def reload(self, init_clients: bool = True) -> None:
        """Reload clients from in-memory config and optionally initialize them."""
        self._load_clients_from_config()
        if init_clients:
            await self.init()
