"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { apiFetch, hataMesaji } from "@/lib/api";
import { useLang } from "@/lib/i18n/client";
import { gunYaz } from "@/lib/i18n/core";
import { ARAC_AD, SECILEBILIR_ARACLAR, ASAMA_AD, gorevBaglantisi, type Detay, type Gorev, type Uygunluk } from "@/lib/rota/api";
import Harita2B from "./Harita2B";
import AsamaListesi from "./AsamaListesi";
import AsamaTesti from "./AsamaTesti";
import TekrarOturumu from "./TekrarOturumu";
import RaporGorunumu from "./Rapor";

type Bugun = { date: string; stage: { stage_no: number; kind: string; planned_minutes: number } | null; tasks: Gorev[];
  next_stage: { stage_no: number; scheduled_date: string } | null; missed_tasks: number; due_cards: number; character_stage: number };

export default function RotaDetay({ id }: { id: string }) {
  const { lang, t } = useLang();
  const router = useRouter();
  const sp = useSearchParams();
  const olcum = sp?.get("olcum") as "pre" | "post" | "retention" | null;
  const gun = Number(sp?.get("gun") ?? 0);
  const tekrar = sp?.get("tekrar") === "1";

  const [d, setD] = useState<Detay | null>(null);
  const [bugun, setBugun] = useState<Bugun | null>(null);
  const [secili, setSecili] = useState<number | null>(null);
  const [seciliGorev, setSeciliGorev] = useState<Gorev[] | null>(null);
  const [hata, setHata] = useState("");
  const [bilgi, setBilgi] = useState("");
  const [uyg, setUyg] = useState<Uygunluk | null>(null);
  const [ayar, setAyar] = useState(false);

  const yukle = useCallback(async () => {
    try {
      const [a, b] = await Promise.all([apiFetch(`/api/roadmaps/${id}`), apiFetch(`/api/roadmaps/${id}/today`)]);
      if (a.status === 404) return setHata(t("Rota bulunamadı."));
      if (!a.ok) return setHata(await hataMesaji(a, t("Rota yüklenemedi.")));
      setD(await a.json());
      if (b.ok) setBugun(await b.json());
    } catch { setHata(t("Sunucuya ulaşılamadı.")); }
  }, [id, t]);
  useEffect(() => { yukle(); }, [yukle, olcum, tekrar]);

  const asamaSec = useCallback(async (no: number) => {
    setSecili(no); setSeciliGorev(null);
    const r = await apiFetch(`/api/roadmaps/${id}/stages/${no}`);
    if (r.ok) setSeciliGorev((await r.json()).tasks);
  }, [id]);

  const geri = () => { router.push(`/rota/${id}`); };

  if (hata) return <p className="msg err" role="alert">{hata}</p>;
  if (!d) return <p>{t("Yükleniyor…")}</p>;
  if (olcum) return <AsamaTesti rotaId={id} tur={olcum} gun={gun} bitti={geri} />;
  if (tekrar) return <TekrarOturumu rotaId={id} bitti={geri} />;

  const rm = d.roadmap;
  const belge = rm.document_id;
  const aktif = rm.status === "active";
  const acikKalici = d.assessments.find((a) => a.kind === "retention" && !a.completed_at && a.scheduled_for <= d.today);
  const postAcik = aktif && d.assessments.find((a) => a.kind === "post" && !a.completed_at);

  async function kaydet(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const araclar = SECILEBILIR_ARACLAR.filter((a) => f.get(`arac-${a}`));
    setHata(""); setBilgi("");
    const r = await apiFetch(`/api/roadmaps/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
      exam_date: f.get("sinav"), daily_minutes: Number(f.get("dk")), target_score: Number(f.get("hedef")), level: f.get("seviye"), preferred_tools: araclar }) });
    if (!r.ok) return setHata(await hataMesaji(r, t("Ayarlar kaydedilemedi.")));
    const j = await r.json();
    setUyg(j.feasibility); setBilgi(t("Plan bugünden itibaren yeniden hesaplandı; tamamlanan aşamalar korundu.")); setAyar(false); yukle();
  }

  async function sil() {
    if (!window.confirm(t("Bu rota silinsin mi? Kartların ve testlerin belgede kalır."))) return;
    const r = await apiFetch(`/api/roadmaps/${id}`, { method: "DELETE" });
    if (r.ok) router.push("/rota"); else setHata(await hataMesaji(r, t("Rota silinemedi.")));
  }

  const gorevSatiri = (g: Gorev) => (
    <li key={g.id} className="rota-gorev" data-durum={g.status}>
      <span>
        <strong>{t(ARAC_AD[g.tool])}</strong>
        {g.topic_position ? ` – ${d.topics.find((k) => k.position === g.topic_position)?.title ?? ""}` : ""}
        <span className="hint"> · {t("{n} dk", { n: g.minutes })}{!g.required ? ` · ${t("isteğe bağlı")}` : ""}{g.moved_from_stage ? ` · ${t("{n}. aşamadan kaydırıldı", { n: g.moved_from_stage })}` : ""}</span>
      </span>
      {g.status === "done" ? <span className="badge ready">{t("Tamamlandı")}</span>
        : g.status === "skipped" ? <span className="hint">{t("Atlandı")}</span>
        : <Link className="btn sec" href={gorevBaglantisi(g, id, belge)}>{t("Başla")}</Link>}
    </li>
  );

  return (
    <div className="rota-sayfa">
      <h1>{rm.title}</h1>
      <p className="hint">
        {t("Sınav: {tarih}", { tarih: gunYaz(lang, rm.exam_date + "T12:00:00") })} · {t("{dk} dk/gün", { dk: rm.daily_minutes })} · {t("Hedef {n}/100", { n: rm.target_score })}
        {rm.coverage !== null && rm.coverage < 0.999 ? ` · ${t("Tahmini kapsama %{n}", { n: Math.round(rm.coverage * 100) })}` : ""}
      </p>
      {bilgi && <p className="msg ok" role="status">{bilgi}</p>}
      {uyg && uyg.coverage < 0.999 && (
        <p className="msg warn" role="status">{t("Hedefe ulaşmak için günde yaklaşık {oneri} dk gerekir; {dk} dk ile tahmini kapsama %{kap}. Günlük süreyi artırabilir ya da sınav tarihini uzatabilirsin; istersen böyle devam et.",
          { oneri: uyg.recommended_minutes, dk: uyg.daily_minutes, kap: Math.round(uyg.coverage * 100) })}</p>
      )}

      {(rm.status === "draft" || rm.status === "pretest") && (
        <div className="card">
          <p>{t("Planın hazırlanması için önce kısa bir ön test çöz ya da testi atla.")}</p>
          <p style={{ display: "flex", gap: 10 }}>
            <Link className="btn" style={{ width: "auto", margin: 0, textDecoration: "none" }} href={`/rota/${id}?olcum=pre`}>{t("Ön testi çöz")}</Link>
            <button type="button" className="btn sec" onClick={async () => { const r = await apiFetch(`/api/roadmaps/${id}/activate`, { method: "POST" }); if (r.ok) yukle(); else setHata(await hataMesaji(r, t("Rota başlatılamadı."))); }}>{t("Ön testi atla")}</button>
          </p>
        </div>
      )}

      {d.stages.length > 0 && (
        <>
          <Harita2B asamalar={d.stages} karakter={rm.character_stage} secili={secili} onSec={asamaSec} />
          <div className="rota-yan">
            <section className="card" aria-labelledby="bugun-b">
              <h2 id="bugun-b" style={{ marginTop: 0 }}>{t("Bugün")}</h2>
              {bugun?.missed_tasks ? <p className="msg warn">{t("{n} görevin kaçırıldı; planın senin için yeniden dengelendi.", { n: bugun.missed_tasks })}</p> : null}
              {bugun?.stage ? (
                <>
                  <p className="hint">{t("Aşama {n}", { n: bugun.stage.stage_no })} – {t(ASAMA_AD[bugun.stage.kind as keyof typeof ASAMA_AD])} – {t("{n} dk", { n: bugun.stage.planned_minutes })}</p>
                  <ul className="rota-gorevler">{bugun.tasks.map(gorevSatiri)}</ul>
                </>
              ) : <p>{bugun?.next_stage ? t("Bugün planlı görev yok. Sonraki aşama: {tarih}", { tarih: gunYaz(lang, bugun.next_stage.scheduled_date + "T12:00:00", { day: "numeric", month: "long" }) }) : t("Bugün planlı görev yok.")}</p>}
              {aktif && (bugun?.due_cards ?? 0) > 0 && <p><Link className="btn sec" href={`/rota/${id}?tekrar=1`}>{t("{n} kart tekrar bekliyor", { n: bugun!.due_cards })}</Link></p>}
              {acikKalici && <p><Link className="btn" style={{ width: "auto", textDecoration: "none", display: "inline-block" }} href={`/rota/${id}?olcum=retention&gun=${acikKalici.offset_days}`}>{t("Kalıcılık testini çöz ({n}. gün)", { n: acikKalici.offset_days })}</Link></p>}
              {postAcik && bugun?.stage?.kind === "posttest" && <p><Link className="btn" style={{ width: "auto", textDecoration: "none", display: "inline-block" }} href={`/rota/${id}?olcum=post`}>{t("Son testi çöz")}</Link></p>}
            </section>
            {secili !== null && (
              <section className="card" aria-labelledby="asama-b" aria-live="polite">
                <h2 id="asama-b" style={{ marginTop: 0 }}>{t("Aşama {n}", { n: secili })}</h2>
                {seciliGorev === null ? <p>{t("Yükleniyor…")}</p> : <ul className="rota-gorevler">{seciliGorev.map(gorevSatiri)}</ul>}
              </section>
            )}
          </div>
          <h2>{t("Aşamalar")}</h2>
          <AsamaListesi asamalar={d.stages} konular={d.topics} secili={secili} onSec={asamaSec} />
        </>
      )}

      {rm.status !== "draft" && rm.status !== "pretest" && <RaporGorunumu rotaId={id} />}

      <h2>{t("Rota ayarları")}</h2>
      {!ayar ? <p style={{ display: "flex", gap: 10 }}>
        {rm.status !== "completed" && <button type="button" className="btn sec" onClick={() => setAyar(true)}>{t("Ayarları değiştir")}</button>}
        <button type="button" className="btn sec" onClick={sil}>{t("Rotayı sil")}</button>
      </p> : (
        <form className="card" onSubmit={kaydet}>
          <label htmlFor="a-sinav">{t("Sınav tarihi")}</label>
          <input id="a-sinav" name="sinav" type="date" defaultValue={rm.exam_date} />
          <label htmlFor="a-dk">{t("Günlük süre (dakika)")}</label>
          <input id="a-dk" name="dk" type="number" min={10} max={600} step={5} defaultValue={rm.daily_minutes} style={{ width: 120 }} />
          <label htmlFor="a-hedef">{t("Hedef puan")}</label>
          <input id="a-hedef" name="hedef" type="number" min={40} max={100} step={5} defaultValue={rm.target_score} style={{ width: 120 }} />
          <label htmlFor="a-sev">{t("Seviye")}</label>
          <select id="a-sev" name="seviye" defaultValue={rm.level}><option value="easy">{t("Temel")}</option><option value="medium">{t("Orta")}</option><option value="hard">{t("İleri düzey")}</option></select>
          <fieldset style={{ border: 0, padding: 0, margin: "14px 0 0" }}>
            <legend style={{ fontWeight: 700 }}>{t("Araçlar")}</legend>
            {SECILEBILIR_ARACLAR.map((a) => (
              <label key={a} style={{ display: "inline-flex", gap: 6, fontWeight: 400, margin: "6px 14px 0 0", alignItems: "center" }}>
                <input type="checkbox" name={`arac-${a}`} defaultChecked={rm.preferred_tools.includes(a)} />{t(ARAC_AD[a])}
              </label>
            ))}
          </fieldset>
          <p style={{ display: "flex", gap: 10, marginTop: 16 }}>
            <button className="btn" style={{ width: "auto", margin: 0 }} type="submit">{t("Kaydet ve yeniden planla")}</button>
            <button className="btn sec" type="button" onClick={() => setAyar(false)}>{t("Vazgeç")}</button>
          </p>
        </form>
      )}
    </div>
  );
}
