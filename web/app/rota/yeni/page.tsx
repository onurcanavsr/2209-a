import { Suspense } from "react";
import { notFound } from "next/navigation";
import Sihirbaz from "./Sihirbaz";
import { ROTA_ACIK } from "@/lib/rota/api";

export default function Page() {
  if (!ROTA_ACIK) notFound();
  return <Suspense fallback={null}><Sihirbaz /></Suspense>;
}
