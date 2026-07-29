"use client";

import Link from "next/link";
import { useAgora } from "@/hooks/use-agora";
import { useAnimatedNumber } from "@/hooks/use-animated-number";
import { useAlertFeed } from "@/hooks/use-alert-feed";
import { useHistorico } from "@/hooks/use-historico";
import { useLiveTelemetry } from "@/hooks/use-live-telemetry";
import { formatarDecimal, formatarLitros, formatarRelativo } from "@/lib/format";
import type { Alerta, StatusTanque } from "@/lib/types";
import { AlertFeed } from "./AlertFeed";
import { ConnectionIndicator } from "./ConnectionIndicator";
import { GaugeRadial } from "./GaugeRadial";
import { HistoricoChart } from "./HistoricoChart";

interface TankDetailProps {
  tankId: string;
}

const ROTULO_STATUS: Record<StatusTanque, string> = {
  normal: "normal",
  atencao: "atenção",
  critico: "crítico",
};

function statusDoTanque(alertas: Alerta[]): StatusTanque {
  if (alertas.some((alerta) => alerta.severidade === "critico")) return "critico";
  if (alertas.some((alerta) => alerta.severidade === "atencao")) return "atencao";
  return "normal";
}

export function TankDetail({ tankId }: TankDetailProps) {
  const { tanques, alertasPorTanque, ultimoEvento, status, pronto } = useLiveTelemetry();
  const leitura = tanques[tankId];
  const alertasAbertos = alertasPorTanque[tankId] ?? [];
  const statusTanque = statusDoTanque(alertasAbertos);

  const historico = useHistorico(tankId, leitura);
  const feed = useAlertFeed(tankId, ultimoEvento);

  const agora = useAgora();
  const fillPct = leitura ? (leitura.volume_l / leitura.capacidade_l) * 100 : 0;
  const fillAnimado = useAnimatedNumber(fillPct);
  const volumeAnimado = useAnimatedNumber(leitura?.volume_l ?? 0);
  const temperaturaAnimada = useAnimatedNumber(leitura?.temperatura_c ?? 0);
  const aguaAnimada = useAnimatedNumber(leitura?.agua_mm ?? 0);

  return (
    <div className="detalhe">
      <header className="detalhe__header">
        <Link href="/" className="detalhe__voltar">
          ← Overview
        </Link>
        <ConnectionIndicator status={status} />
      </header>

      {!pronto ? (
        <p className="dashboard__estado" role="status">
          {status === "reconectando" ? "Reconectando ao backend…" : "Carregando telemetria…"}
        </p>
      ) : !leitura ? (
        <p className="dashboard__estado" role="status">
          Tanque &ldquo;{tankId}&rdquo; não encontrado.
        </p>
      ) : (
        <>
          <section className="detalhe__resumo">
            <div className="detalhe__titulo">
              <h1>{leitura.tank_id}</h1>
              <p className="detalhe__produto">{leitura.produto}</p>
              <span className={`status-pill status-pill--${statusTanque}`}>
                <span className="status-pill__ponto" aria-hidden="true" />
                {ROTULO_STATUS[statusTanque]}
              </span>
              <p className="tank-card__timestamp">
                Atualizado {formatarRelativo(leitura.ts, agora)}
              </p>
            </div>

            <div className="detalhe__gauge">
              <GaugeRadial percentual={fillAnimado} status={statusTanque} tamanho={160} />
            </div>

            <dl className="tank-card__stats detalhe__stats">
              <div className="tank-card__stat">
                <dt>Volume</dt>
                <dd>
                  {formatarLitros(volumeAnimado)} <span className="unidade">L</span>
                </dd>
              </div>
              <div className="tank-card__stat">
                <dt>Temperatura</dt>
                <dd>
                  {formatarDecimal(temperaturaAnimada)} <span className="unidade">°C</span>
                </dd>
              </div>
              <div className="tank-card__stat">
                <dt>Água</dt>
                <dd>
                  {formatarDecimal(aguaAnimada)} <span className="unidade">mm</span>
                </dd>
              </div>
            </dl>
          </section>

          <div className="detalhe__grid">
            <HistoricoChart
              serie={historico.serie}
              alertas={feed.alertas ?? []}
              minutos={historico.minutos}
              onMinutosChange={historico.setMinutos}
              carregando={historico.carregando}
              erro={historico.erro}
            />
            <AlertFeed alertas={feed.alertas} carregando={feed.carregando} erro={feed.erro} />
          </div>
        </>
      )}
    </div>
  );
}
