from __future__ import annotations

import json

import pytest

from app.hub import ConnectionHub


class FakeWebSocket:
    def __init__(self, *, fail: bool = False) -> None:
        self.accepted = False
        self.sent: list[str] = []
        self.fail = fail

    async def accept(self) -> None:
        self.accepted = True

    async def send_text(self, data: str) -> None:
        if self.fail:
            raise RuntimeError("conexao morta")
        self.sent.append(data)


@pytest.mark.asyncio
async def test_broadcast_entrega_a_todos_conectados() -> None:
    hub = ConnectionHub()
    ws1 = FakeWebSocket()
    ws2 = FakeWebSocket()
    await hub.connect(ws1)
    await hub.connect(ws2)

    evento = {"type": "leitura", "payload": {"tank_id": "TQ-01"}}
    await hub.broadcast(evento)

    assert ws1.accepted and ws2.accepted
    assert len(ws1.sent) == 1
    assert len(ws2.sent) == 1
    assert json.loads(ws1.sent[0]) == evento
    assert json.loads(ws2.sent[0]) == evento


@pytest.mark.asyncio
async def test_cliente_que_falha_e_removido_sem_impedir_entrega_aos_demais() -> None:
    hub = ConnectionHub()
    ws_ok = FakeWebSocket()
    ws_morto = FakeWebSocket(fail=True)
    await hub.connect(ws_ok)
    await hub.connect(ws_morto)

    await hub.broadcast({"type": "leitura"})

    assert len(ws_ok.sent) == 1
    assert ws_morto.sent == []

    # ws_morto foi removido do hub; mesmo que "voltasse a vida" não deve
    # mais receber nada, e o broadcast continua entregando aos demais.
    ws_morto.fail = False
    await hub.broadcast({"type": "leitura"})

    assert len(ws_ok.sent) == 2
    assert ws_morto.sent == []


@pytest.mark.asyncio
async def test_disconnect_remove_do_conjunto() -> None:
    hub = ConnectionHub()
    ws = FakeWebSocket()
    await hub.connect(ws)

    hub.disconnect(ws)
    await hub.broadcast({"type": "leitura"})

    assert ws.sent == []


@pytest.mark.asyncio
async def test_broadcast_sem_conexoes_nao_falha() -> None:
    hub = ConnectionHub()

    await hub.broadcast({"type": "leitura"})
