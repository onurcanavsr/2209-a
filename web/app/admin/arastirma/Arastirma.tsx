"use client";
import { useEffect, useState } from "react";
import { apiFetch, hataMesaji } from "@/lib/api";
import { useT } from "@/lib/i18n/client";

type Ozet = Record<string, { n: number; mean: number | null; median: number | null } | number>;

export default function Arastirma() {
  const t = useT();
  const [o, setO] = useState<Ozet | null>(null);
  const [hata, setHata] = useState("");
  useEffect(() => {
    (async () => {
      const r = await apiFetch("/api/admin/research/summary");
      if (!r.ok) return setHata(await hataMesaji(r, t("Özet yüklenemedi.")));
      setO(await r.json());
    })().catch(() => setHata(t("Sunucuya ulaşılamadı.")));
  }, [t]);

  async function indir() {
    const r = await apiFetch("/api/admin/research/export.csv");
    if (!r.ok) return setHata(await hataMesaji(r, t("Dışa aktarılamadı.")));
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a"); a.href = url; a.download = "arastirma.csv"; a.click(); URL.revokeObjectURL(url);
  }

  const SATIR: [string, string][] = [["pre", "Ön test (%)"], ["post", "Son test (%)"], ["gain", "Kazanım (puan)"], ["hake_g", "Normalize kazanım"],
    ["ret7", "Kalıcılık 7. gün (%)"], ["ret30", "Kalıcılık 30. gün (%)"], ["adherence", "Plana uyum"]];
  return (
    <div>
      <h1>{t("Araştırma özeti")}</h1>
      <p className="hint">{t("Yalnızca açık rıza veren kullanıcılar, takma adlı. Kişi sayıları (n) katılımcı kaybını gösterir.")}</p>
      {hata && <p className="msg err" role="alert">{hata}</p>}
      {o && (
        <>
          <p>{t("Katılımcı sayısı: {n}", { n: o.participants as number })}</p>
          <table className="rota-tablo">
            <thead><tr><th scope="col">{t("Ölçüt")}</th><th scope="col">n</th><th scope="col">{t("Ortalama")}</th><th scope="col">{t("Medyan")}</th></tr></thead>
            <tbody>
              {SATIR.map(([k, ad]) => { const v = o[k] as { n: number; mean: number | null; median: number | null }; return (
                <tr key={k}><th scope="row">{t(ad)}</th><td>{v.n}</td><td>{v.mean ?? "—"}</td><td>{v.median ?? "—"}</td></tr>); })}
            </tbody>
          </table>
        </>
      )}
      <p><button type="button" className="btn" style={{ width: "auto" }} onClick={indir}>{t("CSV indir")}</button></p>
    </div>
  );
}
