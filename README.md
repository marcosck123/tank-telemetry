# Tank Telemetry

Plataforma de telemetria em tempo real para tanques de posto de combustível — ingestão, inferência de eventos e visualização ao vivo.

**EN summary:** Real-time telemetry platform for fuel storage tanks. The core idea: the platform never receives a ready-made "event" — it infers deliveries, leaks, and water contamination purely from a raw sensor stream (volume, level, temperature, water), the same signal a real ATG/ESP32 would emit. The source is swappable — today a physics-based simulator, tomorrow real hardware on the same MQTT topic/payload. Stack: Python/FastAPI (async MQTT consumer + inference engine + WebSocket) → TimescaleDB, Next.js/TypeScript dashboard.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![TimescaleDB](https://img.shields.io/badge/TimescaleDB-hypertable-FDB515?logo=timescale&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

## Demo

![Demo](docs/demo.gif)

*Vazamento acionado no simulador → plataforma infere e alerta em tempo real, sem receber o evento pronto.*

Rodar local: [pule para "Como rodar local"](#como-rodar-local).

## O problema

Um posto de combustível precisa monitorar seus tanques em tempo real — nível, temperatura, água — e detectar eventos operacionais (recebimento de combustível, vazamento, contaminação por água) assim que acontecem. Só que o hardware de campo (ATG/ESP32) não diz "houve um vazamento": ele só manda números de sensor a cada poucos segundos. A plataforma precisa deduzir o evento observando a série temporal dessas leituras cruas, sem nenhum campo de intenção no payload.

## Stack e por quê

- **FastAPI + asyncio** — todo o backend é um único processo assíncrono: consumer MQTT, motor de alertas e servidor HTTP/WebSocket rodam na mesma event loop, sem overhead de workers separados para um volume de ingestão modesto.
- **aiomqtt + Eclipse Mosquitto** — MQTT é o protocolo de fato para telemetria de campo (ATGs, PLCs, ESP32); usar o broker real desde o início evita reescrever a camada de ingestão quando o hardware físico entrar.
- **TimescaleDB** — a leitura é dado de série temporal por natureza; hypertable dá particionamento automático por tempo e index otimizado para consultas de janela sem esforço extra de modelagem.
- **asyncpg com SQL direto (sem ORM)** — controle explícito sobre as queries que rodam contra a hypertable (agregações de janela, upserts de alerta); menos camadas de abstração entre o código e o plano de execução.
- **WebSocket (broadcast hub)** — leituras e transições de alerta chegam ao dashboard no instante em que são processadas, sem polling.
- **Next.js 16 + Recharts** — dashboard renderizado no servidor com hidratação client-side para o gráfico histórico e os gauges ao vivo.

## Arquitetura

```mermaid
flowchart LR
    subgraph Fonte["Fonte de leituras (intercambiável)"]
        SIM["Simulador TankFuel<br/>(físics + cenários)"]
        ESP["ESP32 / ATG real<br/>(futuro)"]
    end

    SIM -- "telemetria/{posto}/tanque/{id}/leitura" --> MQTT[(Mosquitto)]
    ESP -. mesmo tópico/payload .-> MQTT

    MQTT --> CONSUMER["Consumer assíncrono<br/>(aiomqtt)"]
    CONSUMER --> DB[(TimescaleDB<br/>hypertable leituras)]
    CONSUMER --> MOTOR["Motor de alertas<br/>janela deslizante + histerese"]
    MOTOR --> DB
    CONSUMER --> HUB["ConnectionHub<br/>(WebSocket broadcast)"]
    MOTOR --> HUB
    HUB --> WEB["Dashboard Next.js<br/>gauges · histórico · alertas"]
    API["REST /api"] --> DB
    WEB --> API
```

O simulador e um eventual ESP32 são intercambiáveis: ambos publicam o mesmo payload JSON (`posto_id`, `tank_id`, `produto`, `volume_l`, `nivel_mm`, `temperatura_c`, `agua_mm`) no mesmo tópico MQTT. O backend não sabe — e não precisa saber — de onde a leitura veio.

## Features principais

- Ingestão assíncrona via MQTT com reconexão automática e validação de payload (Pydantic)
- Persistência em hypertable TimescaleDB (`leituras`), indexada por `tank_id, ts`
- Motor de inferência de alertas por tanque, com histerese anti-flapping (K confirmações para abrir, M para resolver):
  - `descarga` — subida de volume sustentada
  - `vazamento_suspeito` — queda de volume mais rápida que qualquer consumo plausível
  - `agua_alta` — lâmina de água acima do limite
  - `nivel_atencao` / `nivel_critico` — fill% abaixo de limiares, mutuamente exclusivos
- Streaming ao vivo por WebSocket (leituras e transições de alerta) via `ConnectionHub`
- Dashboard Next.js: gauges radiais em tempo real, gráfico histórico por tanque, feed de alertas
- Simulador com painel web de cenários (descarga, vazamento, entrada de água) para demo e teste

## Como rodar local

Pré-requisito: Docker (com Compose).

```bash
git clone <repo>
cd tank-telemetry
docker compose up --build
```

Serviços expostos:

| Serviço | URL |
|---|---|
| Dashboard | http://localhost:3000 |
| API/WebSocket | http://localhost:8080 (`/api`, `/ws`, `/health`) |
| Painel do simulador | http://localhost:8090 |

O simulador sobe junto do stack e já começa a publicar leituras — o banco é populado sem nenhum passo manual.

Para acionar um cenário (ex.: vazamento), use o painel em `:8090` ou:

```bash
curl -X POST http://localhost:8090/cenario/vazamento \
  -H "Content-Type: application/json" \
  -d '{"tank_id": "TQ-01", "taxa_l_min": 15, "duracao_s": 120}'
```

## Testes

```bash
# backend
cd plataforma/backend && pytest

# simulador
cd simulador && pytest
```

26 casos de teste no total, cobrindo:

- **Física do simulador** (`simulador/test_physics.py`) — invariantes do modelo (volume nunca negativo/acima da capacidade, cenários de descarga/vazamento/água aplicados corretamente)
- **Ingestão** (`test_ingest.py`) — payload MQTT até persistência no Postgres/Timescale
- **Motor de alertas** (`test_alertas.py`) — sequências sintéticas de leituras validando abertura/resolução de cada regra e a histerese (K/M confirmações)
- **Hub de WebSocket** (`test_hub.py`) — broadcast e gerenciamento de conexões
- **API REST** (`test_api.py`) — endpoints `/tanques`, `/tanques/{id}/historico`, `/alertas`

## Decisões técnicas / trade-offs

**Fonte de dados desacoplada.** A plataforma só consome leituras cruas por MQTT — trocar o simulador por um ESP32/ATG real no mesmo tópico e payload não muda uma linha do backend. Trade-off: toda a inteligência (o que é descarga, o que é vazamento) precisa ser inferida do stream, o que é mais trabalhoso que simplesmente receber um evento pronto — mas é fielmente o que hardware de campo real entrega.

**Inferência por janela deslizante + histerese anti-flapping.** Cada regra (`alertas.py`) opera sobre uma janela em memória por tanque, com K confirmações consecutivas para abrir um alerta e M para resolvê-lo, evitando abrir/fechar alertas a cada ruído de leitura. Trade-off: são heurísticas com limiares configuráveis (`atencao_pct`, `vazamento_teto_l_min`, etc.) que precisam ser calibrados por tanque/produto — não é um modelo de ML.

**asyncpg com SQL cru, sem ORM.** As queries de série temporal (janela de histórico, upsert de alerta) são escritas à mão contra a hypertable, dando controle total sobre o plano de execução. Trade-off: mais SQL para manter manualmente, sem migrations automáticas de schema.

**TimescaleDB em vez de Postgres puro.** A tabela `leituras` é uma hypertable com índice `(tank_id, ts DESC)`, otimizada para consultas de janela recente. Trade-off: uma dependência extra sobre Postgres puro, mas justificada pelo domínio ser fundamentalmente série temporal.

## Roadmap

- Substituir/complementar o simulador por um ESP32 físico publicando no mesmo contrato MQTT
- Autenticação e suporte a múltiplos postos (multi-tenant)
- Alertas externos (webhook, e-mail) além do WebSocket interno
- Continuous aggregates / downsampling no TimescaleDB para históricos longos
- Deploy público de demonstração
