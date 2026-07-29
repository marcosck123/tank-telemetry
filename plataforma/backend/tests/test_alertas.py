"""Prova de conceito do MotorAlertas.

Nenhum teste aqui usa banco de dados ou broker MQTT: o motor é alimentado
diretamente com sequências sintéticas de `LeituraIn` — os mesmos números
crus que um ESP32/ATG real publicaria — e o comportamento inferido (abrir,
substituir, proteger, resolver um alerta) é verificado observando os eventos
emitidos em um hub falso. Isso é deliberado: a regra de ouro desta camada é
que toda inteligência vem só da leitura, nunca de um evento externo dizendo
"isto é uma descarga" ou "isto é um vazamento".
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.alertas import MotorAlertas
from app.config import settings
from app.models import LeituraIn


class FakeHub:
    def __init__(self) -> None:
        self.eventos: list[dict] = []

    async def broadcast(self, evento: dict) -> None:
        self.eventos.append(evento)


class FakePool:
    """Grava inserções/resoluções de alerta sem tocar em um banco real."""

    def __init__(self) -> None:
        self.inseridos: list[dict] = []
        self.resolvidos: list[tuple[int, datetime]] = []
        self._proximo_id = 1

    async def fetchrow(self, sql: str, *params: object) -> dict:
        posto_id, tank_id, tipo, severidade, mensagem, valor_gatilho, criado_em = params
        alerta_id = self._proximo_id
        self._proximo_id += 1
        self.inseridos.append(
            {
                "id": alerta_id,
                "posto_id": posto_id,
                "tank_id": tank_id,
                "tipo": tipo,
                "severidade": severidade,
                "mensagem": mensagem,
                "valor_gatilho": valor_gatilho,
                "criado_em": criado_em,
            }
        )
        return {"id": alerta_id}

    async def execute(self, sql: str, *params: object) -> None:
        alerta_id, resolvido_em = params
        self.resolvidos.append((alerta_id, resolvido_em))


BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _leitura(
    *,
    minuto: float,
    volume_l: float,
    tank_id: str = "TQ-01",
    capacidade_l: float = 20000.0,
    agua_mm: float = 2.0,
) -> LeituraIn:
    return LeituraIn(
        posto_id="posto-teste",
        tank_id=tank_id,
        produto="diesel_s10",
        ts=BASE_TS + timedelta(minutes=minuto),
        capacidade_l=capacidade_l,
        volume_l=volume_l,
        nivel_mm=volume_l / capacidade_l * 3000,
        temperatura_c=24.0,
        agua_mm=agua_mm,
    )


def _eventos_de(hub: FakeHub, tipo_evento: str, tipo_alerta: str | None = None) -> list[dict]:
    return [
        evento
        for evento in hub.eventos
        if evento["type"] == tipo_evento
        and (tipo_alerta is None or evento["payload"]["tipo"] == tipo_alerta)
    ]


# ---------------------------------------------------------------------------
# 1. Vazamento suspeito: queda sustentada abre, estabilização resolve.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_vazamento_sustentado_abre_e_depois_resolve() -> None:
    motor = MotorAlertas()
    hub = FakeHub()
    pool = FakePool()

    queda_l_min = settings.vazamento_teto_l_min + 6.0
    volume = 14000.0
    await motor.processar(_leitura(minuto=0, volume_l=volume), hub, pool)

    for i in range(1, settings.k_confirmacoes + 1):
        volume -= queda_l_min  # 1 leitura por minuto -> taxa == queda_l_min
        await motor.processar(_leitura(minuto=i, volume_l=volume), hub, pool)

    abertos = _eventos_de(hub, "alerta_aberto", "vazamento_suspeito")
    assert len(abertos) == 1
    assert abertos[0]["payload"]["severidade"] == "critico"
    assert abertos[0]["payload"]["resolvido_em"] is None
    assert pool.inseridos[-1]["tipo"] == "vazamento_suspeito"

    for j in range(settings.m_resolucoes):
        minuto = settings.k_confirmacoes + 1 + j
        await motor.processar(_leitura(minuto=minuto, volume_l=volume), hub, pool)

    resolvidos = _eventos_de(hub, "alerta_resolvido", "vazamento_suspeito")
    assert len(resolvidos) == 1
    assert resolvidos[0]["payload"]["resolvido_em"] is not None
    assert len(pool.resolvidos) == 1


# ---------------------------------------------------------------------------
# 2. Descarga: abre, protege o tanque de vazamento, auto-resolve.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_descarga_protege_vazamento_e_auto_resolve() -> None:
    motor = MotorAlertas()
    hub = FakeHub()
    pool = FakePool()

    subida_l_min = settings.descarga_min_subida_l_min + 50.0
    volume = 14000.0
    minuto = 0
    await motor.processar(_leitura(minuto=minuto, volume_l=volume), hub, pool)

    for _ in range(settings.k_confirmacoes):
        minuto += 1
        volume += subida_l_min
        await motor.processar(_leitura(minuto=minuto, volume_l=volume), hub, pool)

    abertos_descarga = _eventos_de(hub, "alerta_aberto", "descarga")
    assert len(abertos_descarga) == 1
    assert abertos_descarga[0]["payload"]["severidade"] == "info"

    # queda pontual durante a descarga ativa: NÃO deve disparar vazamento,
    # mesmo sendo uma queda muito mais forte que o teto de vazamento.
    minuto += 1
    volume -= settings.vazamento_teto_l_min + 100.0
    await motor.processar(_leitura(minuto=minuto, volume_l=volume), hub, pool)
    assert _eventos_de(hub, "alerta_aberto", "vazamento_suspeito") == []

    # volume para de subir -> descarga se auto-resolve
    for _ in range(settings.m_resolucoes):
        minuto += 1
        await motor.processar(_leitura(minuto=minuto, volume_l=volume), hub, pool)

    resolvidos_descarga = _eventos_de(hub, "alerta_resolvido", "descarga")
    assert len(resolvidos_descarga) == 1
    assert _eventos_de(hub, "alerta_aberto", "vazamento_suspeito") == []


# ---------------------------------------------------------------------------
# 3. Nível: atenção abre, crítico substitui (nunca os dois abertos juntos).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_nivel_atencao_depois_critico_substitui() -> None:
    motor = MotorAlertas()
    hub = FakeHub()
    pool = FakePool()
    capacidade = 1000.0
    dt_min = 10  # leituras bem espaçadas -> taxa desprezível, sem ruído de vazamento

    def vol(fill_pct: float) -> float:
        return capacidade * fill_pct / 100.0

    minuto = 0
    await motor.processar(
        _leitura(minuto=minuto, volume_l=vol(90.0), capacidade_l=capacidade), hub, pool
    )

    fill_atencao = settings.atencao_pct - 5.0
    for _ in range(settings.k_confirmacoes):
        minuto += dt_min
        await motor.processar(
            _leitura(minuto=minuto, volume_l=vol(fill_atencao), capacidade_l=capacidade), hub, pool
        )

    assert len(_eventos_de(hub, "alerta_aberto", "nivel_atencao")) == 1
    assert _eventos_de(hub, "alerta_aberto", "nivel_critico") == []

    fill_critico = settings.critico_pct - 5.0
    for _ in range(settings.k_confirmacoes):
        minuto += dt_min
        await motor.processar(
            _leitura(minuto=minuto, volume_l=vol(fill_critico), capacidade_l=capacidade), hub, pool
        )

    abertos_critico = _eventos_de(hub, "alerta_aberto", "nivel_critico")
    resolvidos_atencao = _eventos_de(hub, "alerta_resolvido", "nivel_atencao")
    assert len(abertos_critico) == 1
    assert len(resolvidos_atencao) == 1
    # nunca os dois simultaneamente abertos no estado interno do motor
    estado_tanque = motor._tanques["TQ-01"]
    assert estado_tanque.regras["nivel_atencao"].aberto is None
    assert estado_tanque.regras["nivel_critico"].aberto is not None
    assert _eventos_de(hub, "alerta_aberto", "vazamento_suspeito") == []


# ---------------------------------------------------------------------------
# 4. Água alta.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_agua_alta_abre_com_lamina_acima_do_limite() -> None:
    motor = MotorAlertas()
    hub = FakeHub()
    pool = FakePool()

    agua_alerta = settings.agua_mm_max + 10.0
    minuto = 0
    await motor.processar(_leitura(minuto=minuto, volume_l=14000.0, agua_mm=2.0), hub, pool)

    for _ in range(settings.k_confirmacoes):
        minuto += 1
        await motor.processar(
            _leitura(minuto=minuto, volume_l=14000.0, agua_mm=agua_alerta), hub, pool
        )

    abertos = _eventos_de(hub, "alerta_aberto", "agua_alta")
    assert len(abertos) == 1
    assert abertos[0]["payload"]["severidade"] == "critico"


# ---------------------------------------------------------------------------
# 5. Histerese / anti-flapping.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_histerese_evita_flapping_por_ruido() -> None:
    motor = MotorAlertas()
    hub = FakeHub()
    pool = FakePool()
    agua_normal = 2.0
    agua_alerta = settings.agua_mm_max + 10.0

    minuto = 0
    await motor.processar(_leitura(minuto=minuto, volume_l=14000.0, agua_mm=agua_normal), hub, pool)

    # ruído: uma única leitura fora do limiar não abre nada
    minuto += 1
    await motor.processar(_leitura(minuto=minuto, volume_l=14000.0, agua_mm=agua_alerta), hub, pool)
    minuto += 1
    await motor.processar(_leitura(minuto=minuto, volume_l=14000.0, agua_mm=agua_normal), hub, pool)
    assert _eventos_de(hub, "alerta_aberto", "agua_alta") == []

    # sustentado por K leituras consecutivas -> abre
    for _ in range(settings.k_confirmacoes):
        minuto += 1
        await motor.processar(
            _leitura(minuto=minuto, volume_l=14000.0, agua_mm=agua_alerta), hub, pool
        )
    assert len(_eventos_de(hub, "alerta_aberto", "agua_alta")) == 1

    # uma única leitura boa não resolve
    minuto += 1
    await motor.processar(_leitura(minuto=minuto, volume_l=14000.0, agua_mm=agua_normal), hub, pool)
    assert _eventos_de(hub, "alerta_resolvido", "agua_alta") == []

    # M leituras boas consecutivas resolvem
    for _ in range(settings.m_resolucoes - 1):
        minuto += 1
        await motor.processar(
            _leitura(minuto=minuto, volume_l=14000.0, agua_mm=agua_normal), hub, pool
        )
    assert len(_eventos_de(hub, "alerta_resolvido", "agua_alta")) == 1


# ---------------------------------------------------------------------------
# 6. Consumo normal de venda não dispara vazamento.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_consumo_normal_nao_dispara_vazamento() -> None:
    motor = MotorAlertas()
    hub = FakeHub()
    pool = FakePool()

    consumo_l_min = settings.vazamento_teto_l_min - 4.0  # dentro do teto plausível
    volume = 14000.0
    minuto = 0
    await motor.processar(_leitura(minuto=minuto, volume_l=volume), hub, pool)

    for _ in range(settings.k_confirmacoes * 3):
        minuto += 1
        volume -= consumo_l_min
        await motor.processar(_leitura(minuto=minuto, volume_l=volume), hub, pool)

    assert _eventos_de(hub, "alerta_aberto", "vazamento_suspeito") == []
