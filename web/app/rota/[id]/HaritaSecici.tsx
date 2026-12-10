"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import Harita2B, { type HaritaProps } from "./Harita2B";
import { useT } from "@/lib/i18n/client";

// three.js yalnızca bu sayfada ve yalnızca 3D seçilirse yüklenir (ana sayfa ve belge sayfaları etkilenmez)
const Harita3B = dynamic(() => import("./Harita3B"), { ssr: false, loading: () => <p className="hint" role="status">…</p> });

type Mod = "2d" | "3d";
const ANAHTAR = "rota.harita";

/** WebGL2 var mı, hareket azaltma/veri tasarrufu/düşük bellek açık mı? Uygun değilse varsayılan 2D olur. */
export function varsayilanMod(): Mod {
  try {
    const n = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } };
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return "2d";
    if (n.connection?.saveData) return "2d";
    if (n.deviceMemory !== undefined && n.deviceMemory <= 2) return "2d";
    const c = document.createElement("canvas");
    if (!c.getContext("webgl2")) return "2d";
    return "3d";
  } catch { return "2d"; }
}

export default function HaritaSecici(props: HaritaProps) {
  const t = useT();
  const [mod, setMod] = useState<Mod | null>(null);
  useEffect(() => {
    let kayitli: string | null = null;
    try { kayitli = localStorage.getItem(ANAHTAR); } catch {}
    setMod(kayitli === "2d" || kayitli === "3d" ? kayitli : varsayilanMod());
  }, []);
  function sec(m: Mod) { setMod(m); try { localStorage.setItem(ANAHTAR, m); } catch {} }
  if (!mod) return <div className="rota-harita-kutu" style={{ minHeight: 200 }} />;
  return (
    <div className="rota-harita-kutu">
      <div className="row rota-harita-ust">
        <button type="button" className="btn sec" aria-pressed={mod === "3d"} onClick={() => sec(mod === "3d" ? "2d" : "3d")}>
          {mod === "3d" ? t("Basit görünüme geç") : t("3D görünüme geç")}
        </button>
      </div>
      {mod === "3d" ? <Harita3B {...props} /> : <Harita2B {...props} />}
    </div>
  );
}
