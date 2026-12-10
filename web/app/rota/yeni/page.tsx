import Sihirbaz from "./Sihirbaz";
import { Suspense } from "react";

export default function Yeni() {
  return <Suspense fallback={null}><Sihirbaz /></Suspense>;
}
