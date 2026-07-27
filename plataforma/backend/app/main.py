from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from .config import configure_logging, settings
from .db import criar_pool
from .ingest import ConsumerState, run_consumer

configure_logging(settings.log_level)

state = ConsumerState()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = await criar_pool(settings.database_url)
    app.state.pool = pool
    consumer_task = asyncio.create_task(
        run_consumer(settings.mqtt_host, settings.mqtt_port, settings.mqtt_topic, pool, state)
    )
    try:
        yield
    finally:
        consumer_task.cancel()
        try:
            await consumer_task
        except asyncio.CancelledError:
            pass
        await pool.close()


app = FastAPI(title="TankFuel Telemetria - Camada 1", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/tanques")
async def tanques() -> dict[str, object]:
    return {
        tank_id: leitura.model_dump(mode="json")
        for tank_id, leitura in state.ultimas_leituras.items()
    }
