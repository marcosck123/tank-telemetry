from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class LeituraIn(BaseModel):
    posto_id: str
    tank_id: str
    produto: str
    ts: datetime
    capacidade_l: float
    volume_l: float
    nivel_mm: float
    temperatura_c: float
    agua_mm: float


class LeituraOut(BaseModel):
    posto_id: str
    tank_id: str
    produto: str
    ts: datetime
    capacidade_l: float
    volume_l: float
    nivel_mm: float
    temperatura_c: float
    agua_mm: float


class HistoricoPonto(BaseModel):
    ts: datetime
    volume_l: float
    nivel_mm: float
    temperatura_c: float
    agua_mm: float


class AlertaOut(BaseModel):
    id: int
    posto_id: str
    tank_id: str
    tipo: str
    severidade: str
    mensagem: str
    valor_gatilho: float
    criado_em: datetime
    resolvido_em: datetime | None = None
