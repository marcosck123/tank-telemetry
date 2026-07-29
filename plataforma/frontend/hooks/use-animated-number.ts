"use client";

import { useEffect, useRef, useState } from "react";

const DURACAO_MS = 500;

/** Anima a transição entre o valor atual e um novo alvo (easing ease-out-cubic). */
export function useAnimatedNumber(valorAlvo: number): number {
  const [valorExibido, setValorExibido] = useState(valorAlvo);
  const origemRef = useRef(valorAlvo);
  const inicioRef = useRef<number | null>(null);
  const frameRef = useRef<number | null>(null);

  useEffect(() => {
    origemRef.current = valorExibido;
    inicioRef.current = null;

    function passo(timestamp: number) {
      if (inicioRef.current === null) inicioRef.current = timestamp;
      const decorrido = timestamp - inicioRef.current;
      const progresso = Math.min(1, decorrido / DURACAO_MS);
      const suavizado = 1 - Math.pow(1 - progresso, 3);
      const valor = origemRef.current + (valorAlvo - origemRef.current) * suavizado;
      setValorExibido(valor);
      if (progresso < 1) {
        frameRef.current = requestAnimationFrame(passo);
      }
    }

    frameRef.current = requestAnimationFrame(passo);
    return () => {
      if (frameRef.current !== null) cancelAnimationFrame(frameRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [valorAlvo]);

  return valorExibido;
}
