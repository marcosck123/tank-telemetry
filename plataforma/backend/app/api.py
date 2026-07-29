from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from .db import leituras_por_janela, listar_alertas
from .models import AlertaOut, HistoricoPonto, LeituraOut

router = APIRouter()


@router.get("/tanques", response_model=dict[str, LeituraOut])
async def listar_tanques(request: Request) -> dict[str, LeituraOut]:
    state = request.app.state.tanks_state
    return {
        tank_id: LeituraOut.model_validate(leitura.model_dump())
        for tank_id, leitura in state.ultimas_leituras.items()
    }


@router.get("/tanques/{tank_id}", response_model=LeituraOut)
async def obter_tanque(tank_id: str, request: Request) -> LeituraOut:
    state = request.app.state.tanks_state
    leitura = state.ultimas_leituras.get(tank_id)
    if leitura is None:
        raise HTTPException(status_code=404, detail=f"Tanque '{tank_id}' não encontrado")
    return LeituraOut.model_validate(leitura.model_dump())


@router.get("/tanques/{tank_id}/historico", response_model=list[HistoricoPonto])
async def historico_tanque(
    tank_id: str,
    request: Request,
    minutos: int = Query(default=30, ge=1, le=1440),
) -> list[HistoricoPonto]:
    state = request.app.state.tanks_state
    if tank_id not in state.ultimas_leituras:
        raise HTTPException(status_code=404, detail=f"Tanque '{tank_id}' não encontrado")

    pool = request.app.state.pool
    registros = await leituras_por_janela(pool, tank_id, minutos)
    return [HistoricoPonto(**registro) for registro in registros]


@router.get("/alertas", response_model=list[AlertaOut])
async def alertas(
    request: Request,
    status: Literal["abertos", "todos"] = Query(default="abertos"),
) -> list[AlertaOut]:
    pool = request.app.state.pool
    registros = await listar_alertas(pool, status)
    return [AlertaOut(**registro) for registro in registros]
