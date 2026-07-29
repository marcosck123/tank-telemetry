"use client";

import { useAgora } from "@/hooks/use-agora";
import { formatarDuracao, formatarHorario } from "@/lib/format";
import type { Alerta } from "@/lib/types";

interface AlertFeedProps {
  alertas: Alerta[] | null;
  carregando: boolean;
  erro: boolean;
}

const ROTULO_TIPO: Record<string, string> = {
  descarga: "Descarga",
  vazamento_suspeito: "Vazamento suspeito",
  nivel_atencao: "Nível de atenção",
  nivel_critico: "Nível crítico",
  agua_alta: "Água alta",
};

function rotuloTipo(tipo: string): string {
  return ROTULO_TIPO[tipo] ?? tipo;
}

export function AlertFeed({ alertas, carregando, erro }: AlertFeedProps) {
  const agora = useAgora(1000);

  return (
    <section className="alert-feed">
      <header className="alert-feed__header">
        <h3>Alertas do tanque</h3>
      </header>

      {erro ? (
        <p className="alert-feed__estado">Não foi possível carregar os alertas.</p>
      ) : carregando || alertas === null ? (
        <p className="alert-feed__estado">Carregando alertas…</p>
      ) : alertas.length === 0 ? (
        <p className="alert-feed__estado">Nenhum alerta registrado para este tanque.</p>
      ) : (
        <ul className="alert-feed__lista">
          {alertas.map((alerta) => {
            const ativo = alerta.resolvido_em === null;
            const duracao = ativo
              ? formatarDuracao(alerta.criado_em, new Date(agora).toISOString())
              : formatarDuracao(alerta.criado_em, alerta.resolvido_em as string);

            return (
              <li
                key={alerta.id}
                className={`alert-feed__item alert-feed__item--${alerta.severidade}`}
              >
                <div className="alert-feed__item-topo">
                  <span className="alert-feed__tipo">{rotuloTipo(alerta.tipo)}</span>
                  {ativo ? (
                    <span className="alert-feed__badge alert-feed__badge--ativo">ativo</span>
                  ) : (
                    <span className="alert-feed__badge">resolvido</span>
                  )}
                </div>
                <p className="alert-feed__mensagem">{alerta.mensagem}</p>
                <p className="alert-feed__horario">
                  aberto às {formatarHorario(alerta.criado_em)}
                  {ativo
                    ? ` · ativo há ${duracao}`
                    : ` · resolvido às ${formatarHorario(alerta.resolvido_em as string)} · durou ${duracao}`}
                </p>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
