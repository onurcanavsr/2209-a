"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useLang } from "@/lib/i18n/client";
import { ARAC_AD, ROTA_ACIK, ROTA_OLAY, type Arac } from "@/lib/rota/api";

type Durum = { done: boolean; progress: [number, number]; moved_to?: number | null; stage_done?: boolean };

/** Mevcut bölümlerin üstündeki rota görev şeridi (?rota=…&gorev=… varsa). Tamamlanma kanıtını SUNUCU sayar: şerit yalnızca "kontrol et" der. */
export default function RotaGorevSeridi() {
  const sp = useSearchParams();
  const rota = sp?.get("rota"), gorev = sp?.get("gorev");
  if (!ROTA_ACIK || !rota || !gorev) return null;
  return <Serit key={gorev} rota={rota} gorev={gorev} />;
}

function Serit({ rota, gorev }: { rota: string; gorev: string }) {
  const { t } = useLang();
  const [g, setG] = useState<{ tool: Arac; minutes: number; topic_position: number | null; status: string } | null>(null);
  const [durum, setDurum] = useState<Durum | null>(null);
  const [mesaj, setMesaj] = useState("");
  const bitti = useRef(false);

  const kontrol = useCallback(async () => {
    if (bitti.current) return;
    try {
      const r = await apiFetch(`/api/roadmap-tasks/${gorev}/check`, { method: "POST" });
      if (!r.ok) return;                       // doğrulanamayan araç (409) ya da geçici hata: sessizce geç
      const j: Durum = await r.json();
      setDurum(j);
      if (j.done) {
        bitti.current = true;
        setMesaj(j.stage_done ? t("Görev tamamlandı! Aşama bitti, karakter ilerliyor.") : t("Görev tamamlandı!"));
      }
    } catch {}
  }, [gorev, t]);

  useEffect(() => {
    (async () => {
      try {
        await apiFetch(`/api/roadmap-tasks/${gorev}/start`, { method: "POST" });
        const r = await apiFetch(`/api/roadmaps/${rota}`);
        if (r.ok) {
          const d = await r.json();
          const tk = (d.tasks as any[]).find((x) => x.id === gorev);
          if (tk) { setG(tk); if (tk.status === "done") { bitti.current = true; setMesaj(t("Görev tamamlandı!")); } }
        }
      } catch {}
      kontrol();
    })();
    const olay = () => kontrol();
    window.addEventListener(ROTA_OLAY, olay);
    const iv = window.setInterval(() => { if (document.visibilityState === "visible") kontrol(); }, 20000);
    return () => { window.removeEventListener(ROTA_OLAY, olay); window.clearInterval(iv); };
  }, [gorev, rota, kontrol, t]);

  async function tamamladim() {
    const r = await apiFetch(`/api/roadmap-tasks/${gorev}/self-complete`, { method: "POST" });
    if (r.ok) { bitti.current = true; setMesaj(t("Görev tamamlandı!")); setG((x) => x && { ...x, status: "done" }); }
    else { try { setMesaj((await r.json()).detail); } catch { setMesaj(t("Henüz tamamlanamadı.")); } }
  }

  const kendi = g && ["audio", "read", "notes"].includes(g.tool);
  return (
    <div className="rota-serit" role="region" aria-label={t("Rota görevi")}>
      <span>
        <strong>{t("Rota görevi")}:</strong> {g ? t(ARAC_AD[g.tool]) : t("Yükleniyor…")}
        {durum && !durum.done && durum.progress[1] > 1 ? ` (${durum.progress[0]}/${durum.progress[1]})` : ""}
      </span>
      <span style={{ display: "flex", gap: 8, alignItems: "center" }}>
        {kendi && !bitti.current && <button type="button" className="btn sec" onClick={tamamladim}>{t("Tamamladım")}</button>}
        <Link href={`/rota/${rota}`}>{t("Rotaya dön")}</Link>
      </span>
      <span role="status" aria-live="polite" className={mesaj ? "" : "sr-only"}>{mesaj}</span>
    </div>
  );
}
