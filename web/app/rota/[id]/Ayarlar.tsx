"use client";
import { useState } from "react";
import { rota, type Konu, type Rota } from "@/lib/rota/api";
import { GUN_AD } from "@/lib/rota/gorev";
import { useT } from "@/lib/i18n/client";

/** Rota değişkenlerini sonradan değiştirme: kaydedince tamamlanan aşamalar korunur, kalan plan bugünden yeniden kurulur. */
export default function Ayarlar({ rm, konular, kaydedildi }: { rm: Rota; konular: Konu[]; kaydedildi: () => void }) {
  const t = useT();
  const [sinav, setSinav] = useState(rm.exam_date);
  const [dk, setDk] = useState(rm.daily_minutes);
  const [hedef, setHedef] = useState(rm.target_score);
  const [gunler, setGunler] = useState<number[]>(rm.study_days);
  const [odak, setOdak] = useState<number[]>(konular.filter((k) => k.is_focus).map((k) => k.position));
  const [hata, setHata] = useState("");
  const [mesgul, setMesgul] = useState(false);
  const tog = (a: number[], v: number) => (a.includes(v) ? a.filter((x) => x !== v) : [...a, v].sort((x, y) => x - y));

  async function kaydet(e: React.FormEvent) {
    e.preventDefault();
    if (mesgul) return;
    if (gunler.length === 0) return setHata(t("En az bir çalışma günü seç."));
    setMesgul(true); setHata("");
    const r = await rota(`/api/roadmaps/${rm.id}`, t("Ayarlar kaydedilemedi."), {
      method: "PATCH", body: { exam_date: sinav, daily_minutes: dk, target_score: hedef, study_days: gunler, focus_topics: odak },
    });
    setMesgul(false);
    if (r.ok) kaydedildi(); else setHata(r.hata);
  }
  return (
    <form className="card" onSubmit={kaydet} aria-label={t("Rota ayarları")}>
      <h2 style={{ marginTop: 0 }}>{t("Rota ayarları")}</h2>
      <p className="hint">{t("Değişiklik kaydedilince tamamlanan aşamalar korunur; kalan plan bugünden itibaren yeniden kurulur.")}</p>
      <label htmlFor="a-sinav">{t("Sınav tarihi")}</label>
      <input id="a-sinav" type="date" value={sinav} onChange={(e) => setSinav(e.target.value)} />
      <label htmlFor="a-dk">{t("Günlük çalışma süresi: {n} dakika", { n: dk })}</label>
      <input id="a-dk" type="range" min={10} max={240} step={5} value={Math.min(dk, 240)} onChange={(e) => setDk(Number(e.target.value))} />
      <label htmlFor="a-hedef">{t("Hedef puan: {n} / 100", { n: hedef })}</label>
      <input id="a-hedef" type="range" min={40} max={100} step={5} value={hedef} onChange={(e) => setHedef(Number(e.target.value))} />
      <fieldset className="rota-alan"><legend>{t("Hangi günler çalışacaksın?")}</legend>
        <div className="rota-gunler">{GUN_AD.map((ad, i) => <label key={ad} className="rota-gun"><input type="checkbox" checked={gunler.includes(i + 1)} onChange={() => setGunler((g) => tog(g, i + 1))} />{t(ad)}</label>)}</div>
      </fieldset>
      <fieldset className="rota-alan"><legend>{t("Odaklanmak istediğin konular")}</legend>
        {konular.map((k) => <label key={k.position} className="check"><input type="checkbox" checked={odak.includes(k.position)} onChange={() => setOdak((o) => tog(o, k.position))} />{k.title}</label>)}
      </fieldset>
      <div role="alert">{hata && <p className="msg err">{hata}</p>}</div>
      <button type="submit" className="btn" style={{ width: "auto" }} disabled={mesgul}>{t("Kaydet ve planı güncelle")}</button>
    </form>
  );
}
