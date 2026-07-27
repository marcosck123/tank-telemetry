"""TankFuel — simulador de tanques de posto de combustível.

Finge ser um conjunto de tanques com telemetria estilo ATG (Veeder-Root) e
publica leituras via MQTT como um ESP32 real publicaria. Expõe uma API/painel
para disparar cenários (descarga, vazamento, entrada de água) durante demos.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import random
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

import aiomqtt
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_serializer
from pydantic_settings import BaseSettings, SettingsConfigDict

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("tankfuel")


def log_evento(nivel: int, evento: str, **campos: object) -> None:
    detalhes = " ".join(f"{chave}={valor}" for chave, valor in campos.items())
    logger.log(nivel, "%s %s", evento, detalhes)


# --------------------------------------------------------------------------
# Configuração
# --------------------------------------------------------------------------

DEFAULT_TANKS = [
    {
        "tank_id": "TQ-01",
        "produto": "diesel_s10",
        "capacidade_l": 20000,
        "volume_inicial_l": 14000,
        "vazao_media_l_min": 12.0,
        "setpoint_temp_c": 24.0,
        "altura_max_mm": 3000,
    },
    {
        "tank_id": "TQ-02",
        "produto": "gasolina_comum",
        "capacidade_l": 15000,
        "volume_inicial_l": 9000,
        "vazao_media_l_min": 9.0,
        "setpoint_temp_c": 25.0,
        "altura_max_mm": 2800,
    },
    {
        "tank_id": "TQ-03",
        "produto": "etanol",
        "capacidade_l": 10000,
        "volume_inicial_l": 6000,
        "vazao_media_l_min": 6.0,
        "setpoint_temp_c": 26.0,
        "altura_max_mm": 2500,
    },
]

AGUA_RAMP_S = 8.0  # duração da "pequena subida gradual" de um evento de entrada de água
RECONEXAO_MQTT_S = 5.0


class TankConfig(BaseModel):
    tank_id: str
    produto: str
    capacidade_l: float = Field(gt=0)
    volume_inicial_l: float = Field(ge=0)
    vazao_media_l_min: float = Field(default=8.0, ge=0)
    setpoint_temp_c: float = Field(default=25.0)
    altura_max_mm: float = Field(default=3000.0, gt=0)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    posto_id: str = "posto-001"
    tick_seconds: float = 2.0
    http_port: int = 8080
    tanks_json: str = json.dumps(DEFAULT_TANKS)

    def tanks(self) -> list[TankConfig]:
        return [TankConfig(**dados) for dados in json.loads(self.tanks_json)]


# --------------------------------------------------------------------------
# Modelos de payload / API
# --------------------------------------------------------------------------


class LeituraTanque(BaseModel):
    posto_id: str
    tank_id: str
    produto: str
    ts: datetime
    capacidade_l: float
    volume_l: float
    nivel_mm: float
    temperatura_c: float
    agua_mm: float

    @field_serializer("ts")
    def _serializar_ts(self, ts: datetime) -> str:
        return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DescargaRequest(BaseModel):
    tank_id: str
    litros: float = Field(gt=0)
    duracao_s: float = Field(gt=0)


class VazamentoRequest(BaseModel):
    tank_id: str
    taxa_l_min: float = Field(gt=0)
    duracao_s: float = Field(gt=0)


class AguaRequest(BaseModel):
    tank_id: str
    mm: float = Field(gt=0)


# --------------------------------------------------------------------------
# Motor de simulação
# --------------------------------------------------------------------------

TipoCenario = Literal["descarga", "vazamento", "agua"]


@dataclass
class Cenario:
    id: str
    tipo: TipoCenario
    tank_id: str
    started_at: float
    duracao_s: float
    params: dict[str, float]
    aplicado: float = 0.0

    def elapsed(self, agora: float) -> float:
        return agora - self.started_at

    def concluido(self, agora: float) -> bool:
        return self.elapsed(agora) >= self.duracao_s


@dataclass
class TankState:
    config: TankConfig
    volume_l: float
    temperatura_c: float
    agua_mm: float

    @classmethod
    def from_config(cls, config: TankConfig) -> "TankState":
        return cls(
            config=config,
            volume_l=config.volume_inicial_l,
            temperatura_c=config.setpoint_temp_c,
            agua_mm=round(random.uniform(1.0, 4.0), 1),
        )


def _fator_demanda(hora: float) -> float:
    """Curva de vazão por horário: forte 6h-22h, quase parada de madrugada."""
    if 6.0 <= hora < 22.0:
        fase = math.pi * (hora - 6.0) / 16.0
        return 0.35 + 0.65 * math.sin(fase)
    return 0.05


class Simulator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.tanks: dict[str, TankState] = {
            tank.tank_id: TankState.from_config(tank) for tank in settings.tanks()
        }
        self.cenarios: dict[str, Cenario] = {}
        self.latest: dict[str, LeituraTanque] = {}
        self.new_reading_event = asyncio.Event()
        self._montar_leituras_iniciais()

    # -- leituras -----------------------------------------------------

    def _montar_leituras_iniciais(self) -> None:
        agora = datetime.now(timezone.utc)
        for tank_id, estado in self.tanks.items():
            self.latest[tank_id] = self._leitura(tank_id, estado, agora)

    def _leitura(self, tank_id: str, estado: TankState, ts: datetime) -> LeituraTanque:
        cfg = estado.config
        nivel_mm = (estado.volume_l / cfg.capacidade_l) * cfg.altura_max_mm
        return LeituraTanque(
            posto_id=self.settings.posto_id,
            tank_id=tank_id,
            produto=cfg.produto,
            ts=ts,
            capacidade_l=cfg.capacidade_l,
            volume_l=round(estado.volume_l, 1),
            nivel_mm=round(nivel_mm),
            temperatura_c=round(estado.temperatura_c, 1),
            agua_mm=round(estado.agua_mm, 1),
        )

    # -- cenários -------------------------------------------------------

    def _tank_existe(self, tank_id: str) -> None:
        if tank_id not in self.tanks:
            raise KeyError(tank_id)

    def iniciar_descarga(self, req: DescargaRequest) -> Cenario:
        self._tank_existe(req.tank_id)
        cenario = Cenario(
            id=str(uuid.uuid4()),
            tipo="descarga",
            tank_id=req.tank_id,
            started_at=time.monotonic(),
            duracao_s=req.duracao_s,
            params={"litros": req.litros},
        )
        self.cenarios[cenario.id] = cenario
        log_evento(logging.INFO, "cenario_iniciado", tipo="descarga", tank=req.tank_id, litros=req.litros, duracao_s=req.duracao_s)
        return cenario

    def iniciar_vazamento(self, req: VazamentoRequest) -> Cenario:
        self._tank_existe(req.tank_id)
        cenario = Cenario(
            id=str(uuid.uuid4()),
            tipo="vazamento",
            tank_id=req.tank_id,
            started_at=time.monotonic(),
            duracao_s=req.duracao_s,
            params={"taxa_l_min": req.taxa_l_min},
        )
        self.cenarios[cenario.id] = cenario
        log_evento(logging.INFO, "cenario_iniciado", tipo="vazamento", tank=req.tank_id, taxa_l_min=req.taxa_l_min, duracao_s=req.duracao_s)
        return cenario

    def iniciar_agua(self, req: AguaRequest) -> Cenario:
        self._tank_existe(req.tank_id)
        cenario = Cenario(
            id=str(uuid.uuid4()),
            tipo="agua",
            tank_id=req.tank_id,
            started_at=time.monotonic(),
            duracao_s=AGUA_RAMP_S,
            params={"mm": req.mm},
        )
        self.cenarios[cenario.id] = cenario
        log_evento(logging.INFO, "cenario_iniciado", tipo="agua", tank=req.tank_id, mm=req.mm)
        return cenario

    # -- física ---------------------------------------------------------

    def _aplicar_consumo(self, estado: TankState, hora: float) -> None:
        fator = _fator_demanda(hora)
        ruido = random.uniform(0.85, 1.15)
        consumo_l = estado.config.vazao_media_l_min * (self.settings.tick_seconds / 60.0) * fator * ruido
        estado.volume_l -= max(0.0, consumo_l)

    def _aplicar_temperatura(self, estado: TankState) -> None:
        setpoint = estado.config.setpoint_temp_c
        puxao = (setpoint - estado.temperatura_c) * 0.02
        ruido = random.gauss(0, 0.08)
        estado.temperatura_c = min(32.0, max(18.0, estado.temperatura_c + puxao + ruido))

    def _aplicar_agua_base(self, estado: TankState) -> None:
        ruido = random.gauss(0, 0.01)
        estado.agua_mm = max(0.0, estado.agua_mm + ruido)

    def _aplicar_cenarios(self, tank_id: str, estado: TankState, agora: float) -> None:
        for cenario in self.cenarios.values():
            if cenario.tank_id != tank_id:
                continue
            fracao = min(1.0, cenario.elapsed(agora) / cenario.duracao_s)
            if cenario.tipo == "descarga":
                alvo = cenario.params["litros"] * fracao
                estado.volume_l += alvo - cenario.aplicado
                cenario.aplicado = alvo
            elif cenario.tipo == "vazamento":
                if cenario.elapsed(agora) <= cenario.duracao_s:
                    estado.volume_l -= cenario.params["taxa_l_min"] * (self.settings.tick_seconds / 60.0)
            elif cenario.tipo == "agua":
                alvo = cenario.params["mm"] * fracao
                estado.agua_mm += alvo - cenario.aplicado
                cenario.aplicado = alvo

    def _limpar_cenarios_concluidos(self, agora: float) -> None:
        concluidos = [cid for cid, c in self.cenarios.items() if c.concluido(agora)]
        for cid in concluidos:
            cenario = self.cenarios.pop(cid)
            log_evento(logging.INFO, "cenario_concluido", tipo=cenario.tipo, tank=cenario.tank_id)

    def _clamp(self, estado: TankState) -> None:
        cfg = estado.config
        estado.volume_l = min(cfg.capacidade_l, max(0.0, estado.volume_l))
        estado.agua_mm = max(0.0, estado.agua_mm)

    def tick(self) -> list[LeituraTanque]:
        agora_mono = time.monotonic()
        agora_ts = datetime.now(timezone.utc)
        agora_local = time.localtime()
        hora_fracionaria = agora_local.tm_hour + agora_local.tm_min / 60.0

        leituras: list[LeituraTanque] = []
        for tank_id, estado in self.tanks.items():
            self._aplicar_consumo(estado, hora_fracionaria)
            self._aplicar_temperatura(estado)
            self._aplicar_agua_base(estado)
            self._aplicar_cenarios(tank_id, estado, agora_mono)
            self._clamp(estado)

            leitura = self._leitura(tank_id, estado, agora_ts)
            self.latest[tank_id] = leitura
            leituras.append(leitura)

        self._limpar_cenarios_concluidos(agora_mono)
        self.new_reading_event.set()
        return leituras

    # -- API de consulta --------------------------------------------------

    def estado_atual(self) -> dict[str, object]:
        agora_mono = time.monotonic()
        return {
            "posto_id": self.settings.posto_id,
            "tanques": [leitura.model_dump(mode="json") for leitura in self.latest.values()],
            "cenarios_ativos": [
                {
                    "id": c.id,
                    "tipo": c.tipo,
                    "tank_id": c.tank_id,
                    "restante_s": round(max(0.0, c.duracao_s - c.elapsed(agora_mono)), 1),
                    "params": c.params,
                }
                for c in self.cenarios.values()
            ],
        }


# --------------------------------------------------------------------------
# Aplicação FastAPI + loops assíncronos
# --------------------------------------------------------------------------

settings = Settings()
simulator = Simulator(settings)


async def simulation_loop() -> None:
    while True:
        await asyncio.sleep(settings.tick_seconds)
        simulator.tick()


async def mqtt_loop() -> None:
    while True:
        try:
            async with aiomqtt.Client(hostname=settings.mqtt_host, port=settings.mqtt_port) as client:
                log_evento(logging.INFO, "mqtt_conectado", host=settings.mqtt_host, port=settings.mqtt_port)
                while True:
                    await simulator.new_reading_event.wait()
                    simulator.new_reading_event.clear()
                    for leitura in list(simulator.latest.values()):
                        topico = f"telemetria/{settings.posto_id}/tanque/{leitura.tank_id}/leitura"
                        await client.publish(topico, payload=leitura.model_dump_json(), qos=1, retain=False)
        except aiomqtt.MqttError as exc:
            log_evento(logging.WARNING, "mqtt_erro", detalhe=exc, nova_tentativa_em=f"{RECONEXAO_MQTT_S}s")
            await asyncio.sleep(RECONEXAO_MQTT_S)


@asynccontextmanager
async def lifespan(app: FastAPI):
    sim_task = asyncio.create_task(simulation_loop())
    mqtt_task = asyncio.create_task(mqtt_loop())
    log_evento(logging.INFO, "tankfuel_iniciado", posto=settings.posto_id, tanques=len(simulator.tanks))
    try:
        yield
    finally:
        sim_task.cancel()
        mqtt_task.cancel()
        for task in (sim_task, mqtt_task):
            with contextlib.suppress(asyncio.CancelledError):
                await task
        log_evento(logging.INFO, "tankfuel_finalizado")


app = FastAPI(title="TankFuel Simulator", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/estado")
async def estado() -> dict[str, object]:
    return simulator.estado_atual()


@app.post("/cenario/descarga")
async def cenario_descarga(req: DescargaRequest) -> dict[str, str]:
    try:
        cenario = simulator.iniciar_descarga(req)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Tanque '{req.tank_id}' não encontrado")
    return {"id": cenario.id, "tipo": cenario.tipo, "tank_id": cenario.tank_id}


@app.post("/cenario/vazamento")
async def cenario_vazamento(req: VazamentoRequest) -> dict[str, str]:
    try:
        cenario = simulator.iniciar_vazamento(req)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Tanque '{req.tank_id}' não encontrado")
    return {"id": cenario.id, "tipo": cenario.tipo, "tank_id": cenario.tank_id}


@app.post("/cenario/agua")
async def cenario_agua(req: AguaRequest) -> dict[str, str]:
    try:
        cenario = simulator.iniciar_agua(req)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Tanque '{req.tank_id}' não encontrado")
    return {"id": cenario.id, "tipo": cenario.tipo, "tank_id": cenario.tank_id}


@app.get("/", response_class=HTMLResponse)
async def painel() -> str:
    return DASHBOARD_HTML


# --------------------------------------------------------------------------
# Painel de controle (HTML/CSS/JS inline, sem build)
# --------------------------------------------------------------------------

DASHBOARD_HTML = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TankFuel · Simulador de Tanques</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@700;800&family=JetBrains+Mono:wght@400;500;600&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #0c0d10;
    --bg-elev: #15171c;
    --bg-elev-2: #1b1e25;
    --border: #24262d;
    --text: #e9e7e2;
    --text-dim: #8b8d96;
    --gold: #c9ae7c;
    --gold-soft: rgba(201, 174, 124, 0.14);
    --green: #7fae7a;
    --blue: #6ea3c9;
    --red: #c97a63;
  }

  * { box-sizing: border-box; }

  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: 'Inter', sans-serif;
    min-height: 100vh;
  }

  header {
    position: sticky;
    top: 0;
    z-index: 10;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 22px 28px;
    background: rgba(12, 13, 16, 0.86);
    backdrop-filter: blur(10px);
    border-bottom: 1px solid var(--border);
  }

  .titulo h1 {
    font-family: 'Syne', sans-serif;
    font-weight: 800;
    font-size: 1.6rem;
    letter-spacing: 0.02em;
    margin: 0;
    color: var(--gold);
  }

  .titulo p {
    margin: 2px 0 0;
    font-size: 0.82rem;
    color: var(--text-dim);
  }

  .titulo p span { color: var(--text); font-family: 'JetBrains Mono', monospace; }

  .status-pill {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 7px 14px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--bg-elev);
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.72rem;
    letter-spacing: 0.08em;
    color: var(--green);
  }

  .status-pill .dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: var(--green);
    box-shadow: 0 0 8px var(--green);
    animation: pulso 1.6s ease-in-out infinite;
  }

  .status-pill.offline { color: var(--red); }
  .status-pill.offline .dot { background: var(--red); box-shadow: 0 0 8px var(--red); animation: none; }

  @keyframes pulso {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.35; }
  }

  main.tanques {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
    gap: 20px;
    padding: 28px;
    max-width: 1400px;
    margin: 0 auto;
  }

  .tanque-card {
    background: var(--bg-elev);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 20px;
    opacity: 0;
    transform: translateY(14px);
    animation: entrada 0.55s cubic-bezier(.2,.7,.3,1) forwards;
  }

  @keyframes entrada {
    to { opacity: 1; transform: none; }
  }

  .card-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    margin-bottom: 14px;
  }

  .tank-id {
    font-family: 'JetBrains Mono', monospace;
    font-weight: 600;
    font-size: 1rem;
    color: var(--text);
  }

  .produto {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-top: 4px;
    font-size: 0.8rem;
    color: var(--text-dim);
  }

  .produto .dot {
    width: 8px; height: 8px; border-radius: 50%;
    flex-shrink: 0;
  }

  .capacidade {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.78rem;
    color: var(--text-dim);
  }

  .volume-row {
    display: flex;
    align-items: baseline;
    gap: 6px;
  }

  .volume-valor {
    font-family: 'JetBrains Mono', monospace;
    font-size: 2.1rem;
    font-weight: 600;
    color: var(--gold);
  }

  .volume-unidade {
    font-family: 'JetBrains Mono', monospace;
    font-size: 1rem;
    color: var(--text-dim);
  }

  .volume-pct {
    margin-left: auto;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.85rem;
    color: var(--text-dim);
  }

  .nivel-track {
    margin-top: 10px;
    height: 9px;
    border-radius: 999px;
    background: var(--bg-elev-2);
    overflow: hidden;
  }

  .nivel-fill {
    height: 100%;
    width: 0%;
    border-radius: 999px;
    background: linear-gradient(90deg, #a68a56, var(--gold));
    transition: width 0.7s ease;
  }

  .nivel-fill.baixo { background: linear-gradient(90deg, #8a4a3a, var(--red)); }
  .nivel-fill.vazamento-ativo { background: linear-gradient(90deg, #8a4a3a, var(--red)); }
  .nivel-fill.descarga-ativa { background: linear-gradient(90deg, #4f7a4d, var(--green)); }

  .stats-grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 10px;
    margin-top: 16px;
  }

  .stat {
    display: flex;
    flex-direction: column;
    gap: 4px;
    background: var(--bg-elev-2);
    border-radius: 10px;
    padding: 9px 10px;
  }

  .stat-label {
    font-size: 0.66rem;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-dim);
  }

  .stat-valor {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.92rem;
    font-weight: 500;
  }

  .cenarios {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin-top: 12px;
  }

  .cenario-chip {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 7px 10px;
    border-radius: 8px;
    font-size: 0.74rem;
    font-family: 'JetBrains Mono', monospace;
    border: 1px solid transparent;
    animation: entrada-chip 0.3s ease;
  }

  @keyframes entrada-chip {
    from { opacity: 0; transform: translateY(-4px); }
    to { opacity: 1; transform: none; }
  }

  .cenario-descarga { background: rgba(127, 174, 122, 0.12); color: var(--green); border-color: rgba(127, 174, 122, 0.3); }
  .cenario-vazamento { background: rgba(201, 122, 99, 0.12); color: var(--red); border-color: rgba(201, 122, 99, 0.3); }
  .cenario-agua { background: rgba(110, 163, 201, 0.12); color: var(--blue); border-color: rgba(110, 163, 201, 0.3); }

  .acoes {
    margin-top: 16px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .acao {
    display: flex;
    gap: 6px;
    align-items: center;
  }

  .acao input[type="number"] {
    width: 62px;
    background: var(--bg-elev-2);
    border: 1px solid var(--border);
    color: var(--text);
    border-radius: 8px;
    padding: 7px 6px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.75rem;
    text-align: center;
  }

  .acao input[type="number"]:focus { outline: none; border-color: var(--gold); }

  .acao-btn {
    flex: 1;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: transparent;
    padding: 8px 10px;
    font-family: 'Inter', sans-serif;
    font-size: 0.76rem;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.15s ease, color 0.15s ease;
    white-space: nowrap;
  }

  .acao-btn.descarga { border-color: rgba(127, 174, 122, 0.4); color: var(--green); }
  .acao-btn.descarga:hover { background: rgba(127, 174, 122, 0.14); }

  .acao-btn.vazamento { border-color: rgba(201, 122, 99, 0.4); color: var(--red); }
  .acao-btn.vazamento:hover { background: rgba(201, 122, 99, 0.14); }

  .acao-btn.agua { border-color: rgba(110, 163, 201, 0.4); color: var(--blue); }
  .acao-btn.agua:hover { background: rgba(110, 163, 201, 0.14); }

  .acao-btn:disabled { opacity: 0.6; cursor: wait; }

  #toasts {
    position: fixed;
    bottom: 20px;
    right: 20px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    z-index: 100;
  }

  .toast {
    background: var(--bg-elev);
    border: 1px solid var(--border);
    border-left: 3px solid var(--gold);
    color: var(--text);
    padding: 10px 16px;
    border-radius: 8px;
    font-size: 0.82rem;
    opacity: 0;
    transform: translateX(12px);
    transition: opacity 0.25s ease, transform 0.25s ease;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
  }

  .toast.show { opacity: 1; transform: none; }
  .toast.erro { border-left-color: var(--red); }

  footer {
    text-align: center;
    color: var(--text-dim);
    font-size: 0.75rem;
    padding: 24px;
  }
</style>
</head>
<body>

<header>
  <div class="titulo">
    <h1>TankFuel</h1>
    <p>Simulador de tanques ATG · <span id="posto-label">—</span></p>
  </div>
  <div class="status-pill" id="status-pill">
    <span class="dot"></span>
    <span class="status-label">CONECTANDO</span>
  </div>
</header>

<main class="tanques" id="tanques"></main>

<footer>Leituras publicadas via MQTT a cada tick · demonstração local, sem persistência</footer>

<div id="toasts"></div>

<script>
  const REFRESH_MS = 1000;

  const PRODUTO_LABELS = {
    diesel_s10: "Diesel S10",
    diesel_s500: "Diesel S500",
    gasolina_comum: "Gasolina Comum",
    gasolina_aditivada: "Gasolina Aditivada",
    etanol: "Etanol",
  };

  const PRODUTO_CORES = {
    diesel_s10: "#c9ae7c",
    diesel_s500: "#c9ae7c",
    gasolina_comum: "#7fae7a",
    gasolina_aditivada: "#7fae7a",
    etanol: "#6ea3c9",
  };

  const CENARIO_LABELS = {
    descarga: "Descarga em andamento",
    vazamento: "Vazamento simulado",
    agua: "Entrada de água",
  };

  let cardsCriados = false;

  function numFmt(valor, casas = 1) {
    return Number(valor).toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas });
  }

  function nomeProduto(produto) {
    return PRODUTO_LABELS[produto] || produto;
  }

  function corProduto(produto) {
    return PRODUTO_CORES[produto] || "#c9ae7c";
  }

  function setStatus(online) {
    const pill = document.getElementById('status-pill');
    pill.classList.toggle('offline', !online);
    pill.querySelector('.status-label').textContent = online ? 'AO VIVO' : 'SEM CONEXÃO';
  }

  function criarCardHTML(t, indice) {
    return `
    <article class="tanque-card" style="animation-delay:${indice * 90}ms">
      <header class="card-header">
        <div>
          <div class="tank-id">${t.tank_id}</div>
          <div class="produto"><span class="dot" style="background:${corProduto(t.produto)}"></span>${nomeProduto(t.produto)}</div>
        </div>
        <div class="capacidade">${numFmt(t.capacidade_l, 0)} L</div>
      </header>

      <div class="volume-row">
        <span class="volume-valor" id="vol-${t.tank_id}">0</span>
        <span class="volume-unidade">L</span>
        <span class="volume-pct" id="pct-${t.tank_id}">0%</span>
      </div>
      <div class="nivel-track"><div class="nivel-fill" id="fill-${t.tank_id}"></div></div>

      <div class="stats-grid">
        <div class="stat"><span class="stat-label">Temperatura</span><span class="stat-valor" id="temp-${t.tank_id}">--</span></div>
        <div class="stat"><span class="stat-label">Água</span><span class="stat-valor" id="agua-${t.tank_id}">--</span></div>
        <div class="stat"><span class="stat-label">Nível</span><span class="stat-valor" id="nivel-${t.tank_id}">--</span></div>
      </div>

      <div class="cenarios" id="cenarios-${t.tank_id}"></div>

      <div class="acoes">
        <div class="acao">
          <input type="number" id="descarga-litros-${t.tank_id}" value="5000" min="1" step="500" title="Litros">
          <input type="number" id="descarga-duracao-${t.tank_id}" value="60" min="1" step="10" title="Duração (s)">
          <button class="acao-btn descarga" data-acao="descarga" data-tank="${t.tank_id}">Gerar Descarga</button>
        </div>
        <div class="acao">
          <input type="number" id="vazamento-taxa-${t.tank_id}" value="15" min="1" step="1" title="L/min">
          <input type="number" id="vazamento-duracao-${t.tank_id}" value="120" min="1" step="10" title="Duração (s)">
          <button class="acao-btn vazamento" data-acao="vazamento" data-tank="${t.tank_id}">Simular Vazamento</button>
        </div>
        <div class="acao">
          <input type="number" id="agua-mm-${t.tank_id}" value="15" min="1" step="1" title="mm">
          <button class="acao-btn agua" data-acao="agua" data-tank="${t.tank_id}">Entrada de Água</button>
        </div>
      </div>
    </article>`;
  }

  function cenarioChipHTML(c) {
    return `<div class="cenario-chip cenario-${c.tipo}">
      <span>${CENARIO_LABELS[c.tipo] || c.tipo}</span>
      <span>${numFmt(c.restante_s, 0)}s restantes</span>
    </div>`;
  }

  function atualizarCard(t, cenarios) {
    const pct = Math.min(100, Math.max(0, (t.volume_l / t.capacidade_l) * 100));

    document.getElementById(`vol-${t.tank_id}`).textContent = numFmt(t.volume_l, 1);
    document.getElementById(`pct-${t.tank_id}`).textContent = `${numFmt(pct, 1)}%`;

    const fill = document.getElementById(`fill-${t.tank_id}`);
    fill.style.width = `${pct}%`;
    fill.classList.toggle('baixo', pct < 15);
    fill.classList.toggle('vazamento-ativo', cenarios.some(c => c.tipo === 'vazamento'));
    fill.classList.toggle('descarga-ativa', cenarios.some(c => c.tipo === 'descarga'));

    document.getElementById(`temp-${t.tank_id}`).textContent = `${numFmt(t.temperatura_c, 1)} °C`;
    document.getElementById(`agua-${t.tank_id}`).textContent = `${numFmt(t.agua_mm, 1)} mm`;
    document.getElementById(`nivel-${t.tank_id}`).textContent = `${numFmt(t.nivel_mm, 0)} mm`;

    document.getElementById(`cenarios-${t.tank_id}`).innerHTML = cenarios.map(cenarioChipHTML).join('');
  }

  function renderizar(dados) {
    document.getElementById('posto-label').textContent = dados.posto_id;

    const cenariosPorTanque = {};
    for (const c of dados.cenarios_ativos) {
      (cenariosPorTanque[c.tank_id] ||= []).push(c);
    }

    const container = document.getElementById('tanques');
    if (!cardsCriados) {
      container.innerHTML = dados.tanques.map(criarCardHTML).join('');
      cardsCriados = true;
    }

    for (const t of dados.tanques) {
      atualizarCard(t, cenariosPorTanque[t.tank_id] || []);
    }
  }

  function mostrarToast(msg, tipo) {
    const wrap = document.getElementById('toasts');
    const el = document.createElement('div');
    el.className = `toast ${tipo}`;
    el.textContent = msg;
    wrap.appendChild(el);
    requestAnimationFrame(() => el.classList.add('show'));
    setTimeout(() => {
      el.classList.remove('show');
      setTimeout(() => el.remove(), 300);
    }, 2600);
  }

  async function buscarEstado() {
    try {
      const resp = await fetch('/estado');
      if (!resp.ok) throw new Error('estado indisponível');
      renderizar(await resp.json());
      setStatus(true);
    } catch (e) {
      setStatus(false);
    }
  }

  document.getElementById('tanques').addEventListener('click', async (ev) => {
    const btn = ev.target.closest('.acao-btn');
    if (!btn) return;

    const tank = btn.dataset.tank;
    const acao = btn.dataset.acao;
    const textoOriginal = btn.textContent;

    let url, body;
    if (acao === 'descarga') {
      url = '/cenario/descarga';
      body = {
        tank_id: tank,
        litros: Number(document.getElementById(`descarga-litros-${tank}`).value),
        duracao_s: Number(document.getElementById(`descarga-duracao-${tank}`).value),
      };
    } else if (acao === 'vazamento') {
      url = '/cenario/vazamento';
      body = {
        tank_id: tank,
        taxa_l_min: Number(document.getElementById(`vazamento-taxa-${tank}`).value),
        duracao_s: Number(document.getElementById(`vazamento-duracao-${tank}`).value),
      };
    } else {
      url = '/cenario/agua';
      body = {
        tank_id: tank,
        mm: Number(document.getElementById(`agua-mm-${tank}`).value),
      };
    }

    btn.disabled = true;
    btn.textContent = 'Enviando...';
    try {
      const resp = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!resp.ok) throw new Error('falha ao acionar cenário');
      mostrarToast(`${textoOriginal} · ${tank}`, 'ok');
    } catch (e) {
      mostrarToast('Erro ao acionar cenário', 'erro');
    } finally {
      btn.disabled = false;
      btn.textContent = textoOriginal;
    }
  });

  buscarEstado();
  setInterval(buscarEstado, REFRESH_MS);
</script>
</body>
</html>
"""


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=settings.http_port)
