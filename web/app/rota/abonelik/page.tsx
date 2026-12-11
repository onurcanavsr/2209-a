import { Suspense } from "react";
import Abonelik from "./Abonelik";

export default function Page() {
  return <Suspense fallback={null}><Abonelik /></Suspense>;
}
