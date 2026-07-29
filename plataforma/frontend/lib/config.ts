// O browser executa na máquina do usuário, não dentro do container Docker —
// por isso a base da API precisa vir de uma env pública e nunca de um nome
// de serviço do compose (ex. "backend"), que só resolve dentro da rede interna.
export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE?.replace(/\/$/, "") ?? "http://localhost:8080";

export function wsUrl(): string {
  return `${API_BASE.replace(/^http/, "ws")}/ws`;
}

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}
