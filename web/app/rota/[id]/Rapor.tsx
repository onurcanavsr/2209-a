"use client";
import { useEffect, useState } from "react";
import { rota, type Rapor as RaporVeri } from "@/lib/rota/api";
import { ARAC_AD } from "@/lib/rota/gorev";
import { useT } from "@/lib/i18n/client";

const yuzde = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `%${Math.round(v * 10) / 10}`);

export default function Rapor({ rid, yenile }: { rid: string; yenile: number }) {
  const t = useT();
  const [r, setR] = useState<RaporVeri | null>(null);
  const [hata, setHata] = useState("");
  useEffect(() => {
    (async () => {
      const x = await rota<RaporVeri>(`/api/roadmaps/${rid}/report`, t("Rapor yüklenemedi."));
      if (x.ok) setR(x.veri); else setHata(x.hata);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rid, yenile]);
  if (hata) return <p className="msg err" role="alert">{hata}</p>;
  if (!r) return <p>{t("Yükleniyor…")}</p>;
  return (
    <div>
      <div className="stats">
        <div className="stat"><b>{yuzde(r.pre?.pct)}</b><span>{t("Ön test")}</span></div>
        <div className="stat"><b>{yuzde(r.post?.pct)}</b><span>{t("Son test")}</span></div>
        <div className="stat"><b>{r.gain === null ? "—" : `${r.gain > 0 ? "+" : ""}${r.gain}`}</b><span>{t("Kazanım (puan)")}</span></div>
        <div className="stat"><b>{r.normalized_gain === null ? "—" : r.normalized_gain}</b><span>{t("Normalize kazanım")}</span></div>
        <div className="stat"><b>{r.adherence === null ? "—" : `%${Math.round(r.adherence * 100)}`}</b><span>{t("Plana uyum")}</span></div>
        <div className="stat"><b>{r.active_days}</b><span>{t("Aktif gün")}</span></div>
        <div className="stat"><b>{r.reviews}</b><span>{t("Kart tekrarı")}</span></div>
      </div>
      {r.retention.length > 0 && (
        <>
          <h3>{t("Kalıcılık ölçümleri")}</h3>
          <ul>{r.retention.map((x) => (
            <li key={x.offset_days}>{t("Sınavdan {n} gün sonra", { n: x.offset_days })} ({x.scheduled_for}): {x.pct === null ? t("henüz yapılmadı") : `${yuzde(x.pct)}${x.ratio !== null ? ` · ${t("son teste oranı {o}", { o: x.ratio })}` : ""}`}</li>
          ))}</ul>
        </>
      )}
      {r.topics.length > 0 && (
        <div className="tbl-wrap">
          <table className="tbl">
            <caption className="sr-only">{t("Konu bazında ön ve son test sonuçları")}</caption>
            <thead><tr><th scope="col">{t("Konu")}</th><th scope="col">{t("Ön test")}</th><th scope="col">{t("Son test")}</th><th scope="col">{t("Ustalık")}</th></tr></thead>
            <tbody>{r.topics.map((k) => <tr key={k.position}><td>{k.title}</td><td>{yuzde(k.pre)}</td><td>{yuzde(k.post)}</td><td>{Math.round(k.mastery * 100)}%</td></tr>)}</tbody>
          </table>
        </div>
      )}
      <p className="hint">{t("Görevlerin araçlara göre dağılımı:")} {Object.entries(r.by_tool).map(([k, v]) => `${t(ARAC_AD[k as keyof typeof ARAC_AD] ?? k)} ${v.done}/${v.total}`).join(" · ")}</p>
    </div>
  );
}
