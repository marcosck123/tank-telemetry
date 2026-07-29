"""Motor de inferência de alertas (Camada 3).

Princípio central e inegociável: esta plataforma recebe APENAS leituras cruas
de sensor (volume, nível, temperatura, água) — exatamente como um ESP32/ATG
real reportaria. Ela NUNCA recebe um evento pronto dizendo "houve descarga" ou
"houve vazamento". Não existe, em lugar nenhum do payload de `LeituraIn`, um
campo de intenção ou de evento — apenas números de um sensor.

Toda a inteligência deste módulo é, portanto, INFERIDA observando a série
temporal dessas leituras por tanque:
- uma "descarga" é reconhecida como uma subida de volume sustentada;
- um "vazamento suspeito" é reconhecido como uma queda de volume mais rápida
  do que qualquer venda plausível explicaria;
- os níveis de atenção/crítico e a água alta são reconhecidos comparando o
  valor mais recente contra limiares configuráveis.
Nenhuma regra depende de nada além dos campos que já existem em `LeituraIn`.

Anti-flapping: um alerta só abre após K_CONFIRMACOES leituras consecutivas
satisfazendo a condição, e só resolve após M_RESOLUCOES leituras consecutivas
em que a condição deixou de valer. O motor não consulta o banco no caminho
quente — opera inteiramente sobre uma janela deslizante em memória por tanque,
persistindo apenas nas transições de abertura/resolução de um alerta.
"""

from __future__ import annotations

import json
import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Deque, Optional

import asyncpg

from .config import settings
from .db import inserir_alerta, resolver_alerta
from .hub import ConnectionHub
from .models import LeituraIn

logger = logging.getLogger("alertas")


def _log(nivel: int, evento: str, **campos: object) -> None:
    logger.log(nivel, json.dumps({"evento": evento, **campos}, default=str))


@dataclass
class AlertaAberto:
    id: int
    posto_id: str
    tank_id: str
    tipo: str
    severidade: str
    mensagem: str
    valor_gatilho: float
    criado_em: datetime

    def payload(self, resolvido_em: datetime | None = None) -> dict:
        return {
            "id": self.id,
            "posto_id": self.posto_id,
            "tank_id": self.tank_id,
            "tipo": self.tipo,
            "severidade": self.severidade,
            "mensagem": self.mensagem,
            "valor_gatilho": self.valor_gatilho,
            "criado_em": self.criado_em.isoformat(),
            "resolvido_em": resolvido_em.isoformat() if resolvido_em else None,
        }


@dataclass
class _ContadorRegra:
    """Contadores de histerese para uma regra binária (abre/resolve)."""

    confirmando: int = 0
    resolvendo: int = 0
    aberto: Optional[AlertaAberto] = None


@dataclass
class _EstadoTanque:
    janela: Deque[LeituraIn] = field(default_factory=lambda: deque(maxlen=settings.window_size))
    regras: dict[str, _ContadorRegra] = field(
        default_factory=lambda: {
            "descarga": _ContadorRegra(),
            "vazamento_suspeito": _ContadorRegra(),
            "agua_alta": _ContadorRegra(),
            "nivel_atencao": _ContadorRegra(),
            "nivel_critico": _ContadorRegra(),
        }
    )


def _fill_pct(leitura: LeituraIn) -> float:
    if leitura.capacidade_l <= 0:
        return 0.0
    return (leitura.volume_l / leitura.capacidade_l) * 100.0


def _taxa_l_min(anterior: LeituraIn, atual: LeituraIn) -> float:
    dt_s = (atual.ts - anterior.ts).total_seconds()
    if dt_s <= 0:
        return 0.0
    return (atual.volume_l - anterior.volume_l) / (dt_s / 60.0)


