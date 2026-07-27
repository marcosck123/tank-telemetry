from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from pydantic import ValidationError

from app.db import criar_pool, inserir_leitura, leituras_recentes
from app.models import LeituraIn

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://tele:tele@localhost:5432/telemetria"
)


@pytest_asyncio.fixture
async def pool():
    p = await criar_pool(TEST_DATABASE_URL)
    yield p
    await p.close()


def _leitura(**overrides: object) -> LeituraIn:
    dados: dict[str, object] = {
        "posto_id": "posto-teste",
        "tank_id": f"TQ-TEST-{uuid.uuid4().hex[:8]}",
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


@pytest.mark.asyncio
async def test_leitura_valida_persiste_e_e_consultavel(pool):
    leitura = _leitura()

    await inserir_leitura(pool, leitura)
    try:
        recentes = await leituras_recentes(pool, leitura.tank_id, limite=10)

        assert len(recentes) == 1
        registro = recentes[0]
        assert registro["posto_id"] == leitura.posto_id
        assert registro["tank_id"] == leitura.tank_id
        assert registro["produto"] == leitura.produto
        assert registro["capacidade_l"] == pytest.approx(leitura.capacidade_l)
        assert registro["volume_l"] == pytest.approx(leitura.volume_l)
        assert registro["nivel_mm"] == pytest.approx(leitura.nivel_mm)
        assert registro["temperatura_c"] == pytest.approx(leitura.temperatura_c)
        assert registro["agua_mm"] == pytest.approx(leitura.agua_mm)
    finally:
        await pool.execute("DELETE FROM leituras WHERE tank_id = $1", leitura.tank_id)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"posto_id": "posto-001", "tank_id": "TQ-01"},
        {
            "posto_id": "posto-001",
            "tank_id": "TQ-01",
            "produto": "diesel_s10",
            "ts": "nao-e-uma-data-valida",
            "capacidade_l": 20000,
            "volume_l": 14230.5,
            "nivel_mm": 1820,
            "temperatura_c": 24.8,
            "agua_mm": 3.2,
        },
        {
            "posto_id": "posto-001",
            "tank_id": "TQ-01",
            "produto": "diesel_s10",
            "ts": "2026-07-26T14:03:12Z",
            "capacidade_l": "vazio",
            "volume_l": 14230.5,
            "nivel_mm": 1820,
            "temperatura_c": 24.8,
            "agua_mm": 3.2,
        },
    ],
)
def test_payload_invalido_e_rejeitado_por_leitura_in(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        LeituraIn.model_validate(payload)
