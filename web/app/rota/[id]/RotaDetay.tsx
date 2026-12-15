"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { rota, type AsamaAyrinti, type RotaDetayVeri } from "@/lib/rota/api";
import { GUN_AD } from "@/lib/rota/gorev";
import { useT } from "@/lib/i18n/client";
import AsamaListesi from "./AsamaListesi";
import BugunPaneli from "./BugunPaneli";
import HaritaSecici from "./HaritaSecici";
import OlcumEkrani from "./OlcumEkrani";
import Rapor from "./Rapor";
import TekrarOturumu from "./TekrarOturumu";
import Ayarlar from "./Ayarlar";
import RotaSil from "../RotaSil";

export default function RotaDetay({ id }: { id: string }) {
  const t = useT();
  const router = useRouter();
  const sp = useSearchParams();
  const olcum = sp?.get("olcum") as "pre" | "post" | "retention" | null;
  const tekrar = sp?.get("tekrar");
  const gorev = sp?.get("gorev") ?? undefined;
  const gun = Number(sp?.get("gun") ?? 0);

  const [veri, setVeri] = useState<RotaDetayVeri | null>(null);
  const [hata, setHata] = useState("");
  const [secili, setSecili] = useState<number | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  // Harita üstte, kart altta: haritadan ada seçilince kart görünür alana gelsin (tam ekranda kaydırma yapma)
  const haritadanSec = useCallback((no: number) => {
    setSecili(no);
    if (document.fullscreenElement || document.querySelector(".rota-oyun.tam")) return;
    const azalt = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    requestAnimationFrame(() => panelRef.current?.scrollIntoView({ behavior: azalt ? "auto" : "smooth", block: "nearest" }));
  }, []);
  const [asama, setAsama] = useState<AsamaAyrinti | null>(null);
  const [duyuru, setDuyuru] = useState("");
  const [raporSayac, setRaporSayac] = useState(0);
  const [ayarAcik, setAyarAcik] = useState(false);
  const ilk = useRef(true);

  const yukle = useCallback(async () => {
    const r = await rota<RotaDetayVeri>(`/api/roadmaps/${id}`, t("Rota yüklenemedi."));
    if (r.ok) { setVeri(r.veri); setHata(""); } else setHata(r.hata);
    return r.ok ? r.veri : null;
  }, [id, t]);
  useEffect(() => { void yukle(); }, [yukle]);

  // Varsayılan seçili aşama: bugünkü, yoksa ilk açık, yoksa sonuncu
  useEffect(() => {
    if (!veri || secili !== null) return;
    const s = veri.stages.find((a) => a.date === veri.today) ?? veri.stages.find((a) => a.status === "open") ?? veri.stages[veri.stages.length - 1];
    if (s) setSecili(s.stage_no);
  }, [veri, secili]);
  const yukleAsama = useCallback(async (no: number) => {
    const r = await rota<AsamaAyrinti>(`/api/roadmaps/${id}/stages/${no}`, t("Aşama yüklenemedi."));
    if (r.ok) setAsama(r.veri); else setHata(r.hata);
  }, [id, t]);
  useEffect(() => { if (secili !== null) void yukleAsama(secili); }, [secili, yukleAsama]);

  async function degisti(movedTo: number | null) {
    const eski = veri?.roadmap.character_stage ?? 0;
    const yeni = await yukle();
    if (secili !== null) await yukleAsama(secili);
    setRaporSayac((n) => n + 1);
    if (yeni && movedTo !== null && movedTo > eski) {
      setDuyuru(t("Aşama tamamlandı! Karakterin {n}. aşamaya ilerledi.", { n: movedTo }));
    }
  }
  useEffect(() => { ilk.current = false; }, []);

  const konular = veri?.topics ?? [];
  const konuAd = (p: number) => konular.find((k) => k.position === p)?.title ?? String(p);
  const asamalar = veri?.stages ?? [];
  const calisma = useMemo(() => asamalar.filter((a) => a.kind !== "retention"), [asamalar]);

  if (hata && !veri) return <div className="prose"><p className="msg err" role="alert">{hata}</p><p><Link href="/rota">← {t("Öğrenme Rotası")}</Link></p></div>;
  if (!veri) return <p>{t("Yükleniyor…")}</p>;
  const rm = veri.roadmap;
  const bekleyenOn = rm.status === "pretest";

  return (
    <div className="rota-sayfa">
      <nav aria-label={t("Konum")} className="kirinti"><Link href="/rota">{t("Öğrenme Rotası")}</Link> <span aria-hidden="true">›</span> <span aria-current="page">{rm.title}</span></nav>
      <h1>{rm.title}</h1>
      <p className="hint">
        {t("Sınav: {tarih}", { tarih: rm.exam_date })} · {t("{n} dk/gün", { n: rm.daily_minutes })} · {rm.study_days.map((d) => t(GUN_AD[d - 1])).join(", ")} · {t("Hedef: {n}", { n: rm.target_score })}
        {" · "}<Link href={`/belge/${rm.document_id}`}>{t("Belgeyi aç")}</Link>
      </p>
      <div role="status" aria-live="polite">{duyuru && <p className="msg ok">{duyuru}</p>}</div>
      <div role="alert">{hata && <p className="msg err">{hata}</p>}</div>

      {olcum ? (
        <OlcumEkrani key={olcum + gun} rid={id} tur={olcum} gun={gun} konuAd={konuAd} bitti={() => { void yukle(); setRaporSayac((n) => n + 1); }} />
      ) : tekrar ? (
        <TekrarOturumu rid={id} gorev={gorev} bitti={() => { void yukle(); setRaporSayac((n) => n + 1); }} />
      ) : bekleyenOn ? (
        <section className="card">
          <h2 style={{ marginTop: 0 }}>{t("Önce kısa bir ön test")}</h2>
          <p>{t("Planını bilgine göre kurabilmem için {n} soruluk kısa bir test çöz. Sonuçlar not için değil, planı kişiselleştirmek ve öğrenme kazanımını ölçmek içindir.", { n: rm.pretest_questions })}</p>
          <button type="button" className="btn" style={{ width: "auto" }} onClick={() => router.push(`/rota/${id}?olcum=pre`)}>{t("Ön testi başlat")}</button>
        </section>
      ) : (
        <>
          {rm.coverage !== null && rm.coverage < 1 && rm.recommended_minutes && (
            <p className="msg warn" role="status">{t("Bu süreyle hedefin yaklaşık %{k} oranında karşılanabiliyor; günlük süreyi yaklaşık {m} dakikaya çıkarmayı düşünebilirsin.", { k: Math.round(rm.coverage * 100), m: rm.recommended_minutes })}</p>
          )}
          <div className="rota-iki">
            <div>
              <HaritaSecici asamalar={asamalar} karakter={rm.character_stage} secili={secili ?? 0} onSec={haritadanSec} />
              <p className="hint">{t("{a} / {b} çalışma aşaması tamamlandı", { a: calisma.filter((a) => a.status === "done").length, b: calisma.length })}</p>
            </div>
            <div ref={panelRef}>
              {asama && <BugunPaneli rm={rm} asama={asama} konular={konular} bugun={veri.today} degisti={degisti} />}
              <p className="row">
                <button type="button" className="btn sec" onClick={() => router.push(`/rota/${id}?tekrar=1`)}>{t("Kart tekrarına başla")}</button>
                <button type="button" className="btn sec" aria-expanded={ayarAcik} onClick={() => setAyarAcik((a) => !a)}>{t("Rota ayarları")}</button>
              </p>
            </div>
          </div>
          {ayarAcik && <Ayarlar rm={rm} konular={konular} kaydedildi={async () => { setAyarAcik(false); setSecili(null); await yukle(); setRaporSayac((n) => n + 1); }} />}
          <h2>{t("Aşamalar")}</h2>
          <AsamaListesi asamalar={asamalar} secili={secili ?? 0} karakter={rm.character_stage} onSec={setSecili} />
          {veri.assessments.length > 0 && (
            <>
              <h2>{t("Ölçümler")}</h2>
              <ul>
                {veri.assessments.map((a) => (
                  <li key={`${a.kind}${a.offset_days}`}>
                    {a.kind === "pre" ? t("Ön test") : a.kind === "post" ? t("Son test") : t("Kalıcılık testi ({n}. gün)", { n: a.offset_days })} · {a.scheduled_for} ·{" "}
                    {a.completed ? `${t("Tamamlandı")} %${a.pct ?? 0}` : (
                      <Link href={`/rota/${id}?olcum=${a.kind}${a.offset_days ? `&gun=${a.offset_days}` : ""}`}>{t("Başlat")}</Link>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {!olcum && !tekrar && (
        <>
          <h2>{t("Rapor")}</h2>
          <Rapor rid={id} yenile={raporSayac} />
        </>
      )}
      {!olcum && !tekrar && <div style={{ marginTop: 32 }}><RotaSil rid={id} silindi={() => router.replace("/rota")} /></div>}
    </div>
  );
}
