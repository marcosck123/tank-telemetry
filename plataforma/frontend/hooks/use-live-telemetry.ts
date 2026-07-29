"use client";

import { useEffect, useRef, useState } from "react";
import { wsUrl } from "@/lib/config";
import type {
  Alerta,
  ConnectionStatus,
  Leitura,
  UltimoEventoAlerta,
  WsMessage,
} from "@/lib/types";

const BACKOFF_INICIAL_MS = 1000;
const BACKOFF_MAXIMO_MS = 15000;

export interface UseLiveTelemetryResult {
  tanques: Record<string, Leitura>;
  alertasPorTanque: Record<string, Alerta[]>;
  /** Último evento bruto de alerta (aberto/resolvido), com o payload completo —
   * usado pelo feed de alertas da tela de detalhe para reagir em tempo real
   * sem precisar de uma segunda conexão WS. */
  ultimoEvento: UltimoEventoAlerta | null;
  status: ConnectionStatus;
  pronto: boolean;
}

export function useLiveTelemetry(): UseLiveTelemetryResult {
  const [tanques, setTanques] = useState<Record<string, Leitura>>({});
  const [alertasPorTanque, setAlertasPorTanque] = useState<Record<string, Alerta[]>>({});
  const [ultimoEvento, setUltimoEvento] = useState<UltimoEventoAlerta | null>(null);
  const [status, setStatus] = useState<ConnectionStatus>("conectando");
  const [pronto, setPronto] = useState(false);

  const socketRef = useRef<WebSocket | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const backoffRef = useRef(BACKOFF_INICIAL_MS);
  const desmontadoRef = useRef(false);
  const seqRef = useRef(0);

  useEffect(() => {
    desmontadoRef.current = false;

    function aplicarMensagem(mensagem: WsMessage) {
      switch (mensagem.type) {
        case "snapshot": {
          const mapaTanques: Record<string, Leitura> = {};
          for (const leitura of mensagem.tanques) {
            mapaTanques[leitura.tank_id] = leitura;
          }
          setTanques(mapaTanques);

          const mapaAlertas: Record<string, Alerta[]> = {};
          for (const alerta of mensagem.alertas_abertos) {
            const lista = mapaAlertas[alerta.tank_id] ?? [];
            lista.push(alerta);
            mapaAlertas[alerta.tank_id] = lista;
          }
          setAlertasPorTanque(mapaAlertas);
          setPronto(true);
          return;
        }
        case "leitura": {
          const leitura = mensagem.payload;
          setTanques((atual) => ({ ...atual, [leitura.tank_id]: leitura }));
          return;
        }
        case "alerta_aberto": {
          const alerta = mensagem.payload;
          setAlertasPorTanque((atual) => {
            const lista = atual[alerta.tank_id] ?? [];
            if (lista.some((existente) => existente.id === alerta.id)) return atual;
            return { ...atual, [alerta.tank_id]: [...lista, alerta] };
          });
          seqRef.current += 1;
          setUltimoEvento({ tipo: "alerta_aberto", alerta, seq: seqRef.current });
          return;
        }
        case "alerta_resolvido": {
          const alerta = mensagem.payload;
          setAlertasPorTanque((atual) => {
            const lista = atual[alerta.tank_id];
            if (!lista) return atual;
            return {
              ...atual,
              [alerta.tank_id]: lista.filter((existente) => existente.id !== alerta.id),
            };
          });
          seqRef.current += 1;
          setUltimoEvento({ tipo: "alerta_resolvido", alerta, seq: seqRef.current });
          return;
        }
        default: {
          const _exaustivo: never = mensagem;
          return _exaustivo;
        }
      }
    }

    function agendarReconexao() {
      const espera = backoffRef.current;
      backoffRef.current = Math.min(espera * 2, BACKOFF_MAXIMO_MS);
      timerRef.current = setTimeout(conectar, espera);
    }

    function conectar() {
      if (desmontadoRef.current) return;

      const socket = new WebSocket(wsUrl());
      socketRef.current = socket;

      socket.onopen = () => {
        if (desmontadoRef.current) return;
        backoffRef.current = BACKOFF_INICIAL_MS;
        setStatus("conectado");
      };

      socket.onmessage = (evento) => {
        if (desmontadoRef.current) return;
        try {
          const mensagem = JSON.parse(evento.data as string) as WsMessage;
          aplicarMensagem(mensagem);
        } catch {
          // payload inesperado: ignora esta mensagem, mantém a conexão viva
        }
      };

      socket.onclose = () => {
        socketRef.current = null;
        if (desmontadoRef.current) return;
        setStatus("reconectando");
        agendarReconexao();
      };

      socket.onerror = () => {
        socket.close();
      };
    }

    conectar();

    return () => {
      desmontadoRef.current = true;
      if (timerRef.current) clearTimeout(timerRef.current);
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, []);

  return { tanques, alertasPorTanque, ultimoEvento, status, pronto };
}
