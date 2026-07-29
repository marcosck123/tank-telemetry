from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware

from .alertas import MotorAlertas
from .api import router as api_router
from .config import configure_logging, settings
from .db import alertas_abertos, criar_pool
from .hub import ConnectionHub
from .ingest import ConsumerState, run_consumer

configure_logging(settings.log_level)

state = ConsumerState()
hub = ConnectionHub()
motor = MotorAlertas()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = await criar_pool(settings.database_url)
    app.state.pool = pool
    app.state.tanks_state = state
    app.state.hub = hub
    app.state.motor = motor
    consumer_task = asyncio.create_task(
        run_consumer(
            settings.mqtt_host, settings.mqtt_port, settings.mqtt_topic, pool, state, hub, motor
        )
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


app = FastAPI(title="TankFuel Telemetria - Camada 3", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.cors_origins],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/tanques")
async def tanques() -> dict[str, object]:
    return {
        tank_id: leitura.model_dump(mode="json")
        for tank_id, leitura in state.ultimas_leituras.items()
    }


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await hub.connect(websocket)
    try:
        abertos = await alertas_abertos(websocket.app.state.pool)
        await websocket.send_json(
            {
                "type": "snapshot",
                "tanques": [
                    leitura.model_dump(mode="json")
                    for leitura in state.ultimas_leituras.values()
                ],
                "alertas_abertos": jsonable_encoder(abertos),
            }
        )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(websocket)
