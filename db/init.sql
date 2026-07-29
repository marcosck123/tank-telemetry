-- Camada 1: schema de ingestão de leituras de tanques.
-- Executado automaticamente no primeiro boot do container Timescale
-- (montado em /docker-entrypoint-initdb.d).

CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS leituras (
    ts             timestamptz NOT NULL,
    posto_id       text NOT NULL,
    tank_id        text NOT NULL,
    produto        text NOT NULL,
    capacidade_l   double precision NOT NULL,
    volume_l       double precision NOT NULL,
    nivel_mm       double precision NOT NULL,
    temperatura_c  double precision NOT NULL,
    agua_mm        double precision NOT NULL
);

SELECT create_hypertable('leituras', 'ts', if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS leituras_tank_id_ts_idx ON leituras (tank_id, ts DESC);

-- Camada 3: alertas inferidos pelo motor a partir da série de leituras.
CREATE TABLE IF NOT EXISTS alertas (
    id             bigserial PRIMARY KEY,
    posto_id       text NOT NULL,
    tank_id        text NOT NULL,
    tipo           text NOT NULL,
    severidade     text NOT NULL,
    mensagem       text NOT NULL,
    valor_gatilho  double precision NOT NULL,
    criado_em      timestamptz NOT NULL DEFAULT now(),
    resolvido_em   timestamptz NULL
);

CREATE INDEX IF NOT EXISTS alertas_tank_id_resolvido_em_idx ON alertas (tank_id, resolvido_em);
