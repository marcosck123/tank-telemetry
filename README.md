# Tank Telemetry

Real-time IoT telemetry pipeline for fuel storage tanks. A simulator publishes tank-gauge readings (volume, level, temperature, water contamination) over MQTT exactly as a real automatic tank gauge (ATG, e.g. Veeder-Root) or an ESP32-based sensor would, and a FastAPI service ingests that stream asynchronously and persists it to a time-series database.

Built to model the kind of hardware-to-cloud pipeline used in industrial/retail tank monitoring, with realistic operational scenarios (delivery, leak, water ingress) for demos and testing.

## Architecture

- **Simulator** — generates realistic tank readings and publishes them via MQTT; includes a small web panel to trigger live scenarios (delivery, leak, water ingress) for demos
- **Broker** — Eclipse Mosquitto (MQTT)
- **Backend** — FastAPI service that consumes the MQTT stream asynchronously and persists readings
- **Database** — TimescaleDB (PostgreSQL) for time-series storage


## Tech stack

Python, FastAPI, asyncio, MQTT (Eclipse Mosquitto), TimescaleDB/PostgreSQL, Docker Compose

## Running it

```bash
docker compose up --build
```

This starts the MQTT broker, TimescaleDB, and the backend API together.

## API

- `GET /health` — service health check
- `GET /tanques` — latest reading persisted for each tank


## MQTT payload

Topic: `telemetry/{station_id}/tank/{tank_id}/reading` (QoS 1)

```json
{
  "tank_id": "TQ-01",
    "product": "diesel_s10",
      "volume_l": 14230.5,
        "level_mm": 1820,
          "temperature_c": 24.8,
            "water_mm": 3.2
            }
            ```

            ## Status

            Personal project, phase 1. The simulator has no auth and keeps state in memory; the backend/DB stack persists real telemetry history via TimescaleDB. Built to practice async Python, MQTT-based IoT ingestion, and time-series storage.
            
