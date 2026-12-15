"use client";
import { useState } from "react";
import { rota } from "@/lib/rota/api";
import { useT } from "@/lib/i18n/client";

/** Rotayı kalıcı siler (belge silinmez). Yanlışlıkla silmeyi önlemek için satır içi onay ister. */
export default function RotaSil({ rid, silindi }: { rid: string; silindi: () => void }) {
  const t = useT();
  const [onay, setOnay] = useState(false);
  const [mesgul, setMesgul] = useState(false);
  const [hata, setHata] = useState("");

  async function sil() {
    if (mesgul) return;
    setMesgul(true); setHata("");
    const r = await rota(`/api/roadmaps/${rid}`, t("Rota silinemedi."), { method: "DELETE" });
    if (r.ok) { silindi(); return; }
    setMesgul(false); setHata(r.hata);
  }

  if (!onay) {
    return <button type="button" className="btn sec" onClick={() => setOnay(true)}>{t("Rotayı sil")}</button>;
  }
  return (
    <div className="msg warn" role="alertdialog" aria-label={t("Rotayı sil")}>
      <p style={{ margin: "0 0 10px" }}>{t("Bu rota; planı, ölçüm sonuçları ve ilerlemesiyle birlikte kalıcı olarak silinir. Belgen silinmez. Bu işlem geri alınamaz.")}</p>
      <div role="alert">{hata && <p className="msg err">{hata}</p>}</div>
      <p className="row" style={{ margin: 0 }}>
        <button type="button" className="btn danger" style={{ width: "auto", marginTop: 0 }} disabled={mesgul} onClick={sil}>{mesgul ? t("Siliniyor…") : t("Evet, rotayı sil")}</button>
        <button type="button" className="btn sec" disabled={mesgul} onClick={() => { setOnay(false); setHata(""); }}>{t("Vazgeç")}</button>
      </p>
    </div>
  );
}
