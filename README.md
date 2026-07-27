# TankFuel

Simulador de tanques de um posto de combustível brasileiro. Finge ser um
conjunto de tanques com telemetria estilo ATG (Veeder-Root) e publica
leituras via MQTT — exatamente como um ESP32 real publicaria. Inclui um
painel web para disparar cenários (descarga, vazamento, entrada de água)
ao vivo durante demonstrações.

Sem banco de dados: todo o estado vive em memória enquanto o processo roda.

## Como rodar

### Com Docker (Mosquitto + simulador)

```bash
docker compose up --build
```

- Painel: http://localhost:8080
- Broker MQTT: `localhost:1883`

### Local (broker próprio)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # ajuste MQTT_HOST se necessário
python main.py
```

Requer um broker MQTT acessível em `MQTT_HOST:MQTT_PORT` (ex.: `mosquitto -p 1883`).

## Configuração (env)

| Variável       | Padrão                  | Descrição                                   |
|----------------|--------------------------|----------------------------------------------|
| `MQTT_HOST`    | `localhost`              | Host do broker MQTT                          |
| `MQTT_PORT`    | `1883`                   | Porta do broker MQTT                         |
| `POSTO_ID`     | `posto-001`              | Identificador do posto nos tópicos/payloads  |
| `TICK_SECONDS` | `2`                      | Intervalo entre leituras publicadas          |
| `HTTP_PORT`    | `8080`                   | Porta da API/painel                          |
| `TANKS_JSON`   | 3 tanques de exemplo     | Lista de tanques (ver `.env.example`)        |

## Contrato de publicação MQTT

Tópico: `telemetria/{posto_id}/tanque/{tank_id}/leitura` (QoS 1, `retained=false`), uma leitura por tanque a cada `TICK_SECONDS`.

```json
{
  "posto_id": "posto-001",
  "tank_id": "TQ-01",
  "produto": "diesel_s10",
  "ts": "2026-07-26T14:03:12Z",
  "capacidade_l": 20000,
  "volume_l": 14230.5,
  "nivel_mm": 1820,
  "temperatura_c": 24.8,
  "agua_mm": 3.2
}
```

Verificar com:

```bash
mosquitto_sub -h localhost -t 'telemetria/#' -v
```

## API

- `GET /` — painel de controle.
- `GET /estado` — estado atual de todos os tanques + cenários ativos.
- `GET /health` — `{"status": "ok"}`.
- `POST /cenario/descarga` — sobe o volume em rampa.
- `POST /cenario/vazamento` — remove volume a uma taxa constante, além do consumo normal.
- `POST /cenario/agua` — aumenta a lâmina de água (degrau com pequena subida gradual).

### Exemplos

```bash
# Descarga de caminhão: +8000 L ao longo de 90s
curl -X POST localhost:8080/cenario/descarga \
  -H 'Content-Type: application/json' \
  -d '{"tank_id": "TQ-01", "litros": 8000, "duracao_s": 90}'

# Vazamento: -20 L/min por 3 minutos
curl -X POST localhost:8080/cenario/vazamento \
  -H 'Content-Type: application/json' \
  -d '{"tank_id": "TQ-01", "taxa_l_min": 20, "duracao_s": 180}'

# Entrada de água: +15 mm
curl -X POST localhost:8080/cenario/agua \
  -H 'Content-Type: application/json' \
  -d '{"tank_id": "TQ-01", "mm": 15}'

curl localhost:8080/estado
```

## Escopo (Fase 1)

Sem autenticação, sem persistência, sem hardware real, sem múltiplos postos,
sem histórico. Estado reinicia a cada restart do processo.
