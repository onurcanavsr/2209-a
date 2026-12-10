"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch, hataMesaji } from "@/lib/api";
import { rota, type PlanOzeti } from "@/lib/rota/api";
import { useT } from "@/lib/i18n/client";

type Soru = { question: string; options: string[] };
type Sonuc = { score: number; total: number; pct: number; topic_scores: Record<string, { correct: number; total: number }>; mistake_cards: number; plan?: PlanOzeti; roadmap_completed?: boolean };

const BASLIK: Record<string, string> = { pre: "Ön test", post: "Son test", retention: "Kalıcılık testi" };

export default function OlcumEkrani({ rid, tur, gun, konuAd, bitti }: { rid: string; tur: "pre" | "post" | "retention"; gun: number; konuAd: (p: number) => string; bitti: () => void }) {
  const t = useT();
  const [quiz, setQuiz] = useState<{ id: string; questions: Soru[] } | null>(null);
  const [cevap, setCevap] = useState<(number | null)[]>([]);
  const [sonuc, setSonuc] = useState<Sonuc | null>(null);
  const [hata, setHata] = useState("");
  const [mesgul, setMesgul] = useState(false);

  useEffect(() => {
    (async () => {
      const r = await rota<{ quiz: { id: string; questions: Soru[] } }>(`/api/roadmaps/${rid}/assessments/${tur}/start`, t("Test hazırlanamadı."), { body: { offset_days: gun } });
      if (r.ok) { setQuiz(r.veri.quiz); setCevap(r.veri.quiz.questions.map(() => null)); } else setHata(r.hata);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rid, tur, gun]);

  async function bitir() {
    if (!quiz || mesgul) return;
    setMesgul(true); setHata("");
    try {
      const a = await apiFetch(`/api/quizzes/${quiz.id}/attempts`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ answers: cevap }) });
      if (!a.ok) { setHata(await hataMesaji(a, t("Cevaplar gönderilemedi."))); setMesgul(false); return; }
      const c = await rota<Sonuc>(`/api/roadmaps/${rid}/assessments/${tur}/complete`, t("Sonuç kaydedilemedi."), { body: { offset_days: gun } });
      if (c.ok) { setSonuc(c.veri); bitti(); } else setHata(c.hata);
    } catch { setHata(t("Sunucuya ulaşılamadı.")); }
    setMesgul(false);
  }

  if (sonuc) return (
    <section className="card" aria-labelledby="olcum-s">
      <h2 id="olcum-s" style={{ marginTop: 0 }}>{t(BASLIK[tur])}: %{sonuc.pct}</h2>
      <p role="status">{t("{a} / {b} doğru", { a: sonuc.score, b: sonuc.total })}</p>
      {Object.keys(sonuc.topic_scores).length > 0 && (
        <ul>{Object.entries(sonuc.topic_scores).map(([k, v]) => <li key={k}>{konuAd(Number(k))}: {v.correct}/{v.total}</li>)}</ul>
      )}
      {sonuc.mistake_cards > 0 && <p className="hint">{t("Yanlış yaptığın sorulardan {n} öğrenme kartı üretildi; tekrar kuyruğuna eklendi.", { n: sonuc.mistake_cards })}</p>}
      {sonuc.plan && <p className="msg ok">{t("Planın hazır: {n} çalışma günü.", { n: sonuc.plan.stage_count })}</p>}
      <p><Link href={`/rota/${rid}`} className="btn" style={{ display: "inline-block", width: "auto", textDecoration: "none" }}>{t("Rotama git")}</Link></p>
    </section>
  );
  if (!quiz) return hata ? <div><p className="msg err" role="alert">{hata}</p><p><Link href={`/rota/${rid}`}>{t("Rotaya dön")}</Link></p></div> : <p role="status">{t("Test hazırlanıyor, bu yarım dakika sürebilir…")}</p>;
  const cevaplanan = cevap.filter((c) => c !== null).length;
  return (
    <section aria-labelledby="olcum-b">
      <h2 id="olcum-b">{t(BASLIK[tur])}</h2>
      <p className="hint">{t("Bilmediğin soruyu boş bırakabilirsin; amaç bilgini ölçmek, not vermek değil.")}</p>
      {quiz.questions.map((q, i) => (
        <fieldset key={i} className="card rota-soru">
          <legend>{i + 1}. {q.question}</legend>
          {q.options.map((o, j) => (
            <label key={j} className="check"><input type="radio" name={`q${i}`} checked={cevap[i] === j} onChange={() => setCevap((c) => c.map((x, k) => (k === i ? j : x)))} />{o}</label>
          ))}
        </fieldset>
      ))}
      <div role="alert">{hata && <p className="msg err">{hata}</p>}</div>
      <button type="button" className="btn" style={{ width: "auto" }} disabled={mesgul} onClick={bitir}>
        {mesgul ? t("Gönderiliyor…") : t("Testi bitir ({a}/{b} cevaplandı)", { a: cevaplanan, b: quiz.questions.length })}
      </button>
    </section>
  );
}
