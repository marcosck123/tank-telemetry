import type { ConnectionStatus } from "@/lib/types";

const ROTULO: Record<ConnectionStatus, string> = {
  conectando: "Conectando",
  conectado: "Ao vivo",
  reconectando: "Reconectando",
};

interface ConnectionIndicatorProps {
  status: ConnectionStatus;
}

export function ConnectionIndicator({ status }: ConnectionIndicatorProps) {
  return (
    <div
      className={`conexao conexao--${status}`}
      role="status"
      aria-live="polite"
      aria-label={`Status da conexão: ${ROTULO[status]}`}
    >
      <span className="conexao__ponto" aria-hidden="true" />
      <span className="conexao__rotulo">{ROTULO[status]}</span>
    </div>
  );
}
