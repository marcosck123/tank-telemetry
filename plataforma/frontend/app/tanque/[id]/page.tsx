import Link from "next/link";

export default async function TanqueDetalhePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;

  return (
    <main className="stub">
      <h1>{id}</h1>
      <p>Tela de detalhe em breve — histórico e alertas chegam na próxima etapa.</p>
      <Link href="/">Voltar para o overview</Link>
    </main>
  );
}
