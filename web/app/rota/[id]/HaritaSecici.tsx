"use client";
import { useEffect, useState } from "react";
import Harita2B, { type HaritaProps } from "./Harita2B";
import HaritaAdalar from "./HaritaAdalar";
import { useT } from "@/lib/i18n/client";

type Mod = "macera" | "2d";
const ANAHTAR = "rota.harita";

/** Varsayılan "macera" görünümüdür (hafif SVG; hareket azaltma tercihi CSS'te animasyonları kapatır).
 *  Kullanıcı basit görünümü seçtiyse ("2d") hatırlanır; eski "3d" kayıtları macera görünümüne denk gelir. */
export default function HaritaSecici(props: HaritaProps) {
  const t = useT();
  const [mod, setMod] = useState<Mod | null>(null);
  useEffect(() => {
    let kayitli: string | null = null;
    try { kayitli = localStorage.getItem(ANAHTAR); } catch {}
    setMod(kayitli === "2d" ? "2d" : "macera");
  }, []);
  function sec(m: Mod) { setMod(m); try { localStorage.setItem(ANAHTAR, m); } catch {} }
  if (!mod) return <div className="rota-harita-kutu" style={{ minHeight: 200 }} />;
  return (
    <div className="rota-harita-kutu">
      <div className="row rota-harita-ust">
        <button type="button" className="btn sec" aria-pressed={mod === "macera"} onClick={() => sec(mod === "macera" ? "2d" : "macera")}>
          {mod === "macera" ? t("Basit görünüme geç") : t("Macera görünümüne geç")}
        </button>
      </div>
      {mod === "macera" ? <HaritaAdalar {...props} /> : <Harita2B {...props} />}
    </div>
  );
}
