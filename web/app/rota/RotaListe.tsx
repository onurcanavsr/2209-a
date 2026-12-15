"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { rota } from "@/lib/rota/api";
import { useT } from "@/lib/i18n/client";
import RotaSil from "./RotaSil";

type Satir = {
  id: string; title: string; status: "pretest" | "active" | "completed" | "archived"; document_id: string;
  start_date: string; exam_date: string; daily_minutes: number; character_stage: number; stages_done: number; stages_total: number;
};
const DURUM_AD: Record<Satir["status"], string> = {
  pretest: "Ön test bekliyor", active: "Devam ediyor", completed: "Tamamlandı", archived: "Arşivde",
};

export default function RotaListe() {
  const t = useT();
  const [liste, setListe] = useState<Satir[] | null>(null);
  const [hata, setHata] = useState("");
  useEffect(() => {
    (async () => {
      const r = await rota<Satir[]>("/api/roadmaps", t("Rotalar yüklenemedi."));
      if (r.ok) setListe(r.veri); else setHata(r.hata);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (hata) return <p className="msg err" role="alert">{hata}</p>;
  if (!liste) return <p>{t("Yükleniyor…")}</p>;
  return (
    <>
      {liste.length === 0 && <p className="card">{t("Henüz bir rotan yok. Bir belge yükleyip kendi sürene ve hedefine göre rota oluştur.")}</p>}
      <ul className="rota-liste">
        {liste.map((r) => (
          <li key={r.id} className="card">
            <h2 style={{ margin: 0 }}><Link href={`/rota/${r.id}`}>{r.title}</Link></h2>
            <p className="hint">
              {t(DURUM_AD[r.status])} · {t("Sınav: {tarih}", { tarih: r.exam_date })} · {t("{n} dk/gün", { n: r.daily_minutes })}
            </p>
            <div className="pbar" role="progressbar" aria-valuemin={0} aria-valuemax={r.stages_total} aria-valuenow={r.stages_done}
              aria-label={t("Tamamlanan aşama")}><span style={{ width: `${r.stages_total ? (100 * r.stages_done) / r.stages_total : 0}%` }} /></div>
            <p className="hint">{t("{a} / {b} aşama tamamlandı", { a: r.stages_done, b: r.stages_total })}</p>
            <RotaSil rid={r.id} silindi={() => setListe((l) => (l ?? []).filter((x) => x.id !== r.id))} />
          </li>
        ))}
      </ul>
      <p><Link href="/rota/yeni" className="btn" style={{ display: "inline-block", width: "auto", textDecoration: "none" }}>{t("Yeni rota oluştur")}</Link></p>
    </>
  );
}
