import { TankDetail } from "@/components/TankDetail";

export default async function TanqueDetalhePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;

  return <TankDetail tankId={id} />;
}
