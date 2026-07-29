"use client";

import { useEffect, useRef, useState } from "react";
import { apiUrl } from "@/lib/config";
import type { HistoricoPonto, Leitura } from "@/lib/types";

export const JANELAS_MINUTOS = [30, 60, 180] as const;
export type JanelaMinutos = (typeof JANELAS_MINUTOS)[number];

export interface UseHistoricoResult {
  serie: HistoricoPonto[];
  carregando: boolean;
  erro: boolean;
  minutos: JanelaMinutos;
  setMinutos: (minutos: JanelaMinutos) => void;
}

/**
 * Histórico inicial vem do REST (`/historico?minutos=`); o crescimento em tempo
 * real vem das leituras do WebSocket já conectado por `useLiveTelemetry` — nunca
 * um refetch por tick. Trocar a janela refaz o fetch (mais dados podem ser
 * necessários do que o que já está em memória).
 */
export function useHistorico(
  tankId: string,
  leituraAtual: Leitura | undefined
): UseHistoricoResult {
  const [minutos, setMinutos] = useState<JanelaMinutos>(30);
  const [serie, setSerie] = useState<HistoricoPonto[]>([]);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState(false);
  const ultimoTsRef = useRef<string | null>(null);

  useEffect(() => {
    let cancelado = false;
    setCarregando(true);
    setErro(false);

    fetch(apiUrl(`/api/tanques/${tankId}/historico?minutos=${minutos}`))
      .then((resp) => {
        if (!resp.ok) throw new Error(`historico respondeu ${resp.status}`);
        return resp.json() as Promise<HistoricoPonto[]>;
      })
      .then((pontos) => {
        if (cancelado) return;
        setSerie(pontos);
        ultimoTsRef.current = pontos.length > 0 ? pontos[pontos.length - 1].ts : null;
        setCarregando(false);
      })
      .catch(() => {
        if (cancelado) return;
        setErro(true);
        setCarregando(false);
      });

    return () => {
      cancelado = true;
    };
  }, [tankId, minutos]);

  useEffect(() => {
    if (!leituraAtual || leituraAtual.ts === ultimoTsRef.current) return;

    ultimoTsRef.current = leituraAtual.ts;
    const novoPonto: HistoricoPonto = {
      ts: leituraAtual.ts,
      volume_l: leituraAtual.volume_l,
      nivel_mm: leituraAtual.nivel_mm,
      temperatura_c: leituraAtual.temperatura_c,
      agua_mm: leituraAtual.agua_mm,
    };

    setSerie((atual) => {
      const limite = Date.now() - minutos * 60_000;
      const podado = atual.filter((ponto) => new Date(ponto.ts).getTime() >= limite);
      return [...podado, novoPonto];
    });
  }, [leituraAtual, minutos]);

  return { serie, carregando, erro, minutos, setMinutos };
}
