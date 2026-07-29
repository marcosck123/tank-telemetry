from __future__ import annotations

import json
import logging

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str = "postgresql://tele:tele@localhost:5432/telemetria"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_topic: str = "telemetria/+/tanque/+/leitura"
    log_level: str = "INFO"
    cors_origins: str = "*"

    # Motor de alertas (Camada 3) — limiares de inferência sobre a janela de leituras.
    window_size: int = 20
    atencao_pct: float = 25.0
    critico_pct: float = 15.0
    agua_mm_max: float = 25.0
    vazamento_teto_l_min: float = 14.0
    descarga_min_subida_l_min: float = 20.0
    k_confirmacoes: int = 3
    m_resolucoes: int = 3


settings = Settings()


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        try:
            payload = json.loads(record.getMessage())
        except (json.JSONDecodeError, TypeError):
            payload = {"mensagem": record.getMessage()}
        payload.setdefault("logger", record.name)
        payload.setdefault("nivel", record.levelname)
        payload["ts"] = self.formatTime(record, "%Y-%m-%dT%H:%M:%S")
        return json.dumps(payload)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(_JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
