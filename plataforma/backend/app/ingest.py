from __future__ import annotations

import asyncio
import json
import logging

import aiomqtt
import asyncpg
from pydantic import ValidationError

from .alertas import MotorAlertas
from .db import inserir_leitura
from .hub import ConnectionHub
from .models import LeituraIn

logger = logging.getLogger("ingest")

RECONNECT_BACKOFF_S = 3


class ConsumerState:
    def __init__(self) -> None:
        self.ultimas_leituras: dict[str, LeituraIn] = {}


def _log(nivel: int, evento: str, **campos: object) -> None:
    logger.log(nivel, json.dumps({"evento": evento, **campos}, default=str))


async def _processar_mensagem(
    payload: bytes,
    pool: asyncpg.Pool,
    state: ConsumerState,
    hub: ConnectionHub,
    motor: MotorAlertas,
) -> None:
    try:
        dados = json.loads(payload)
    except json.JSONDecodeError as exc:
        _log(logging.WARNING, "payload_invalido", motivo="json_invalido", erro=str(exc))
        return

    try:
        leitura = LeituraIn.model_validate(dados)
    except ValidationError as exc:
        _log(logging.WARNING, "payload_invalido", motivo="schema_invalido", erros=exc.errors())
        return

    await inserir_leitura(pool, leitura)
    state.ultimas_leituras[leitura.tank_id] = leitura
    _log(
        logging.DEBUG,
        "leitura_persistida",
        posto_id=leitura.posto_id,
        tank_id=leitura.tank_id,
    )

    try:
        await motor.processar(leitura, hub, pool)
    except Exception as exc:
        _log(
            logging.ERROR,
            "motor_alertas_falhou",
            tank_id=leitura.tank_id,
            erro=str(exc),
        )

    await hub.broadcast({"type": "leitura", "payload": leitura.model_dump(mode="json")})


async def run_consumer(
    host: str,
    port: int,
    topic: str,
    pool: asyncpg.Pool,
    state: ConsumerState,
    hub: ConnectionHub,
    motor: MotorAlertas,
) -> None:
    while True:
        try:
            async with aiomqtt.Client(hostname=host, port=port) as client:
                await client.subscribe(topic, qos=1)
                _log(logging.INFO, "mqtt_conectado", host=host, port=port, topic=topic)
                async for message in client.messages:
                    await _processar_mensagem(message.payload, pool, state, hub, motor)
        except aiomqtt.MqttError as exc:
            _log(
                logging.INFO,
                "mqtt_reconectando",
                erro=str(exc),
                backoff_s=RECONNECT_BACKOFF_S,
            )
            await asyncio.sleep(RECONNECT_BACKOFF_S)
