"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { rota } from "@/lib/rota/api";
import { ARAC_AD } from "@/lib/rota/gorev";
import { useT } from "@/lib/i18n/client";

type GorevBilgi = { id: string; tool: keyof typeof ARAC_AD; minutes: number; status: string; topic_title: string | null; roadmap_id: string; goal: Record<string, number | boolean> };
type Kontrol = { done: boolean; progress: { have: number; need: number }; stage_done: boolean; moved_to: number | null };

/** Belge ekranlarının üstünde: açık olan rota görevini ve ilerlemesini gösterir. Görevi başlatır, sunucuya
 *  "kontrol et" der (sunucu gerçek kayıtları sayar). Mevcut bölümlerde değişiklik gerekmez. */
export default function RotaGorevSeridi({ gorevId }: { gorevId: string }) {
  const t = useT();
  const [g, setG] = useState<GorevBilgi | null>(null);
  const [ilerleme, setIlerleme] = useState("");
  const [bitti, setBitti] = useState(false);
  const [hata, setHata] = useState("");
  const [asamaBitti, setAsamaBitti] = useState(false);
  const calisiyor = useRef(false);

  const kontrol = useCallback(async () => {
    if (calisiyor.current) return;
    calisiyor.current = true;
    const r = await rota<Kontrol>(`/api/roadmap-tasks/${gorevId}/check`, t("Görev kontrol edilemedi."), { body: {} });
    calisiyor.current = false;
    if (!r.ok) return setHata(r.hata);
    setHata("");
    if (r.veri.done) { setBitti(true); setAsamaBitti(r.veri.stage_done); }
    else setIlerleme(t("{a} / {b} tamamlandı", { a: r.veri.progress.have, b: r.veri.progress.need }));
  }, [gorevId, t]);

  useEffect(() => {
    (async () => {
      const r = await rota<GorevBilgi>(`/api/roadmap-tasks/${gorevId}`, t("Görev yüklenemedi."));
      if (!r.ok) return setHata(r.hata);
      setG(r.veri);
      if (r.veri.status === "done") return setBitti(true);
      await rota(`/api/roadmap-tasks/${gorevId}/start`, t("Görev başlatılamadı."), { body: {} });
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gorevId]);

  // Kullanıcı çalışırken sessizce kontrol: 20 sn'de bir ve bölümler "rota:ilerleme" olayı yayınladığında
  useEffect(() => {
    if (!g || bitti || g.tool === "audio" || g.tool === "read") return;
    const h = setInterval(() => { if (!document.hidden) void kontrol(); }, 20000);
    const ol = () => void kontrol();
    window.addEventListener("rota:ilerleme", ol);
    return () => { clearInterval(h); window.removeEventListener("rota:ilerleme", ol); };
  }, [g, bitti, kontrol]);

  async function tamamladim() {
    const r = await rota<{ done: boolean; stage_done: boolean }>(`/api/roadmap-tasks/${gorevId}/self-complete`, t("Görev tamamlanamadı."), { body: {} });
    if (r.ok) { setBitti(true); setAsamaBitti(r.veri.stage_done); setHata(""); } else setHata(r.hata);
  }

  if (!g) return hata ? <p className="msg err" role="alert">{hata}</p> : null;
  return (
    <aside className={`rota-seridi ${bitti ? "bitti" : ""}`} aria-label={t("Rota görevi")}>
      <div>
        <strong>{t("Rota görevi")}:</strong> {t(ARAC_AD[g.tool] ?? g.tool)}{g.topic_title ? ` — ${g.topic_title}` : ""} · {t("{n} dk", { n: g.minutes })}
        {ilerleme && !bitti && <span className="hint" role="status"> · {ilerleme}</span>}
        {bitti && <span role="status"> · ✓ {t("Tamamlandı")}{asamaBitti ? ` · ${t("Aşama bitti!")}` : ""}</span>}
      </div>
      <div className="row">
        {!bitti && (g.tool === "audio" || g.tool === "read")
          ? <button type="button" className="btn sec" onClick={tamamladim}>{t("Tamamladım")}</button>
          : !bitti && <button type="button" className="btn sec" onClick={() => kontrol()}>{t("Kontrol et")}</button>}
        <Link href={`/rota/${g.roadmap_id}`} className="btn sec" style={{ textDecoration: "none" }}>{t("Rotama dön")}</Link>
      </div>
      <div role="alert">{hata && <span className="msg err">{hata}</span>}</div>
    </aside>
  );
}
