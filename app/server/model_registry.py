from datetime import UTC, datetime

from gemini_webapi.constants import Model

from app.models import ModelData
from app.services import GeminiClientPool
from app.utils import g_config


def get_model_by_name(name: str) -> Model:
    """Retrieve a Model instance by name."""
    strategy = g_config.gemini.model_strategy
    custom_models = {m.model_name: m for m in g_config.gemini.models if m.model_name}

    if name in custom_models:
        return Model.from_dict(custom_models[name].model_dump())

    if strategy == "overwrite":
        raise ValueError(f"Model '{name}' not found in custom models (strategy='overwrite').")

    return Model.from_name(name)


async def get_available_models(pool: GeminiClientPool) -> list[ModelData]:
    """Return a list of available models based on config strategy and client state."""
    now = int(datetime.now(tz=UTC).timestamp())
    strategy = g_config.gemini.model_strategy
    models_data: list[ModelData] = []
    seen_model_ids: set[str] = set()

    for m in g_config.gemini.models:
        if m.model_name and m.model_name not in seen_model_ids:
            models_data.append(ModelData(id=m.model_name, created=now, owned_by="custom"))
            seen_model_ids.add(m.model_name)

    if strategy == "append":
        for client in pool.clients:
            if not client.running():
                continue

            client_models = client.list_models()
            if client_models:
                for available_model in client_models:
                    if available_model.id and available_model.id not in seen_model_ids:
                        models_data.append(
                            ModelData(
                                id=available_model.id,
                                created=now,
                                owned_by="gemini-web",
                            )
                        )
                        seen_model_ids.add(available_model.id)

    return models_data
