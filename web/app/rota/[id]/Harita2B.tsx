"use client";
import { sinirlar, yolNoktalari } from "@/lib/rota/yol";
import type { AsamaOzet } from "@/lib/rota/api";

export type HaritaProps = {
  asamalar: AsamaOzet[];
  karakter: number;          // karakterin durduğu aşama no (0 = başlangıç)
  secili: number;            // seçili aşama no
  onSec: (no: number) => void;
};

const OL = 38, KENAR = 30;

/** Hafif yedek harita (SVG). 3D açılamıyorsa ya da kullanıcı istemezse gösterilir; erişilebilir bilgi AsamaListesi'ndedir. */
export default function Harita2B({ asamalar, karakter, secili, onSec }: HaritaProps) {
  const p = yolNoktalari(asamalar.length);
  const s = sinirlar(p);
  const w = s.genislik * OL + KENAR * 2, h = s.derinlik * OL + KENAR * 2;
  const xy = (i: number) => ({ x: (p[i].x - s.minX) * OL + KENAR, y: (p[i].z - s.minZ) * OL + KENAR });
  const kIdx = Math.min(Math.max(karakter - 1, 0), Math.max(0, p.length - 1));
  const yol = p.map((_, i) => `${i ? "L" : "M"}${xy(i).x.toFixed(1)} ${xy(i).y.toFixed(1)}`).join(" ");
  const renk = (a: AsamaOzet) => a.status === "done" ? "var(--ok)" : a.status === "missed" ? "var(--err)" : a.kind === "retention" ? "var(--mut)" : "var(--pri)";
  return (
    <svg className="rota-harita-svg" viewBox={`0 0 ${w} ${h}`} aria-hidden="true" focusable="false" style={{ width: "100%", maxHeight: 420 }}>
      <path d={yol} fill="none" stroke="var(--bd)" strokeWidth={6} strokeLinecap="round" strokeLinejoin="round" />
      {asamalar.map((a, i) => {
        const { x, y } = xy(i);
        return (
          <g key={a.stage_no} onClick={() => onSec(a.stage_no)} style={{ cursor: "pointer" }}>
            {secili === a.stage_no && <circle cx={x} cy={y} r={17} fill="none" stroke="var(--txt)" strokeWidth={2.5} />}
            <circle cx={x} cy={y} r={13} fill={renk(a)} opacity={a.status === "open" ? 0.85 : 1} />
            <text x={x} y={y + 4} textAnchor="middle" fontSize={11} fontWeight={700} fill="var(--pri-t)">{a.stage_no}</text>
          </g>
        );
      })}
      {p.length > 0 && (() => {
        const { x, y } = xy(kIdx);
        return (
          <g transform={`translate(${x} ${y - 24})`} style={{ transition: "transform .6s ease" }}>
            <circle r={7} cy={-8} fill="var(--txt)" /><path d="M-7 8 L0 -2 L7 8 Z" fill="var(--txt)" /><circle r={9} cy={-8} fill="none" stroke="var(--bg)" strokeWidth={1.5} />
          </g>
        );
      })()}
    </svg>
  );
}
