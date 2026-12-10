import { Suspense } from "react";
import RotaDetay from "./RotaDetay";

export default async function Sayfa({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <Suspense fallback={null}><RotaDetay id={id} /></Suspense>;
}