class MotorAlertas:
    """Infere alertas observando, por tanque, a janela recente de leituras."""

    def __init__(self) -> None:
        self._tanques: dict[str, _EstadoTanque] = {}

    def _estado(self, tank_id: str) -> _EstadoTanque:
        if tank_id not in self._tanques:
            self._tanques[tank_id] = _EstadoTanque()
        return self._tanques[tank_id]

    async def processar(self, leitura: LeituraIn, hub: ConnectionHub, pool: asyncpg.Pool) -> None:
        estado = self._estado(leitura.tank_id)
        anterior = estado.janela[-1] if estado.janela else None
        estado.janela.append(leitura)

        fill_pct = _fill_pct(leitura)
        taxa = _taxa_l_min(anterior, leitura) if anterior is not None else 0.0

        await self._avaliar_nivel(estado, leitura, fill_pct, hub, pool)

        r_descarga = estado.regras["descarga"]
        await self._avaliar_binaria(
            r_descarga,
            taxa >= settings.descarga_min_subida_l_min,
            leitura,
            tipo="descarga",
            severidade="info",
            mensagem=f"Recebimento em andamento: subida de {taxa:.1f} L/min",
            valor_gatilho=taxa,
            hub=hub,
            pool=pool,
        )

        # Enquanto há uma descarga aberta nesse tanque, o volume sobe porque
        # está sendo abastecido — não avaliar vazamento nele.
        if r_descarga.aberto is None:
            r_vazamento = estado.regras["vazamento_suspeito"]
            await self._avaliar_binaria(
                r_vazamento,
                taxa <= -settings.vazamento_teto_l_min,
                leitura,
                tipo="vazamento_suspeito",
                severidade="critico",
                mensagem=(
                    f"Queda de volume de {taxa:.1f} L/min sustentada, acima do teto de "
                    f"consumo plausível ({settings.vazamento_teto_l_min:.1f} L/min)"
                ),
                valor_gatilho=taxa,
                hub=hub,
                pool=pool,
            )

        r_agua = estado.regras["agua_alta"]
        await self._avaliar_binaria(
            r_agua,
            leitura.agua_mm > settings.agua_mm_max,
            leitura,
            tipo="agua_alta",
            severidade="critico",
            mensagem=f"Lâmina de água de {leitura.agua_mm:.1f} mm acima do limite",
            valor_gatilho=leitura.agua_mm,
            hub=hub,
            pool=pool,
        )

    # -- nível: atenção/crítico, mutuamente exclusivos ---------------------

    async def _avaliar_nivel(
        self,
        estado: _EstadoTanque,
        leitura: LeituraIn,
        fill_pct: float,
        hub: ConnectionHub,
        pool: asyncpg.Pool,
    ) -> None:
        contador_critico = estado.regras["nivel_critico"]
        contador_atencao = estado.regras["nivel_atencao"]

        cond_critico = fill_pct < settings.critico_pct
        cond_atencao = fill_pct < settings.atencao_pct

        if cond_critico:
            # crítico está sendo confirmado/está aberto; não deixar atenção
            # acumular confirmações nesse meio tempo.
            contador_atencao.confirmando = 0

            if contador_critico.aberto is not None:
                contador_critico.resolvendo = 0
            else:
                contador_critico.confirmando += 1
                if contador_critico.confirmando >= settings.k_confirmacoes:
                    if contador_atencao.aberto is not None:
                        await self._resolver(contador_atencao, hub, pool)
                    await self._abrir(
                        contador_critico,
                        leitura,
                        tipo="nivel_critico",
                        severidade="critico",
                        mensagem=f"Nível crítico: {fill_pct:.1f}% da capacidade",
                        valor_gatilho=fill_pct,
                        hub=hub,
                        pool=pool,
                    )
            return

        contador_critico.confirmando = 0
        if contador_critico.aberto is not None:
            contador_critico.resolvendo += 1
            if contador_critico.resolvendo >= settings.m_resolucoes:
                await self._resolver(contador_critico, hub, pool)

        # Atenção só é avaliada quando crítico não está (mais) aberto.
        if contador_critico.aberto is not None:
            return

        if cond_atencao:
            contador_atencao.resolvendo = 0
            if contador_atencao.aberto is None:
                contador_atencao.confirmando += 1
                if contador_atencao.confirmando >= settings.k_confirmacoes:
                    await self._abrir(
                        contador_atencao,
                        leitura,
                        tipo="nivel_atencao",
                        severidade="atencao",
                        mensagem=f"Nível de atenção: {fill_pct:.1f}% da capacidade",
                        valor_gatilho=fill_pct,
                        hub=hub,
                        pool=pool,
                    )
        else:
            contador_atencao.confirmando = 0
            if contador_atencao.aberto is not None:
                contador_atencao.resolvendo += 1
                if contador_atencao.resolvendo >= settings.m_resolucoes:
                    await self._resolver(contador_atencao, hub, pool)

    # -- regra binária genérica (descarga, vazamento, água) -----------------

    async def _avaliar_binaria(
        self,
        contador: _ContadorRegra,
        condicao: bool,
        leitura: LeituraIn,
        *,
        tipo: str,
        severidade: str,
        mensagem: str,
        valor_gatilho: float,
        hub: ConnectionHub,
        pool: asyncpg.Pool,
    ) -> None:
        if condicao:
            contador.resolvendo = 0
            if contador.aberto is not None:
                return
            contador.confirmando += 1
            if contador.confirmando >= settings.k_confirmacoes:
                await self._abrir(
                    contador,
                    leitura,
                    tipo=tipo,
                    severidade=severidade,
                    mensagem=mensagem,
                    valor_gatilho=valor_gatilho,
                    hub=hub,
                    pool=pool,
                )
        else:
            contador.confirmando = 0
            if contador.aberto is None:
                return
            contador.resolvendo += 1
            if contador.resolvendo >= settings.m_resolucoes:
                await self._resolver(contador, hub, pool)

    # -- abertura/resolução (persistência + broadcast) ----------------------

    async def _abrir(
        self,
        contador: _ContadorRegra,
        leitura: LeituraIn,
        *,
        tipo: str,
        severidade: str,
        mensagem: str,
        valor_gatilho: float,
        hub: ConnectionHub,
        pool: asyncpg.Pool,
    ) -> None:
        criado_em = datetime.now(timezone.utc)
        alerta_id = await inserir_alerta(
            pool,
            posto_id=leitura.posto_id,
            tank_id=leitura.tank_id,
            tipo=tipo,
            severidade=severidade,
            mensagem=mensagem,
            valor_gatilho=valor_gatilho,
            criado_em=criado_em,
        )
        aberto = AlertaAberto(
            id=alerta_id,
            posto_id=leitura.posto_id,
            tank_id=leitura.tank_id,
            tipo=tipo,
            severidade=severidade,
            mensagem=mensagem,
            valor_gatilho=valor_gatilho,
            criado_em=criado_em,
        )
        contador.aberto = aberto
        contador.confirmando = 0
        contador.resolvendo = 0
        _log(
            logging.INFO,
            "alerta_aberto",
            tank_id=leitura.tank_id,
            tipo=tipo,
            severidade=severidade,
            valor_gatilho=round(valor_gatilho, 2),
        )
        await hub.broadcast({"type": "alerta_aberto", "payload": aberto.payload()})

    async def _resolver(self, contador: _ContadorRegra, hub: ConnectionHub, pool: asyncpg.Pool) -> None:
        aberto = contador.aberto
        if aberto is None:
            return
        resolvido_em = datetime.now(timezone.utc)
        await resolver_alerta(pool, aberto.id, resolvido_em)
        _log(logging.INFO, "alerta_resolvido", tank_id=aberto.tank_id, tipo=aberto.tipo)
        await hub.broadcast({"type": "alerta_resolvido", "payload": aberto.payload(resolvido_em)})
        contador.aberto = None
        contador.confirmando = 0
        contador.resolvendo = 0
