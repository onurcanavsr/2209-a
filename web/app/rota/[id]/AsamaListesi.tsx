"use client";
import type { AsamaOzet } from "@/lib/rota/api";
import { ASAMA_AD } from "@/lib/rota/gorev";
import { useT } from "@/lib/i18n/client";

const DURUM: Record<AsamaOzet["status"], string> = { open: "Açık", done: "Tamamlandı", missed: "Kaçırıldı" };

/** Haritanın erişilebilir (ekran okuyucu ve klavye) karşılığı: aynı bilgiyi sıralı listede verir. */
export default function AsamaListesi({ asamalar, secili, karakter, onSec }: { asamalar: AsamaOzet[]; secili: number; karakter: number; onSec: (n: number) => void }) {
  const t = useT();
  return (
    <nav aria-label={t("Aşamalar")}>
      <ol className="rota-asamalar">
        {asamalar.map((a) => (
          <li key={a.stage_no}>
            <button type="button" className={`rota-asama ${a.status} ${secili === a.stage_no ? "secili" : ""}`} aria-current={secili === a.stage_no ? "true" : undefined} onClick={() => onSec(a.stage_no)}>
              <span className="rota-no">{a.stage_no}</span>
              <span>{a.date} · {t(ASAMA_AD[a.kind] ?? a.kind)}</span>
              <span className="hint">{t(DURUM[a.status])} · {a.tasks_done}/{a.tasks_total}{karakter === a.stage_no ? ` · ${t("Karakterin burada")}` : ""}</span>
            </button>
          </li>
        ))}
      </ol>
    </nav>
  );
}
