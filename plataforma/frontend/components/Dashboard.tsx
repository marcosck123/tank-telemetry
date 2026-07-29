"use client";

import { useLiveTelemetry } from "@/hooks/use-live-telemetry";
import { ConnectionIndicator } from "./ConnectionIndicator";
import { TankCard } from "./TankCard";

export function Dashboard() {
  const { tanques, alertasPorTanque, status, pronto } = useLiveTelemetry();
  const lista = Object.values(tanques).sort((a, b) => a.tank_id.localeCompare(b.tank_id));
  const postoId = lista[0]?.posto_id;

  return (
    <div className="dashboard">
      <header className="dashboard__header">
        <div className="dashboard__titulo">
          <h1>TankFuel</h1>
          <p className="dashboard__subtitulo">
            Telemetria em tempo real{postoId ? ` · ${postoId}` : ""}
          </p>
        </div>
        <ConnectionIndicator status={status} />
      </header>

      {!pronto ? (
        <p className="dashboard__estado" role="status">
          {status === "reconectando" ? "Reconectando ao backend…" : "Carregando telemetria…"}
        </p>
      ) : (
        <div className="dashboard__grid">
          {lista.map((leitura, indice) => (
            <TankCard
              key={leitura.tank_id}
              leitura={leitura}
              alertas={alertasPorTanque[leitura.tank_id] ?? []}
              indice={indice}
            />
          ))}
        </div>
      )}
    </div>
  );
}
