"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch, hataMesaji } from "@/lib/api";
import { useLang } from "@/lib/i18n/client";
import { rotaIlerleme } from "@/lib/rota/api";

type Kart = { card_id: string; front: string; back: string };
const NOTLAR: { ad: string; not: number }[] = [{ ad: "Tekrar", not: 1 }, { ad: "Zor", not: 3 }, { ad: "İyi", not: 4 }, { ad: "Kolay", not: 5 }];

/** Aralıklı tekrar oturumu (SM-2): zamanı gelen kartlar; not verilince sunucu bir sonraki vadeyi hesaplar. */
export default function TekrarOturumu({ rotaId, bitti }: { rotaId: string; bitti: () => void }) {
  const { t } = useLang();
  const [kartlar, setKartlar] = useState<Kart[] | null>(null);
  const [i, setI] = useState(0);
  const [acik, setAcik] = useState(false);
  const [hata, setHata] = useState("");
  const [yapilan, setYapilan] = useState(0);
  const odak = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    (async () => {
      try {
        const r = await apiFetch(`/api/reviews/due?roadmap_id=${rotaId}`);
        if (!r.ok) return setHata(await hataMesaji(r, t("Kartlar yüklenemedi.")));
        setKartlar(await r.json());
      } catch { setHata(t("Sunucuya ulaşılamadı.")); }
    })();
  }, [rotaId, t]);
  useEffect(() => { odak.current?.focus(); }, [i, kartlar]);

  const puanla = useCallback(async (not: number) => {
    const k = kartlar?.[i];
    if (!k) return;
    setHata("");
    const r = await apiFetch("/api/reviews", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ card_id: k.card_id, grade: not }) });
    if (!r.ok) return setHata(await hataMesaji(r, t("Not kaydedilemedi.")));
    setYapilan((n) => n + 1); setAcik(false); setI((n) => n + 1); rotaIlerleme();
  }, [kartlar, i, t]);

  const k = kartlar?.[i];
  return (
    <div className="prose">
      <h1>{t("Kart tekrarı")}</h1>
      {hata && <p className="msg err" role="alert">{hata}</p>}
      {kartlar === null && !hata && <p>{t("Yükleniyor…")}</p>}
      {kartlar && !k && (
        <div className="card">
          <p role="status">{kartlar.length === 0 ? t("Şu an tekrar edilecek kart yok.") : t("Oturum tamam: {n} kart tekrar edildi.", { n: yapilan })}</p>
          <button type="button" className="btn" style={{ width: "auto" }} onClick={bitti}>{t("Rotaya dön")}</button>
        </div>
      )}
      {k && (
        <div className="card">
          <p className="hint">{t("Kart {n} / {m}", { n: i + 1, m: kartlar!.length })}</p>
          <p ref={odak} tabIndex={-1} style={{ fontSize: "1.2rem", fontWeight: 700 }}>{k.front}</p>
          {!acik ? <button type="button" className="btn" style={{ width: "auto" }} onClick={() => setAcik(true)}>{t("Cevabı göster")}</button> : (
            <>
              <p role="status" style={{ whiteSpace: "pre-wrap" }}>{k.back}</p>
              <p style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {NOTLAR.map((n) => <button key={n.not} type="button" className="btn sec" onClick={() => puanla(n.not)}>{t(n.ad)}</button>)}
              </p>
            </>
          )}
        </div>
      )}
    </div>
  );
}
