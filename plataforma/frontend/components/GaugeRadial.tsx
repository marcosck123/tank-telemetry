import type { StatusTanque } from "@/lib/types";

interface GaugeRadialProps {
  percentual: number;
  status: StatusTanque;
  tamanho?: number;
}

const RAIO = 52;
const CIRCUNFERENCIA = 2 * Math.PI * RAIO;

export function GaugeRadial({ percentual, status, tamanho = 132 }: GaugeRadialProps) {
  const clamped = Math.min(100, Math.max(0, percentual));
  const offset = CIRCUNFERENCIA * (1 - clamped / 100);

  return (
    <svg
      width={tamanho}
      height={tamanho}
      viewBox="0 0 120 120"
      className="gauge"
      role="img"
      aria-label={`Nível do tanque em ${clamped.toFixed(0)} por cento da capacidade`}
    >
      <circle className="gauge__trilha" cx="60" cy="60" r={RAIO} />
      <circle
        className={`gauge__arco gauge__arco--${status}`}
        cx="60"
        cy="60"
        r={RAIO}
        strokeDasharray={CIRCUNFERENCIA}
        strokeDashoffset={offset}
      />
      <text x="60" y="56" textAnchor="middle" className="gauge__valor">
        {clamped.toFixed(0)}%
      </text>
      <text x="60" y="74" textAnchor="middle" className="gauge__legenda">
        cheio
      </text>
    </svg>
  );
}
