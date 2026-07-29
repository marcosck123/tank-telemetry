const formatadorLitros = new Intl.NumberFormat("pt-BR", {
  maximumFractionDigits: 0,
});

const formatadorDecimal = new Intl.NumberFormat("pt-BR", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

const formatadorHorario = new Intl.DateTimeFormat("pt-BR", {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

export function formatarLitros(valor: number): string {
  return formatadorLitros.format(valor);
}

export function formatarDecimal(valor: number): string {
  return formatadorDecimal.format(valor);
}

export function formatarRelativo(iso: string, agoraMs: number): string {
  const diffMs = agoraMs - new Date(iso).getTime();
  const diffS = Math.max(0, Math.round(diffMs / 1000));

  if (diffS < 5) return "agora";
  if (diffS < 60) return `há ${diffS}s`;

  const diffMin = Math.round(diffS / 60);
  if (diffMin < 60) return `há ${diffMin}min`;

  const diffH = Math.round(diffMin / 60);
  return `há ${diffH}h`;
}

export function formatarHorario(iso: string): string {
  return formatadorHorario.format(new Date(iso));
}

export function formatarDuracao(inicioIso: string, fimIso: string): string {
  const totalS = Math.max(
    0,
    Math.round((new Date(fimIso).getTime() - new Date(inicioIso).getTime()) / 1000)
  );
  const min = Math.floor(totalS / 60);
  const s = totalS % 60;
  if (min === 0) return `${s}s`;
  return `${min}m${s.toString().padStart(2, "0")}s`;
}
