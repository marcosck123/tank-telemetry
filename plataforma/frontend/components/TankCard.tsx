"use client";

import Link from "next/link";
import { useAgora } from "@/hooks/use-agora";
import { useAnimatedNumber } from "@/hooks/use-animated-number";
import { formatarDecimal, formatarLitros, formatarRelativo } from "@/lib/format";
import type { Alerta, Leitura, StatusTanque } from "@/lib/types";
import { GaugeRadial } from "./GaugeRadial";

interface TankCardProps {
  leitura: Leitura;
  alertas: Alerta[];
  indice: number;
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

export function TankCard({ leitura, alertas, indice }: TankCardProps) {
  const status = statusDoTanque(alertas);
  const fillPct = (leitura.volume_l / leitura.capacidade_l) * 100;

  const fillAnimado = useAnimatedNumber(fillPct);
  const volumeAnimado = useAnimatedNumber(leitura.volume_l);
  const temperaturaAnimada = useAnimatedNumber(leitura.temperatura_c);
  const aguaAnimada = useAnimatedNumber(leitura.agua_mm);
  const agora = useAgora();

  return (
    <Link
      href={`/tanque/${leitura.tank_id}`}
      className={`tank-card tank-card--${status}`}
      style={{ animationDelay: `${indice * 80}ms` }}
    >
      <header className="tank-card__header">
        <div>
          <h2 className="tank-card__id">{leitura.tank_id}</h2>
          <p className="tank-card__produto">{leitura.produto}</p>
        </div>
        <div className="tank-card__badges">
          <span className={`status-pill status-pill--${status}`}>
            <span className="status-pill__ponto" aria-hidden="true" />
            {ROTULO_STATUS[status]}
          </span>
          {alertas.length > 0 ? (
            <span className="alertas-badge" aria-label={`${alertas.length} alerta(s) ativo(s)`}>
              {alertas.length} ativo{alertas.length > 1 ? "s" : ""}
            </span>
          ) : null}
        </div>
      </header>

      <div className="tank-card__gauge">
        <GaugeRadial percentual={fillAnimado} status={status} />
      </div>

      <dl className="tank-card__stats">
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

      <p className="tank-card__timestamp">Atualizado {formatarRelativo(leitura.ts, agora)}</p>
    </Link>
  );
}
