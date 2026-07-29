from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime

import asyncpg

from .models import LeituraIn

logger = logging.getLogger("db")

_POOL_RETRY_ATTEMPTS = 10
_POOL_RETRY_BACKOFF_S = 2

_INSERT_SQL = """
INSERT INTO leituras
    (ts, posto_id, tank_id, produto, capacidade_l, volume_l, nivel_mm, temperatura_c, agua_mm)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
"""

_SELECT_RECENTES_SQL = """
SELECT ts, posto_id, tank_id, produto, capacidade_l, volume_l, nivel_mm, temperatura_c, agua_mm
FROM leituras
WHERE tank_id = $1
ORDER BY ts DESC
LIMIT $2
"""

_SELECT_JANELA_SQL = """
SELECT ts, volume_l, nivel_mm, temperatura_c, agua_mm
FROM leituras
WHERE tank_id = $1 AND ts > now() - ($2 || ' minutes')::interval
ORDER BY ts ASC
"""

_INSERT_ALERTA_SQL = """
INSERT INTO alertas
    (posto_id, tank_id, tipo, severidade, mensagem, valor_gatilho, criado_em)
VALUES ($1, $2, $3, $4, $5, $6, $7)
RETURNING id
"""

_RESOLVER_ALERTA_SQL = """
UPDATE alertas SET resolvido_em = $2 WHERE id = $1
"""

_SELECT_ALERTAS_ABERTOS_SQL = """
SELECT id, posto_id, tank_id, tipo, severidade, mensagem, valor_gatilho, criado_em, resolvido_em
FROM alertas
WHERE resolvido_em IS NULL
ORDER BY criado_em DESC
"""

_SELECT_ALERTAS_TODOS_SQL = """
SELECT id, posto_id, tank_id, tipo, severidade, mensagem, valor_gatilho, criado_em, resolvido_em
FROM alertas
ORDER BY criado_em DESC
"""


async def criar_pool(dsn: str) -> asyncpg.Pool:
    for tentativa in range(1, _POOL_RETRY_ATTEMPTS + 1):
        try:
            return await asyncpg.create_pool(dsn=dsn)
        except (OSError, asyncpg.PostgresError) as exc:
            if tentativa == _POOL_RETRY_ATTEMPTS:
                raise
            logger.warning(
                json.dumps(
                    {
                        "evento": "db_conexao_retry",
                        "tentativa": tentativa,
                        "erro": str(exc),
                    }
                )
            )
            await asyncio.sleep(_POOL_RETRY_BACKOFF_S)
    raise AssertionError("unreachable")


async def inserir_leitura(pool: asyncpg.Pool, leitura: LeituraIn) -> None:
    await pool.execute(
        _INSERT_SQL,
        leitura.ts,
        leitura.posto_id,
        leitura.tank_id,
        leitura.produto,
        leitura.capacidade_l,
        leitura.volume_l,
        leitura.nivel_mm,
        leitura.temperatura_c,
        leitura.agua_mm,
    )


async def leituras_recentes(pool: asyncpg.Pool, tank_id: str, limite: int) -> list[dict]:
    rows = await pool.fetch(_SELECT_RECENTES_SQL, tank_id, limite)
    return [dict(row) for row in rows]


async def leituras_por_janela(pool: asyncpg.Pool, tank_id: str, minutos: int) -> list[dict]:
    rows = await pool.fetch(_SELECT_JANELA_SQL, tank_id, str(minutos))
    return [dict(row) for row in rows]


async def inserir_alerta(
    pool: asyncpg.Pool,
    *,
    posto_id: str,
    tank_id: str,
    tipo: str,
    severidade: str,
    mensagem: str,
    valor_gatilho: float,
    criado_em: datetime,
) -> int:
    row = await pool.fetchrow(
        _INSERT_ALERTA_SQL,
        posto_id,
        tank_id,
        tipo,
        severidade,
        mensagem,
        valor_gatilho,
        criado_em,
    )
    return row["id"]


async def resolver_alerta(pool: asyncpg.Pool, alerta_id: int, resolvido_em: datetime) -> None:
    await pool.execute(_RESOLVER_ALERTA_SQL, alerta_id, resolvido_em)


async def alertas_abertos(pool: asyncpg.Pool) -> list[dict]:
    rows = await pool.fetch(_SELECT_ALERTAS_ABERTOS_SQL)
    return [dict(row) for row in rows]


async def listar_alertas(pool: asyncpg.Pool, status: str) -> list[dict]:
    sql = _SELECT_ALERTAS_ABERTOS_SQL if status == "abertos" else _SELECT_ALERTAS_TODOS_SQL
    rows = await pool.fetch(sql)
    return [dict(row) for row in rows]
