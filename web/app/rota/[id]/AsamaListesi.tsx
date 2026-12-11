"use client";
import { useLang } from "@/lib/i18n/client";
import { gunYaz } from "@/lib/i18n/core";
import { ASAMA_AD, type Asama, type Konu } from "@/lib/rota/api";

const DURUM = { open: "bekliyor", done: "tamamlandı", missed: "kaçırıldı" } as const;

/** Haritanın erişilebilir eşi: sıralı liste, klavyeyle gezilir. */
export default function AsamaListesi({ asamalar, konular, secili, onSec }: { asamalar: Asama[]; konular: Konu[]; secili: number | null; onSec: (no: number) => void }) {
  const { lang, t } = useLang();
  const toplam = asamalar.filter((a) => a.kind !== "retention").length;
  const ad = (p: number) => konular.find((k) => k.position === p)?.title;
  return (
    <ol className="rota-asamalar" aria-label={t("Aşamalar")}>
      {asamalar.map((a) => {
        const konuYazi = a.topic_positions.map(ad).filter(Boolean).slice(0, 3).join(", ");
        return (
          <li key={a.id}>
            <button type="button" className="btn sec" aria-current={secili === a.stage_no ? "true" : undefined} onClick={() => onSec(a.stage_no)}
              style={{ width: "100%", textAlign: "left", marginBottom: 6 }}>
              {a.kind === "retention" ? t("Bonus aşama") : t("Aşama {n} / {m}", { n: a.stage_no, m: toplam })} – {gunYaz(lang, a.scheduled_date + "T12:00:00", { day: "numeric", month: "long" })} – {t(ASAMA_AD[a.kind])}
              {konuYazi ? ` – ${konuYazi}` : ""} – {t(DURUM[a.status])}
            </button>
          </li>
        );
      })}
    </ol>
  );
}
