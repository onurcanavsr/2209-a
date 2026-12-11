"use client";
import { useEffect, useRef, useState } from "react";
import { apiFetch, hataMesaji } from "@/lib/api";
import { useLang } from "@/lib/i18n/client";

type Soru = { question: string; options: string[] };
type Sonuc = { score: number; total: number; pct: number | null; error_cards: number; results: { index: number; chosen: number | null; correct: boolean; answer: number; explanation: string }[];
  topic_scores: Record<string, { correct: number; total: number }>; moved_to?: number | null };

/** Ön / son / kalıcılık testi: sorular sunucudan gelir (cevaplar gelmez), puanlama sunucuda yapılır. */
export default function AsamaTesti({ rotaId, tur, gun, bitti }: { rotaId: string; tur: "pre" | "post" | "retention"; gun: number; bitti: () => void }) {
  const { t } = useLang();
  const [sorular, setSorular] = useState<Soru[] | null>(null);
  const [cevap, setCevap] = useState<(number | null)[]>([]);
  const [hata, setHata] = useState("");
  const [sonuc, setSonuc] = useState<Sonuc | null>(null);
  const [mesgul, setMesgul] = useState(false);
  const baslik = useRef<HTMLHeadingElement>(null);
  const qs = tur === "retention" ? `?offset_days=${gun}` : "";

  useEffect(() => {
    let iptal = false;
    (async () => {
      try {
        const r = await apiFetch(`/api/roadmaps/${rotaId}/assessments/${tur}/start${qs}`, { method: "POST" });
        if (iptal) return;
        if (!r.ok) return setHata(await hataMesaji(r, t("Test hazırlanamadı.")));
        const j = await r.json();
        setSorular(j.questions); setCevap(j.questions.map(() => null));
      } catch { if (!iptal) setHata(t("Sunucuya ulaşılamadı.")); }
    })();
    return () => { iptal = true; };
  }, [rotaId, tur, qs, t]);

  async function gonder() {
    if (!sorular || mesgul) return;
    const bos = cevap.filter((c) => c === null).length;
    if (bos > 0 && !window.confirm(t("{n} soruyu boş bıraktınız. Yine de bitirmek istiyor musunuz?", { n: bos }))) return;
    setMesgul(true); setHata("");
    try {
      const r = await apiFetch(`/api/roadmaps/${rotaId}/assessments/${tur}/complete${qs}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ answers: cevap }) });
      if (!r.ok) setHata(await hataMesaji(r, t("Sonuç hesaplanamadı.")));
      else { setSonuc(await r.json()); setTimeout(() => baslik.current?.focus(), 50); }
    } catch { setHata(t("Sunucuya ulaşılamadı.")); }
    setMesgul(false);
  }

  const baslikAd = tur === "pre" ? t("Ön test") : tur === "post" ? t("Son test") : t("Kalıcılık testi ({n}. gün)", { n: gun });

  if (sonuc) return (
    <div className="prose">
      <h1 ref={baslik} tabIndex={-1}>{baslikAd}</h1>
      <p className="msg ok" role="status">{t("Puanın: {a} / {b} (%{p})", { a: sonuc.score, b: sonuc.total, p: Math.round(sonuc.pct ?? 0) })}</p>
      {sonuc.error_cards > 0 && <p className="hint">{t("Yanlış cevapların {n} hata kartına dönüştü; Kart tekrarında göreceksin.", { n: sonuc.error_cards })}</p>}
      <ol>
        {sonuc.results.map((x) => (
          <li key={x.index} style={{ margin: "8px 0" }}>
            <strong>{sorular?.[x.index]?.question}</strong><br />
            {x.correct ? t("Doğru.") : t("Yanlış. Doğru cevap: {c}", { c: sorular?.[x.index]?.options[x.answer] ?? "" })} <span className="hint">{x.explanation}</span>
          </li>
        ))}
      </ol>
      <button type="button" className="btn" style={{ width: "auto" }} onClick={bitti}>{t("Rotaya dön")}</button>
    </div>
  );

  return (
    <div className="prose">
      <h1>{baslikAd}</h1>
      {hata && <p className="msg err" role="alert">{hata}</p>}
      {!sorular && !hata && <p role="status">{t("Test hazırlanıyor, bu yarım dakika kadar sürebilir…")}</p>}
      {sorular?.map((s, i) => (
        <fieldset key={i} className="card" style={{ marginBottom: 14 }}>
          <legend style={{ fontWeight: 700 }}>{t("Soru {n} / {m}", { n: i + 1, m: sorular.length })}: {s.question}</legend>
          {s.options.map((o, j) => (
            <label key={j} style={{ fontWeight: 400, display: "flex", gap: 8, alignItems: "flex-start" }}>
              <input type="radio" name={`s${i}`} checked={cevap[i] === j} onChange={() => setCevap(cevap.map((c, k) => (k === i ? j : c)))} />{o}
            </label>
          ))}
        </fieldset>
      ))}
      {sorular && <button type="button" className="btn" style={{ width: "auto" }} disabled={mesgul} onClick={gonder}>{t("Testi bitir")}</button>}
    </div>
  );
}
