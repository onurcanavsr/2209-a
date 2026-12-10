"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { rota, type AsamaAyrinti, type Gorev, type Konu, type Rota } from "@/lib/rota/api";
import { ARAC_AD, ASAMA_AD, gorevBaglantisi } from "@/lib/rota/gorev";
import { useT } from "@/lib/i18n/client";

type Kontrol = { done: boolean; progress: { have: number; need: number; self?: boolean }; stage_done: boolean; moved_to: number | null };

export default function BugunPaneli({ rm, asama, konular, bugun, degisti }: {
  rm: Rota; asama: AsamaAyrinti; konular: Konu[]; bugun: string; degisti: (movedTo: number | null) => void;
}) {
  const t = useT();
  const router = useRouter();
  const [ilerleme, setIlerleme] = useState<Record<string, string>>({});
  const [hata, setHata] = useState("");
  const [mesgul, setMesgul] = useState("");
  const konuAd = (p: number | null) => konular.find((k) => k.position === p)?.title ?? "";
  const gelecek = asama.date > bugun;

  async function basla(g: Gorev) {
    setHata(""); setMesgul(g.id);
    const r = await rota(`/api/roadmap-tasks/${g.id}/start`, t("Görev başlatılamadı."), { body: {} });
    setMesgul("");
    if (!r.ok) return setHata(r.hata);
    router.push(gorevBaglantisi(rm.document_id, rm.id, g));
  }
  async function kontrol(g: Gorev) {
    setHata(""); setMesgul(g.id);
    const r = await rota<Kontrol>(`/api/roadmap-tasks/${g.id}/check`, t("Görev kontrol edilemedi."), { body: {} });
    setMesgul("");
    if (!r.ok) return setHata(r.hata);
    if (r.veri.done) degisti(r.veri.stage_done ? r.veri.moved_to : null);
    else setIlerleme((m) => ({ ...m, [g.id]: t("{a} / {b} tamamlandı", { a: r.veri.progress.have, b: r.veri.progress.need }) }));
  }
  async function tamamladim(g: Gorev) {
    setHata(""); setMesgul(g.id);
    const r = await rota<{ done: boolean; stage_done: boolean; moved_to: number | null }>(`/api/roadmap-tasks/${g.id}/self-complete`, t("Görev tamamlanamadı."), { body: {} });
    setMesgul("");
    if (!r.ok) return setHata(r.hata);
    degisti(r.veri.stage_done ? r.veri.moved_to : null);
  }

  const toplam = asama.tasks.reduce((a, g) => a + g.minutes, 0);
  return (
    <section aria-labelledby="bugun-b" className="card rota-bugun">
      <h2 id="bugun-b" style={{ marginTop: 0 }}>
        {t("Aşama {n}", { n: asama.stage_no })} · {t(ASAMA_AD[asama.kind] ?? asama.kind)}
      </h2>
      <p className="hint">{asama.date}{asama.date === bugun ? ` (${t("bugün")})` : ""} · {t("{n} dk", { n: toplam })}{gelecek ? ` · ${t("Sırası henüz gelmedi; istersen önceden çalışabilirsin.")}` : ""}</p>
      <ul className="rota-gorevler">
        {asama.tasks.map((g) => {
          const link = g.tool === "assessment" || g.tool === "review";
          return (
            <li key={g.id} className={`rota-gorev ${g.status}`}>
              <div>
                <strong>{t(ARAC_AD[g.tool] ?? g.tool)}</strong>
                {g.topic_position ? <span> — {konuAd(g.topic_position)}</span> : null}
                <span className="hint"> · {t("{n} dk", { n: g.minutes })}{g.required ? "" : ` · ${t("isteğe bağlı")}`}</span>
                {g.moved_from_stage ? <span className="rozet"> {t("{n}. aşamadan taşındı", { n: g.moved_from_stage })}</span> : null}
                {ilerleme[g.id] && <span className="hint" role="status"> · {ilerleme[g.id]}</span>}
              </div>
              <div className="row">
                {g.status === "done" ? <span className="badge ready">{t("Tamamlandı")}</span> : (
                  <>
                    <button type="button" className="btn sec" disabled={mesgul === g.id} onClick={() => basla(g)}>{link ? t("Aç") : t("Başla")}</button>
                    {(g.tool === "audio" || g.tool === "read")
                      ? <button type="button" className="btn sec" disabled={mesgul === g.id || !g.started_at} onClick={() => tamamladim(g)}>{t("Tamamladım")}</button>
                      : g.tool !== "assessment" && <button type="button" className="btn sec" disabled={mesgul === g.id} onClick={() => kontrol(g)}>{t("Kontrol et")}</button>}
                  </>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      <div role="alert">{hata && <p className="msg err">{hata}</p>}</div>
    </section>
  );
}
