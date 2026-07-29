"use client";

import { useEffect, useState } from "react";
import { apiUrl } from "@/lib/config";
import type { Alerta, UltimoEventoAlerta } from "@/lib/types";

export interface UseAlertFeedResult {
  alertas: Alerta[] | null;
  carregando: boolean;
  erro: boolean;
}

/**
 * Histórico completo (abertos + resolvidos) vem do REST; as atualizações ao
 * vivo chegam via `ultimoEvento`, o mesmo evento bruto que `useLiveTelemetry`
 * já recebe da única conexão WS — sem uma segunda conexão.
 */
export function useAlertFeed(
  tankId: string,
  ultimoEvento: UltimoEventoAlerta | null
): UseAlertFeedResult {
  const [alertas, setAlertas] = useState<Alerta[] | null>(null);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState(false);

  useEffect(() => {
    let cancelado = false;
    setCarregando(true);
    setErro(false);

    fetch(apiUrl("/api/alertas?status=todos"))
      .then((resp) => {
        if (!resp.ok) throw new Error(`alertas respondeu ${resp.status}`);
        return resp.json() as Promise<Alerta[]>;
      })
      .then((todos) => {
        if (cancelado) return;
        setAlertas(todos.filter((alerta) => alerta.tank_id === tankId));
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
  }, [tankId]);

  useEffect(() => {
    if (!ultimoEvento || ultimoEvento.alerta.tank_id !== tankId) return;

    setAlertas((atual) => {
      if (!atual) return atual;
      const alerta = ultimoEvento.alerta;
      const jaExiste = atual.some((existente) => existente.id === alerta.id);

      if (!jaExiste) return [alerta, ...atual];
      return atual.map((existente) => (existente.id === alerta.id ? alerta : existente));
    });
  }, [ultimoEvento, tankId]);

  return { alertas, carregando, erro };
}
