"use client";
import { useEffect, useRef, useState } from "react";
import { useLang } from "@/lib/i18n/client";
import { yolNoktalari, yolSvg } from "@/lib/rota/yol";
import type { Asama } from "@/lib/rota/api";

/** 2B yol haritası (SVG). Süs katmanıdır: aynı bilgi AsamaListesi'nde erişilebilir biçimde de bulunur. */
export default function Harita2B({ asamalar, karakter, secili, onSec }: {
  asamalar: Asama[]; karakter: number; secili: number | null; onSec: (no: number) => void;
}) {
  const { t } = useLang();
  const { noktalar, H } = yolNoktalari(asamalar.length, 640, 5);
  const onceki = useRef(karakter);
  const [duyuru, setDuyuru] = useState("");
  useEffect(() => {
    if (karakter > onceki.current) setDuyuru(t("Karakter {n}. aşamaya ilerledi.", { n: karakter }));
    onceki.current = karakter;
  }, [karakter, t]);

  const idx = Math.max(0, asamalar.findIndex((a) => a.stage_no === karakter));
  const kPos = karakter > 0 ? noktalar[idx] : { x: noktalar[0].x - 28, y: noktalar[0].y };
  const renk = (a: Asama) => a.status === "done" ? "var(--ok)" : a.status === "missed" ? "var(--mut)" : a.kind === "retention" ? "var(--surf2)" : "var(--pri)";

  return (
    <div className="rota-harita">
      <svg viewBox={`0 0 640 ${H}`} role="img" aria-label={t("Öğrenme yolu haritası")} aria-hidden="true" style={{ width: "100%", height: "auto", maxHeight: 420 }}>
        <path d={yolSvg(noktalar)} fill="none" stroke="var(--bd)" strokeWidth="6" strokeLinecap="round" />
        {asamalar.map((a, i) => (
          <g key={a.id} transform={`translate(${noktalar[i].x},${noktalar[i].y})`}>
            <circle r={secili === a.stage_no ? 20 : 16} fill={renk(a)} stroke={secili === a.stage_no ? "var(--txt)" : "var(--bd)"} strokeWidth="3"
              strokeDasharray={a.kind === "retention" ? "4 3" : undefined} style={{ cursor: "pointer" }} onClick={() => onSec(a.stage_no)} />
            <text textAnchor="middle" dy="5" fontSize="13" fontWeight="700" fill={a.status === "open" && a.kind !== "retention" ? "var(--pri-t)" : "var(--txt)"} pointerEvents="none">{a.stage_no}</text>
          </g>
        ))}
        <g transform={`translate(${kPos.x},${kPos.y - 30})`} style={{ transition: "transform .8s ease" }}>
          <circle r="7" cy="-8" fill="var(--txt)" /><rect x="-7" y="0" width="14" height="14" rx="5" fill="var(--txt)" />
        </g>
      </svg>
      <p className="sr-only" role="status" aria-live="polite">{duyuru}</p>
    </div>
  );
}
