"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { rota } from "@/lib/rota/api";
import { useT } from "@/lib/i18n/client";

type Kart = { card_id: string; front: string; back: string };
const NOTLAR: { not: number; ad: string }[] = [
  { not: 1, ad: "Tekrar" }, { not: 3, ad: "Zor" }, { not: 4, ad: "İyi" }, { not: 5, ad: "Kolay" },
];

/** Aralıklı tekrar oturumu: vadesi gelen kartlar sırayla gösterilir, her not SM-2 ile bir sonraki tekrarı belirler. */
export default function TekrarOturumu({ rid, gorev, bitti }: { rid: string; gorev?: string; bitti: () => void }) {
  const t = useT();
  const [kartlar, setKartlar] = useState<Kart[] | null>(null);
  const [i, setI] = useState(0);
  const [arka, setArka] = useState(false);
  const [hata, setHata] = useState("");
  const [yapilan, setYapilan] = useState(0);
  const baslik = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    (async () => {
      const r = await rota<{ cards: Kart[] }>(`/api/reviews/due?roadmap_id=${rid}`, t("Kartlar yüklenemedi."));
      if (r.ok) setKartlar(r.veri.cards); else setHata(r.hata);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rid]);

  async function notla(not: number) {
    if (!kartlar) return;
    setHata("");
    const r = await rota(`/api/reviews?roadmap_id=${rid}`, t("Not kaydedilemedi."), { body: { card_id: kartlar[i].card_id, grade: not } });
    if (!r.ok) return setHata(r.hata);
    setYapilan((n) => n + 1);
    setArka(false);
    if (i + 1 >= kartlar.length) {
      if (gorev) await rota(`/api/roadmap-tasks/${gorev}/check`, t("Görev kontrol edilemedi."), { body: {} });
      bitti();
    }
    setI((x) => x + 1);
  }

  if (!kartlar) return hata ? <p className="msg err" role="alert">{hata}</p> : <p>{t("Yükleniyor…")}</p>;
  if (i >= kartlar.length) return (
    <section className="card">
      <h2 style={{ marginTop: 0 }} ref={baslik} tabIndex={-1}>{kartlar.length ? t("Tekrar tamam!") : t("Şu an tekrar edilecek kart yok.")}</h2>
      {kartlar.length > 0 && <p role="status">{t("{n} kart tekrar edildi. Bir sonraki tekrar zamanları kartlara göre ayarlandı.", { n: yapilan })}</p>}
      <p><Link href={`/rota/${rid}`}>{t("Rotaya dön")}</Link></p>
    </section>
  );
  const k = kartlar[i];
  return (
    <section aria-labelledby="tekrar-b" className="card">
      <h2 id="tekrar-b" style={{ marginTop: 0 }}>{t("Kart {a} / {b}", { a: i + 1, b: kartlar.length })}</h2>
      <div className="kart-yuz" aria-live="polite">
        <p><strong>{k.front}</strong></p>
        {arka && <p>{k.back}</p>}
      </div>
      {!arka
        ? <button type="button" className="btn" style={{ width: "auto" }} onClick={() => setArka(true)}>{t("Cevabı göster")}</button>
        : <div className="row" role="group" aria-label={t("Ne kadar hatırladın?")}>{NOTLAR.map((n) => <button key={n.not} type="button" className="btn sec" onClick={() => notla(n.not)}>{t(n.ad)}</button>)}</div>}
      <div role="alert">{hata && <p className="msg err">{hata}</p>}</div>
    </section>
  );
}
