export interface Leitura {
  posto_id: string;
  tank_id: string;
  produto: string;
  ts: string;
  capacidade_l: number;
  volume_l: number;
  nivel_mm: number;
  temperatura_c: number;
  agua_mm: number;
}

export type Severidade = "info" | "atencao" | "critico";

export interface Alerta {
  id: number;
  posto_id: string;
  tank_id: string;
  tipo: string;
  severidade: Severidade;
  mensagem: string;
  valor_gatilho: number;
  criado_em: string;
  resolvido_em: string | null;
}

export type WsMessage =
  | { type: "snapshot"; tanques: Leitura[]; alertas_abertos: Alerta[] }
  | { type: "leitura"; payload: Leitura }
  | { type: "alerta_aberto"; payload: Alerta }
  | { type: "alerta_resolvido"; payload: Alerta };

export type ConnectionStatus = "conectando" | "conectado" | "reconectando";

export type StatusTanque = "normal" | "atencao" | "critico";

export interface HistoricoPonto {
  ts: string;
  volume_l: number;
  nivel_mm: number;
  temperatura_c: number;
  agua_mm: number;
}

export interface UltimoEventoAlerta {
  tipo: "alerta_aberto" | "alerta_resolvido";
  alerta: Alerta;
  seq: number;
}
