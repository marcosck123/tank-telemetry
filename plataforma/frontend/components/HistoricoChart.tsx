"use client";

import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { TooltipContentProps } from "recharts";
import { JANELAS_MINUTOS, type JanelaMinutos } from "@/hooks/use-historico";
import { formatarHorario, formatarLitros } from "@/lib/format";
import type { Alerta, HistoricoPonto } from "@/lib/types";

interface HistoricoChartProps {
  serie: HistoricoPonto[];
  alertas: Alerta[];
  minutos: JanelaMinutos;
  onMinutosChange: (minutos: JanelaMinutos) => void;
  carregando: boolean;
  erro: boolean;
}

interface PontoGrafico {
  tsMs: number;
  volume_l: number;
}

const ROTULO_JANELA: Record<JanelaMinutos, string> = {
  30: "30 min",
  60: "60 min",
  180: "3 h",
};

const COR_SEVERIDADE: Record<Alerta["severidade"], string> = {
  info: "var(--text-dim)",
  atencao: "var(--status-atencao)",
  critico: "var(--status-critico)",
};

function TooltipCustomizado({ active, payload }: TooltipContentProps<number, string>) {
  if (!active || !payload || payload.length === 0) return null;
  const ponto = payload[0]?.payload as PontoGrafico | undefined;
  if (!ponto) return null;

  return (
    <div className="chart-tooltip">
      <p className="chart-tooltip__ts">{formatarHorario(new Date(ponto.tsMs).toISOString())}</p>
      <p className="chart-tooltip__valor">{formatarLitros(ponto.volume_l)} L</p>
    </div>
  );
}

export function HistoricoChart({
  serie,
  alertas,
  minutos,
  onMinutosChange,
  carregando,
  erro,
}: HistoricoChartProps) {
  const dados: PontoGrafico[] = serie.map((ponto) => ({
    tsMs: new Date(ponto.ts).getTime(),
    volume_l: ponto.volume_l,
  }));

  const limiteInferior = Date.now() - minutos * 60_000;
  const alertasNaJanela = alertas.filter(
    (alerta) => new Date(alerta.criado_em).getTime() >= limiteInferior
  );

  return (
    <section className="chart-card">
      <header className="chart-card__header">
        <h3>Histórico de volume</h3>
        <div className="janela-seletor" role="group" aria-label="Janela do histórico">
          {JANELAS_MINUTOS.map((valor) => (
            <button
              key={valor}
              type="button"
              className={`janela-seletor__botao ${valor === minutos ? "janela-seletor__botao--ativo" : ""}`}
              onClick={() => onMinutosChange(valor)}
              aria-pressed={valor === minutos}
            >
              {ROTULO_JANELA[valor]}
            </button>
          ))}
        </div>
      </header>

      <div className="chart-card__corpo">
        {erro ? (
          <p className="chart-card__estado">Não foi possível carregar o histórico.</p>
        ) : carregando && dados.length === 0 ? (
          <p className="chart-card__estado">Carregando histórico…</p>
        ) : dados.length === 0 ? (
          <p className="chart-card__estado">Sem leituras nesta janela ainda.</p>
        ) : (
          <ResponsiveContainer width="100%" height={280}>
            <AreaChart data={dados} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
              <defs>
                <linearGradient id="volumeGradiente" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.35} />
                  <stop offset="100%" stopColor="var(--accent)" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="var(--border)" strokeDasharray="3 6" vertical={false} />
              <XAxis
                dataKey="tsMs"
                type="number"
                domain={["dataMin", "dataMax"]}
                tickFormatter={(valor: number) => formatarHorario(new Date(valor).toISOString())}
                stroke="var(--text-dim)"
                tick={{ fontSize: 11, fontFamily: "var(--font-numeric)" }}
                minTickGap={40}
              />
              <YAxis
                stroke="var(--text-dim)"
                tick={{ fontSize: 11, fontFamily: "var(--font-numeric)" }}
                width={64}
                tickFormatter={(valor: number) => formatarLitros(valor)}
              />
              <Tooltip content={TooltipCustomizado} />
              {alertasNaJanela.map((alerta) => (
                <ReferenceLine
                  key={alerta.id}
                  x={new Date(alerta.criado_em).getTime()}
                  stroke={COR_SEVERIDADE[alerta.severidade]}
                  strokeDasharray="4 4"
                  strokeOpacity={0.7}
                />
              ))}
              <Area
                type="monotone"
                dataKey="volume_l"
                stroke="var(--accent)"
                strokeWidth={2}
                fill="url(#volumeGradiente)"
                isAnimationActive={false}
              />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  );
}
