"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, hataMesaji } from "@/lib/api";
import { useLang } from "@/lib/i18n/client";
import { gunYaz } from "@/lib/i18n/core";
import type { Rota } from "@/lib/rota/api";

const DURUM: Record<Rota["status"], string> = {
  draft: "Taslak", pretest: "Ön test bekliyor", active: "Devam ediyor", completed: "Tamamlandı", archived: "Arşiv",
};

export default function RotaListesi() {
  const { lang, t } = useLang();
  const [liste, setListe] = useState<Rota[] | null>(null);
  const [hata, setHata] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const r = await apiFetch("/api/roadmaps");
        if (!r.ok) return setHata(await hataMesaji(r, t("Rotalar yüklenemedi.")));
        setListe(await r.json());
      } catch { setHata(t("Sunucuya ulaşılamadı.")); }
    })();
  }, [t]);

  return (
    <div className="prose">
      <h1>{t("Öğrenme Rotası")}</h1>
      <p className="hint">{t("Süreni ve hedefini sen seç; sistem ön teste göre plan kurar, aksarsan yeniden dengeler ve kazanımı ölçer.")}</p>
      <p><Link className="btn" style={{ display: "inline-block", width: "auto", textDecoration: "none" }} href="/rota/yeni">{t("Yeni rota")}</Link></p>
      {hata && <p className="msg err" role="alert">{hata}</p>}
      {liste === null && !hata && <p>{t("Yükleniyor…")}</p>}
      {liste?.length === 0 && <p className="card">{t("Henüz rotan yok. Çalışma Alanı'ndan bir belge seçip rota oluşturabilirsin.")}</p>}
      <ul className="rota-liste">
        {liste?.map((r) => (
          <li key={r.id} className="card">
            <h2 style={{ marginTop: 0 }}><Link href={`/rota/${r.id}`}>{r.title}</Link></h2>
            <p className="hint">
              {t(DURUM[r.status])} · {t("Sınav: {tarih}", { tarih: gunYaz(lang, r.exam_date + "T12:00:00") })} ·{" "}
              {t("{a}/{b} aşama", { a: r.stages_done ?? 0, b: r.stages_total ?? 0 })}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}
