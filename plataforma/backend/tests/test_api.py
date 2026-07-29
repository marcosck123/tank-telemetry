from __future__ import annotations

from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.hub import ConnectionHub
from app.ingest import ConsumerState
from app.main import app
from app.models import LeituraIn


def _leitura(**overrides: object) -> LeituraIn:
    dados: dict[str, object] = {
        "posto_id": "posto-teste",
        "tank_id": "TQ-01",
        "produto": "diesel_s10",
        "ts": datetime.now(timezone.utc),
        "capacidade_l": 20000.0,
        "volume_l": 14230.5,
        "nivel_mm": 1820.0,
        "temperatura_c": 24.8,
        "agua_mm": 3.2,
    }
    dados.update(overrides)
    return LeituraIn(**dados)


@pytest_asyncio.fixture
async def client(pool):
    tanks_state = ConsumerState()
    tanks_state.ultimas_leituras["TQ-01"] = _leitura(tank_id="TQ-01")
    tanks_state.ultimas_leituras["TQ-02"] = _leitura(tank_id="TQ-02", produto="gasolina_comum")
    tanks_state.ultimas_leituras["TQ-03"] = _leitura(tank_id="TQ-03", produto="etanol")

    app.state.pool = pool
    app.state.tanks_state = tanks_state
    app.state.hub = ConnectionHub()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.mark.asyncio
async def test_health() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_listar_tanques_retorna_estado_atual(client: AsyncClient) -> None:
    resp = await client.get("/api/tanques")

    assert resp.status_code == 200
    corpo = resp.json()
    assert set(corpo.keys()) == {"TQ-01", "TQ-02", "TQ-03"}
    assert corpo["TQ-01"]["tank_id"] == "TQ-01"
    assert corpo["TQ-01"]["produto"] == "diesel_s10"


@pytest.mark.asyncio
async def test_obter_tanque_existente(client: AsyncClient) -> None:
    resp = await client.get("/api/tanques/TQ-02")

    assert resp.status_code == 200
    assert resp.json()["tank_id"] == "TQ-02"
    assert resp.json()["produto"] == "gasolina_comum"


@pytest.mark.asyncio
async def test_obter_tanque_inexistente_retorna_404(client: AsyncClient) -> None:
    resp = await client.get("/api/tanques/INEXISTENTE")

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_historico_tanque_existente_consulta_banco(client: AsyncClient) -> None:
    resp = await client.get("/api/tanques/TQ-01/historico", params={"minutos": 30})

    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_historico_usa_default_de_30_minutos(client: AsyncClient) -> None:
    resp = await client.get("/api/tanques/TQ-01/historico")

    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_historico_tanque_nunca_existente_retorna_404(client: AsyncClient) -> None:
    resp = await client.get("/api/tanques/INEXISTENTE/historico")

    assert resp.status_code == 404


@pytest.mark.parametrize("minutos", [0, -1, 1441, 10000])
@pytest.mark.asyncio
async def test_historico_minutos_fora_do_range_retorna_422(
    client: AsyncClient, minutos: int
) -> None:
    resp = await client.get("/api/tanques/TQ-01/historico", params={"minutos": minutos})

    assert resp.status_code == 422
