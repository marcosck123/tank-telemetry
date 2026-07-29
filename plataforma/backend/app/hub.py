from __future__ import annotations

import json
import logging

from fastapi import WebSocket

logger = logging.getLogger("hub")


class ConnectionHub:
    """Mantém o conjunto de WebSockets ativos e faz broadcast de eventos."""

    def __init__(self) -> None:
        self._conexoes: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._conexoes.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._conexoes.discard(websocket)

    async def broadcast(self, evento: dict) -> None:
        if not self._conexoes:
            return
        payload = json.dumps(evento, default=str)
        mortas: list[WebSocket] = []
        for websocket in list(self._conexoes):
            try:
                await websocket.send_text(payload)
            except Exception as exc:
                logger.warning(
                    json.dumps({"evento": "ws_envio_falhou", "erro": str(exc)})
                )
                mortas.append(websocket)
        for websocket in mortas:
            self._conexoes.discard(websocket)
