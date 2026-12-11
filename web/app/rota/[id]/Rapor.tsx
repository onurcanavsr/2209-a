"use client";
import { useEffect, useState } from "react";
import { apiFetch, hataMesaji } from "@/lib/api";
import { useLang } from "@/lib/i18n/client";

type Rapor = { pre_pct: number | null; post_pct: number | null; gain: number | null; hake_g: number | null;
  retention: Record<string, { pct: number | null; ratio: number | null }>; topics: { position: number; title: string; mastery: number; pre_pct: number | null; post_pct: number | null }[];
  adherence: number | null; active_days: number; study_days_so_far: number; minutes_done: number; reviews: number; coverage: number | null };

const yuzde = (v: number | null) => (v === null ? "—" : `%${Math.round(v)}`);

export default function RaporGorunumu({ rotaId }: { rotaId: string }) {
  const { t } = useLang();
  const [r, setR] = useState<Rapor | null>(null);
  const [hata, setHata] = useState("");
  useEffect(() => {
    (async () => {
      try {
        const x = await apiFetch(`/api/roadmaps/${rotaId}/report`);
        if (!x.ok) return setHata(await hataMesaji(x, t("Rapor yüklenemedi.")));
        setR(await x.json());
      } catch { setHata(t("Sunucuya ulaşılamadı.")); }
    })();
  }, [rotaId, t]);
  if (hata) return <p className="msg err" role="alert">{hata}</p>;
  if (!r) return <p>{t("Yükleniyor…")}</p>;
  return (
    <section aria-labelledby="rapor-b">
      <h2 id="rapor-b">{t("Rapor")}</h2>
      <table className="rota-tablo">
        <caption className="sr-only">{t("Ölçüm sonuçları")}</caption>
        <tbody>
          <tr><th scope="row">{t("Ön test")}</th><td>{yuzde(r.pre_pct)}</td></tr>
          <tr><th scope="row">{t("Son test")}</th><td>{yuzde(r.post_pct)}</td></tr>
          <tr><th scope="row">{t("Kazanım (puan)")}</th><td>{r.gain === null ? "—" : r.gain}</td></tr>
          <tr><th scope="row">{t("Normalize kazanım")}</th><td>{r.hake_g === null ? "—" : r.hake_g}</td></tr>
          {Object.entries(r.retention).map(([d, v]) => <tr key={d}><th scope="row">{t("Kalıcılık ({n}. gün)", { n: d })}</th><td>{yuzde(v.pct)}</td></tr>)}
          <tr><th scope="row">{t("Plana uyum")}</th><td>{r.adherence === null ? "—" : yuzde(r.adherence * 100)}</td></tr>
          <tr><th scope="row">{t("Çalışılan gün")}</th><td>{r.active_days} / {r.study_days_so_far}</td></tr>
          <tr><th scope="row">{t("Tamamlanan süre (dk)")}</th><td>{r.minutes_done}</td></tr>
          <tr><th scope="row">{t("Kart tekrarı")}</th><td>{r.reviews}</td></tr>
        </tbody>
      </table>
      <h3>{t("Konu bazlı ustalık")}</h3>
      <table className="rota-tablo">
        <thead><tr><th scope="col">{t("Konu")}</th><th scope="col">{t("Ön")}</th><th scope="col">{t("Son")}</th><th scope="col">{t("Ustalık")}</th></tr></thead>
        <tbody>
          {r.topics.map((k) => (
            <tr key={k.position}>
              <th scope="row">{k.title}</th><td>{yuzde(k.pre_pct)}</td><td>{yuzde(k.post_pct)}</td>
              <td><span className="rota-isi" style={{ background: `hsl(${Math.round(k.mastery * 120)} 55% 45%)` }} aria-hidden="true" /> {yuzde(k.mastery * 100)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
