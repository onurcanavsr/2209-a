import { Suspense } from "react";
import { notFound } from "next/navigation";
import RotaDetay from "./RotaDetay";
import { ROTA_ACIK } from "@/lib/rota/api";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  if (!ROTA_ACIK) notFound();
  const { id } = await params;
  return <Suspense fallback={null}><RotaDetay id={id} /></Suspense>;
}
