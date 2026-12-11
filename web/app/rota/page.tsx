import { notFound } from "next/navigation";
import RotaListesi from "./RotaListesi";
import { ROTA_ACIK } from "@/lib/rota/api";

export default function Page() {
  if (!ROTA_ACIK) notFound();
  return <RotaListesi />;
}
