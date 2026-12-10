"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { rota, type Konu, type PlanOzeti, type RotaDetayVeri } from "@/lib/rota/api";
import { GUN_AD } from "@/lib/rota/gorev";
import { useT } from "@/lib/i18n/client";
import RotaTercihleri from "../RotaTercihleri";

type BelgeOzet = { id: string; title: string; status: string };
const ARACLAR: { id: string; ad: string }[] = [
  { id: "summary", ad: "Özet" }, { id: "qa", ad: "Belgeye soru sor" }, { id: "cards", ad: "Öğrenme kartları" },
  { id: "quiz", ad: "Pekiştirme testi" }, { id: "audio", ad: "Sesli okuma" }, { id: "read", ad: "Metni oku" },
];
const KALICILIK = [7, 14, 21, 30];
const bugun = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };

export default function Sihirbaz() {
  const t = useT();
  const router = useRouter();
  const sp = useSearchParams();
  const [adim, setAdim] = useState(1);
  const [belgeler, setBelgeler] = useState<BelgeOzet[]>([]);
  const [belge, setBelge] = useState(sp?.get("belge") ?? "");
  // Adım 1: süre ve tempo (hepsi kullanıcı seçimi; sabit süre yok)
  const [sureTur, setSureTur] = useState<"tarih" | "gun">("gun");
  const [sinav, setSinav] = useState("");
  const [gun, setGun] = useState(7);
  const [calisma, setCalisma] = useState<number[]>([1, 2, 3, 4, 5, 6, 7]);
  const [dakika, setDakika] = useState(45);
  // Adım 2: konular ve hedef
  const [konular, setKonular] = useState<Konu[] | null>(null);
  const [konuKaynak, setKonuKaynak] = useState("");
  const [hedef, setHedef] = useState(80);
  const [seviye, setSeviye] = useState<"easy" | "medium" | "hard">("medium");
  // Adım 3: araçlar, ölçüm, hatırlatma
  const [araclar, setAraclar] = useState<string[]>(["summary", "qa", "cards", "quiz"]);
  const [onTestSoru, setOnTestSoru] = useState(10);
  const [kalici, setKalici] = useState<number[]>([7, 30]);
  const [onTestiAtla, setOnTestiAtla] = useState(false);
  // durum
  const [onizleme, setOnizleme] = useState<PlanOzeti | null>(null);
  const [hata, setHata] = useState("");
  const [yukleniyor, setYukleniyor] = useState(false);
  const [gonderiyor, setGonderiyor] = useState(false);
  const baslik = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    (async () => {
      try {
        const r = await apiFetch("/api/documents");
        if (r.ok) setBelgeler(((await r.json()) as BelgeOzet[]).filter((b) => b.status === "ready"));
      } catch {}
    })();
  }, []);
  useEffect(() => { baslik.current?.focus(); }, [adim]);

  const sureGecerli = sureTur === "gun" ? gun >= 1 && gun <= 180 : !!sinav && sinav > bugun();
  const govde = useMemo(() => ({
    ...(sureTur === "gun" ? { total_days: gun } : { exam_date: sinav }),
    study_days: calisma, daily_minutes: dakika, target_score: hedef, level: seviye, preferred_tools: araclar,
    pretest_questions: onTestSoru, retention_days: kalici,
    topics: (konular ?? [{ position: 1, title: "-" } as Konu]).map((k) => ({ title: k.title, summary: k.summary ?? "", page_from: k.page_from ?? null, page_to: k.page_to ?? null, weight: k.weight ?? null, is_focus: !!k.is_focus })),
  }), [sureTur, gun, sinav, calisma, dakika, hedef, seviye, araclar, onTestSoru, kalici, konular]);

  // Canlı önizleme: değişkenler değiştikçe (kısa bekleme ile) plan özeti
  useEffect(() => {
    if (!sureGecerli || calisma.length === 0 || araclar.length < 2) { setOnizleme(null); return; }
    const h = setTimeout(async () => {
      const r = await rota<PlanOzeti>("/api/roadmaps/preview", t("Plan önizlemesi alınamadı."), { body: govde });
      if (r.ok) { setOnizleme(r.veri); setHata(""); } else { setOnizleme(null); setHata(r.hata); }
    }, 400);
    return () => clearTimeout(h);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [govde, sureGecerli]);

  async function konulariGetir(yeniden = false) {
    if (!belge) return;
    setYukleniyor(true); setHata("");
    const r = await rota<{ topics: Konu[]; source: string }>("/api/roadmaps/topics-preview", t("Konular çıkarılamadı."), { body: { document_id: belge, regenerate: yeniden } });
    if (r.ok) { setKonular(r.veri.topics); setKonuKaynak(r.veri.source); } else setHata(r.hata);
    setYukleniyor(false);
  }

  function ileri() {
    setHata("");
    if (adim === 1) {
      if (!belge) return setHata(t("Önce bir belge seç."));
      if (!sureGecerli) return setHata(t("Geçerli bir süre ya da gelecekte bir sınav tarihi seç."));
      if (calisma.length === 0) return setHata(t("En az bir çalışma günü seç."));
      setAdim(2);
      if (!konular) void konulariGetir();
    } else if (adim === 2) {
      if (!konular || konular.length === 0) return setHata(t("En az bir konu gerekli."));
      setAdim(3);
    }
  }

  async function olustur() {
    if (gonderiyor) return;
    if (araclar.length < 2) return setHata(t("En az iki araç seç."));
    setGonderiyor(true); setHata("");
    const r = await rota<RotaDetayVeri>("/api/roadmaps", t("Rota oluşturulamadı."), { body: { ...govde, document_id: belge, skip_pretest: onTestiAtla } });
    if (r.ok) router.push(`/rota/${r.veri.roadmap.id}${onTestiAtla ? "" : "?olcum=pre"}`);
    else { setHata(r.hata); setGonderiyor(false); }
  }

  const topla = (a: number[], v: number) => (a.includes(v) ? a.filter((x) => x !== v) : [...a, v].sort((x, y) => x - y));
  const araToggle = (id: string) => setAraclar((a) => (a.includes(id) ? a.filter((x) => x !== id) : [...a, id]));
  const kaliciToggle = (d: number) => setKalici((a) => (a.includes(d) ? a.filter((x) => x !== d) : a.length >= 2 ? a : [...a, d].sort((x, y) => x - y)));
  const toplamDk = onizleme?.total_minutes ?? 0;

  return (
    <div className="prose rota-sihirbaz">
      <p className="kirinti"><Link href="/rota">{t("Öğrenme Rotası")}</Link> <span aria-hidden="true">›</span> {t("Yeni rota")}</p>
      <h1 ref={baslik} tabIndex={-1}>{t("Adım {a} / 3", { a: adim })}: {adim === 1 ? t("Süre ve tempo") : adim === 2 ? t("Konular ve hedef") : t("Araçlar ve hatırlatma")}</h1>

      {adim === 1 && (
        <div className="card">
          <label htmlFor="r-belge">{t("Belge")}</label>
          <select id="r-belge" value={belge} onChange={(e) => { setBelge(e.target.value); setKonular(null); }}>
            <option value="">{t("Bir belge seç")}</option>
            {belgeler.map((b) => <option key={b.id} value={b.id}>{b.title}</option>)}
          </select>
          {belgeler.length === 0 && <p className="hint">{t("Hazır belge yok. Önce Çalışma Alanı'ndan bir belge yükle.")}</p>}

          <fieldset className="rota-alan">
            <legend>{t("Süreyi nasıl belirleyeceksin?")}</legend>
            <label className="check"><input type="radio" name="sure" checked={sureTur === "gun"} onChange={() => setSureTur("gun")} />{t("Kaç gün çalışacağımı yazacağım")}</label>
            <label className="check"><input type="radio" name="sure" checked={sureTur === "tarih"} onChange={() => setSureTur("tarih")} />{t("Sınav tarihini seçeceğim")}</label>
          </fieldset>
          {sureTur === "gun" ? (
            <>
              <label htmlFor="r-gun">{t("Toplam gün sayısı (1-180)")}</label>
              <input id="r-gun" type="number" min={1} max={180} value={gun} onChange={(e) => setGun(Math.max(1, Math.min(180, Number(e.target.value) || 1)))} />
            </>
          ) : (
            <>
              <label htmlFor="r-sinav">{t("Sınav tarihi")}</label>
              <input id="r-sinav" type="date" min={bugun()} value={sinav} onChange={(e) => setSinav(e.target.value)} />
            </>
          )}

          <fieldset className="rota-alan">
            <legend>{t("Hangi günler çalışacaksın?")}</legend>
            <div className="rota-gunler">
              {GUN_AD.map((ad, i) => (
                <label key={ad} className="rota-gun"><input type="checkbox" checked={calisma.includes(i + 1)} onChange={() => setCalisma((c) => topla(c, i + 1))} />{t(ad)}</label>
              ))}
            </div>
          </fieldset>

          <label htmlFor="r-dk">{t("Günlük çalışma süresi: {n} dakika", { n: dakika })}</label>
          <input id="r-dk" type="range" min={10} max={240} step={5} value={dakika} onChange={(e) => setDakika(Number(e.target.value))} />
          <p className="hint">{t("Daha uzun süre için kutuya yazabilirsin (en çok 600).")} <input aria-label={t("Günlük dakika")} type="number" min={10} max={600} value={dakika} onChange={(e) => setDakika(Math.max(10, Math.min(600, Number(e.target.value) || 10)))} style={{ width: 90 }} /></p>

          {onizleme && (
            <p className="msg ok" role="status">
              {t("{n} çalışma günü, toplam yaklaşık {s} saat {d} dakika", { n: onizleme.stage_count, s: Math.floor(toplamDk / 60), d: toplamDk % 60 })}
            </p>
          )}
        </div>
      )}

      {adim === 2 && (
        <div className="card">
          {yukleniyor && <p role="status">{t("Belgeden konular çıkarılıyor, bu yarım dakika sürebilir…")}</p>}
          {konular && (
            <>
              <p className="hint">{konuKaynak === "heuristic" ? t("Konular otomatik çıkarılamadı; belge sayfa aralıklarına bölündü. Başlıkları kendin düzenleyebilirsin.") : t("Belgeden çıkarılan konular. Odaklanmak istediklerini işaretle; gereksizleri kaldır.")}</p>
              <ol className="rota-konular">
                {konular.map((k, i) => (
                  <li key={k.position}>
                    <input type="text" aria-label={t("Konu başlığı")} value={k.title} maxLength={120}
                      onChange={(e) => setKonular(konular.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} />
                    <span className="hint">{k.page_from ? t("s. {a}-{b}", { a: k.page_from, b: k.page_to ?? k.page_from }) : ""}</span>
                    <label className="rota-gun"><input type="checkbox" checked={!!k.is_focus} onChange={(e) => setKonular(konular.map((x, j) => (j === i ? { ...x, is_focus: e.target.checked } : x)))} />{t("Odaklan")}</label>
                    <button type="button" className="btn sec" disabled={konular.length <= 1} aria-label={t("Konuyu kaldır: {ad}", { ad: k.title })}
                      onClick={() => setKonular(konular.filter((_, j) => j !== i).map((x, j) => ({ ...x, position: j + 1 })))}>✕</button>
                  </li>
                ))}
              </ol>
              <button type="button" className="btn sec" disabled={yukleniyor} onClick={() => konulariGetir(true)}>{t("Konuları yeniden çıkar")}</button>
            </>
          )}
          <label htmlFor="r-hedef">{t("Hedef puan: {n} / 100", { n: hedef })}</label>
          <input id="r-hedef" type="range" min={40} max={100} step={5} value={hedef} onChange={(e) => setHedef(Number(e.target.value))} />
          <label htmlFor="r-sev">{t("Seviye")}</label>
          <select id="r-sev" value={seviye} onChange={(e) => setSeviye(e.target.value as typeof seviye)}>
            <option value="easy">{t("Kolay")}</option><option value="medium">{t("Orta")}</option><option value="hard">{t("Zor")}</option>
          </select>
          {onizleme && onizleme.coverage < 1 && (
            <p className="msg warn" role="status">
              {t("Bu süreyle hedefin yaklaşık %{k} oranında karşılanabilir. Günlük süreyi yaklaşık {m} dakikaya çıkarmayı ya da bazı konuları kaldırmayı düşün.", { k: Math.round(onizleme.coverage * 100), m: onizleme.recommended_minutes })}
            </p>
          )}
        </div>
      )}

      {adim === 3 && (
        <>
          <div className="card">
            <fieldset className="rota-alan">
              <legend>{t("Hangi araçlarla çalışmak istersin? (en az 2)")}</legend>
              {ARACLAR.map((a) => (
                <label key={a.id} className="check"><input type="checkbox" checked={araclar.includes(a.id)} onChange={() => araToggle(a.id)} />{t(a.ad)}</label>
              ))}
            </fieldset>
            <label htmlFor="r-ot">{t("Ön / son test soru sayısı: {n}", { n: onTestSoru })}</label>
            <input id="r-ot" type="range" min={5} max={15} value={onTestSoru} onChange={(e) => setOnTestSoru(Number(e.target.value))} />
            <fieldset className="rota-alan">
              <legend>{t("Sınavdan kaç gün sonra kalıcılığını ölçelim? (en çok 2 seç)")}</legend>
              <div className="rota-gunler">
                {KALICILIK.map((d) => <label key={d} className="rota-gun"><input type="checkbox" checked={kalici.includes(d)} onChange={() => kaliciToggle(d)} />{t("{n}. gün", { n: d })}</label>)}
              </div>
            </fieldset>
            <label className="check"><input type="checkbox" checked={onTestiAtla} onChange={(e) => setOnTestiAtla(e.target.checked)} />{t("Ön testi atla (tüm konuların bilgisi orta kabul edilir ve öğrenme kazanımı ölçülemez)")}</label>
          </div>
          <h2>{t("Hatırlatma ve araştırma ayarları")}</h2>
          <RotaTercihleri />
        </>
      )}

      <div role="alert">{hata && <p className="msg err">{hata}</p>}</div>
      <div className="row" style={{ marginTop: 16 }}>
        {adim > 1 && <button type="button" className="btn sec" onClick={() => setAdim(adim - 1)}>{t("Geri")}</button>}
        {adim < 3
          ? <button type="button" className="btn" style={{ width: "auto", margin: 0 }} disabled={yukleniyor} onClick={ileri}>{t("İleri")}</button>
          : <button type="button" className="btn" style={{ width: "auto", margin: 0 }} disabled={gonderiyor} onClick={olustur}>{gonderiyor ? t("Oluşturuluyor…") : t("Rotayı oluştur")}</button>}
      </div>
    </div>
  );
}
