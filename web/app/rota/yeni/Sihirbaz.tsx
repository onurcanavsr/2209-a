"use client";
import { useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { apiFetch, hataMesaji, type Belge } from "@/lib/api";
import { useLang } from "@/lib/i18n/client";
import { GUN_AD, SECILEBILIR_ARACLAR, ARAC_AD, type Konu, type Uygunluk } from "@/lib/rota/api";

const bugun = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const ekle = (iso: string, gun: number) => { const d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + gun); return d.toISOString().slice(0, 10); };

export default function Sihirbaz() {
  const { lang, t } = useLang();
  const router = useRouter();
  const sp = useSearchParams();
  const [belgeler, setBelgeler] = useState<Belge[]>([]);
  const [belge, setBelge] = useState(sp?.get("belge") ?? "");
  const [adim, setAdim] = useState(1);
  const [hata, setHata] = useState("");
  const [mesgul, setMesgul] = useState(false);

  // adım 1
  const [sinav, setSinav] = useState(ekle(bugun(), 9));
  const [gunler, setGunler] = useState<number[]>([1, 2, 3, 4, 5, 6, 7]);
  const [dakika, setDakika] = useState(45);
  // adım 2
  const [konular, setKonular] = useState<Konu[] | null>(null);
  const [hedef, setHedef] = useState(70);
  const [seviye, setSeviye] = useState<"easy" | "medium" | "hard">("medium");
  // adım 3
  const [araclar, setAraclar] = useState<string[]>(["summary", "qa", "cards", "quiz"]);
  const [onTest, setOnTest] = useState(15);
  const [kalici, setKalici] = useState<number[]>([7, 30]);
  const [hatirlat, setHatirlat] = useState<"off" | "missed" | "daily">("missed");
  const [saat, setSaat] = useState(19);
  const [haftalik, setHaftalik] = useState(3);
  const [onay, setOnay] = useState(false);
  // sonuç
  const [sonuc, setSonuc] = useState<{ id: string; uyg: Uygunluk } | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const r = await apiFetch("/api/documents");
        if (r.ok) setBelgeler((await r.json()).filter((b: Belge) => b.status === "ready"));
      } catch {}
    })();
  }, []);

  const gunSayisi = useMemo(() => {
    let n = 0; const b = bugun();
    for (let d = b; d < sinav; d = ekle(d, 1)) if (gunler.includes(((new Date(d + "T12:00:00").getDay() + 6) % 7) + 1)) n++;
    return n;
  }, [sinav, gunler]);
  const toplamDk = gunSayisi * dakika;

  const sinavGecerli = sinav > bugun() && sinav <= ekle(bugun(), 180);
  const toggle = <T,>(l: T[], v: T, set: (x: T[]) => void) => set(l.includes(v) ? l.filter((x) => x !== v) : [...l, v].sort() as T[]);

  async function konulariCikar() {
    setHata(""); setMesgul(true);
    try {
      const r = await apiFetch("/api/roadmaps/topics-preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ document_id: belge }) });
      if (!r.ok) setHata(await hataMesaji(r, t("Konular çıkarılamadı.")));
      else setKonular(((await r.json()).topics as Konu[]).map((k) => ({ ...k, is_focus: false })));
    } catch { setHata(t("Sunucuya ulaşılamadı.")); }
    setMesgul(false);
  }

  async function ileri() {
    setHata("");
    if (adim === 1) {
      if (!belge) return setHata(t("Önce bir belge seçin."));
      if (!sinavGecerli) return setHata(t("Sınav tarihi bugünden sonra ve en çok 180 gün içinde olmalı."));
      if (!gunler.length) return setHata(t("En az bir çalışma günü seçin."));
      if (dakika < 10 || dakika > 600) return setHata(t("Günlük süre 10-600 dakika olmalı."));
      setAdim(2);
      if (!konular) await konulariCikar();
    } else if (adim === 2) {
      if (!konular?.length) return setHata(t("Konu listesi boş."));
      setAdim(3);
    } else if (adim === 3) {
      if (araclar.length < 2) return setHata(t("En az iki araç seçin."));
      await olustur();
    }
  }

  async function olustur() {
    setMesgul(true);
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
      await apiFetch("/api/study-prefs", { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ timezone: tz, lang, reminder_mode: hatirlat, reminder_hour: saat, max_reminders_per_week: haftalik, research_consent: onay }) });
      const r = await apiFetch("/api/roadmaps", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
        document_id: belge, exam_date: sinav, study_days: gunler, daily_minutes: dakika, target_score: hedef, level: seviye,
        preferred_tools: araclar, pretest_questions: onTest, retention_days: kalici,
        topics: konular!.map((k) => ({ title: k.title, summary: k.summary, page_from: k.page_from, page_to: k.page_to, weight: k.weight, is_focus: !!k.is_focus, prereq_positions: k.prereq_positions })) }) });
      if (!r.ok) setHata(await hataMesaji(r, t("Rota oluşturulamadı.")));
      else { const j = await r.json(); setSonuc({ id: j.roadmap.id, uyg: j.feasibility }); }
    } catch { setHata(t("Sunucuya ulaşılamadı.")); }
    setMesgul(false);
  }

  async function atla() {
    if (!sonuc) return;
    setMesgul(true);
    const r = await apiFetch(`/api/roadmaps/${sonuc.id}/activate`, { method: "POST" });
    if (r.ok) router.push(`/rota/${sonuc.id}`); else { setHata(await hataMesaji(r, t("Rota başlatılamadı."))); setMesgul(false); }
  }

  if (sonuc) {
    const u = sonuc.uyg, yetmiyor = u.coverage < 0.999;
    return (
      <div className="prose">
        <h1>{t("Rota hazır")}</h1>
        <div className="card">
          <p>{t("Toplam {gun} çalışma günü × {dk} dk = {toplam} dk.", { gun: u.study_days, dk: u.daily_minutes, toplam: u.study_days * u.daily_minutes })}</p>
          {yetmiyor ? (
            <p className="msg warn" role="status">
              {t("Hedefe ulaşmak için günde yaklaşık {oneri} dk gerekir; {dk} dk ile tahmini kapsama %{kap}. Günlük süreyi artırabilir ya da sınav tarihini uzatabilirsin; istersen böyle devam et.",
                { oneri: u.recommended_minutes, dk: u.daily_minutes, kap: Math.round(u.coverage * 100) })}
            </p>
          ) : <p className="msg ok" role="status">{t("Süre yeterli görünüyor: tüm konular planlanabilir.")}</p>}
        </div>
        {hata && <p className="msg err" role="alert">{hata}</p>}
        <p style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 20 }}>
          <button type="button" className="btn" style={{ width: "auto", margin: 0 }} onClick={() => router.push(`/rota/${sonuc.id}?olcum=pre`)}>{t("Ön testi çöz")}</button>
          <button type="button" className="btn sec" disabled={mesgul} onClick={atla}>{t("Ön testi atla")}</button>
        </p>
        <p className="hint">{t("Ön testi atlarsan tüm konular orta düzey sayılır ve rapora ön test olmadan girer.")}</p>
      </div>
    );
  }

  return (
    <div className="prose">
      <h1>{t("Yeni öğrenme rotası")}</h1>
      <p className="hint" aria-live="polite">{t("Adım {a} / 3", { a: adim })}</p>
      {hata && <p className="msg err" role="alert">{hata}</p>}

      {adim === 1 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>{t("Süre ve tempo")}</h2>
          <label htmlFor="r-belge">{t("Belge")}</label>
          <select id="r-belge" value={belge} onChange={(e) => { setBelge(e.target.value); setKonular(null); }}>
            <option value="">{t("Belge seçin")}</option>
            {belgeler.map((b) => <option key={b.id} value={b.id}>{b.title}</option>)}
          </select>
          <label htmlFor="r-sinav">{t("Sınav tarihi")}</label>
          <input id="r-sinav" type="date" min={ekle(bugun(), 1)} max={ekle(bugun(), 180)} value={sinav} onChange={(e) => setSinav(e.target.value)} />
          <fieldset style={{ border: 0, padding: 0, margin: "14px 0 0" }}>
            <legend style={{ fontWeight: 700 }}>{t("Çalışma günleri")}</legend>
            {GUN_AD.map((g, i) => (
              <label key={g} style={{ display: "inline-flex", gap: 6, fontWeight: 400, margin: "6px 14px 0 0", alignItems: "center" }}>
                <input type="checkbox" checked={gunler.includes(i + 1)} onChange={() => toggle(gunler, i + 1, setGunler)} />{t(g)}
              </label>
            ))}
          </fieldset>
          <label htmlFor="r-dk">{t("Günlük süre (dakika)")}</label>
          <input id="r-dk" type="number" min={10} max={600} step={5} value={dakika} onChange={(e) => setDakika(Number(e.target.value))} style={{ width: 120 }} />
          <p className="hint" aria-live="polite">{t("Toplam ≈ {gun} çalışma günü × {dk} dk = {toplam} dk", { gun: gunSayisi, dk: dakika, toplam: toplamDk })}</p>
        </div>
      )}

      {adim === 2 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>{t("Konular ve hedef")}</h2>
          {mesgul && <p role="status">{t("Konular belgeden çıkarılıyor…")}</p>}
          {!mesgul && !konular && <p><button type="button" className="btn sec" onClick={konulariCikar}>{t("Konuları tekrar çıkar")}</button></p>}
          {konular && (
            <fieldset style={{ border: 0, padding: 0 }}>
              <legend className="hint">{t("Odak konuları işaretle (planda öncelik kazanır).")}</legend>
              <ul style={{ listStyle: "none", padding: 0 }}>
                {konular.map((k, i) => (
                  <li key={k.position} style={{ margin: "8px 0" }}>
                    <label style={{ fontWeight: 400, margin: 0, display: "flex", gap: 8, alignItems: "flex-start" }}>
                      <input type="checkbox" checked={!!k.is_focus} onChange={() => setKonular(konular.map((x, j) => (j === i ? { ...x, is_focus: !x.is_focus } : x)))} />
                      <span><strong>{k.title}</strong>
                        {k.page_from ? <span className="hint"> · {k.page_to && k.page_to !== k.page_from ? t("s. {a}–{b}", { a: k.page_from, b: k.page_to }) : t("s. {a}", { a: k.page_from })}</span> : null}
                        {k.summary && <span className="hint" style={{ display: "block" }}>{k.summary}</span>}</span>
                    </label>
                  </li>
                ))}
              </ul>
            </fieldset>
          )}
          <label htmlFor="r-hedef">{t("Hedef puan: {n}/100", { n: hedef })}</label>
          <input id="r-hedef" type="range" min={40} max={100} step={5} value={hedef} onChange={(e) => setHedef(Number(e.target.value))} />
          <label htmlFor="r-seviye">{t("Seviye")}</label>
          <select id="r-seviye" value={seviye} onChange={(e) => setSeviye(e.target.value as any)}>
            <option value="easy">{t("Temel")}</option><option value="medium">{t("Orta")}</option><option value="hard">{t("İleri düzey")}</option>
          </select>
        </div>
      )}

      {adim === 3 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>{t("Araçlar ve hatırlatma")}</h2>
          <fieldset style={{ border: 0, padding: 0 }}>
            <legend style={{ fontWeight: 700 }}>{t("Tercih ettiğin araçlar (en az 2)")}</legend>
            {SECILEBILIR_ARACLAR.map((a) => (
              <label key={a} style={{ display: "inline-flex", gap: 6, fontWeight: 400, margin: "6px 14px 0 0", alignItems: "center" }}>
                <input type="checkbox" checked={araclar.includes(a)} onChange={() => toggle(araclar, a, setAraclar)} />{t(ARAC_AD[a])}
              </label>
            ))}
          </fieldset>
          <label htmlFor="r-on">{t("Ön test soru sayısı")}</label>
          <input id="r-on" type="number" min={10} max={30} value={onTest} onChange={(e) => setOnTest(Number(e.target.value))} style={{ width: 100 }} />
          <fieldset style={{ border: 0, padding: 0, margin: "14px 0 0" }}>
            <legend style={{ fontWeight: 700 }}>{t("Sınavdan sonra kalıcılık ölçümü")}</legend>
            {[7, 30].map((d) => (
              <label key={d} style={{ display: "inline-flex", gap: 6, fontWeight: 400, margin: "6px 14px 0 0", alignItems: "center" }}>
                <input type="checkbox" checked={kalici.includes(d)} onChange={() => toggle(kalici, d, setKalici)} />{t("{n}. gün", { n: d })}
              </label>
            ))}
          </fieldset>
          <label htmlFor="r-hat">{t("E-posta hatırlatması")}</label>
          <select id="r-hat" value={hatirlat} onChange={(e) => setHatirlat(e.target.value as any)}>
            <option value="off">{t("Kapalı")}</option><option value="missed">{t("Yalnızca aksarsam")}</option><option value="daily">{t("Her çalışma günü")}</option>
          </select>
          {hatirlat !== "off" && (
            <>
              <label htmlFor="r-saat">{t("Saat")}</label>
              <select id="r-saat" value={saat} onChange={(e) => setSaat(Number(e.target.value))}>
                {Array.from({ length: 17 }, (_, i) => i + 6).map((h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}
              </select>
              <label htmlFor="r-haf">{t("Haftada en çok")}</label>
              <select id="r-haf" value={haftalik} onChange={(e) => setHaftalik(Number(e.target.value))}>
                {[1, 2, 3, 4, 5, 6, 7].map((n) => <option key={n} value={n}>{t("{n} e-posta", { n })}</option>)}
              </select>
            </>
          )}
          <label style={{ fontWeight: 400, display: "flex", gap: 8, alignItems: "flex-start", marginTop: 18 }}>
            <input type="checkbox" checked={onay} onChange={(e) => setOnay(e.target.checked)} />
            <span>{t("Ölçüm sonuçlarımın, kimliğim gizlenerek (takma adlı) araştırmada kullanılmasına gönüllü olarak izin veriyorum. İstediğim zaman Hesabım'dan geri çekebilirim.")}</span>
          </label>
        </div>
      )}

      <p style={{ display: "flex", gap: 10, marginTop: 20 }}>
        {adim > 1 && <button type="button" className="btn sec" onClick={() => setAdim(adim - 1)}>{t("Geri")}</button>}
        <button type="button" className="btn" style={{ width: "auto", margin: 0 }} disabled={mesgul} onClick={ileri}>{adim === 3 ? t("Rotayı oluştur") : t("İleri")}</button>
      </p>
    </div>
  );
}
