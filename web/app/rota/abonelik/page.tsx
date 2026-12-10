"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useT } from "@/lib/i18n/client";
import { currentLang } from "@/lib/i18n/current";

function Icerik() {
  const t = useT();
  const token = useSearchParams()?.get("t") ?? "";
  const [durum, setDurum] = useState<"bekle" | "calisiyor" | "tamam" | "hata">("bekle");

  async function kapat() {
    setDurum("calisiyor");
    try {   // girişsiz çağrı: e-postadaki bağlantıdan gelen kullanıcı oturum açmamış olabilir
      const r = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/reminders/unsubscribe`, {
        method: "POST", headers: { "Content-Type": "application/json", "X-Lang": currentLang() }, body: JSON.stringify({ token }),
      });
      setDurum(r.ok ? "tamam" : "hata");
    } catch { setDurum("hata"); }
  }
  return (
    <div className="prose">
      <h1>{t("Hatırlatmaları kapat")}</h1>
      <div className="card">
        {durum === "tamam" ? (
          <p className="msg ok" role="status">{t("Hatırlatma e-postaları kapatıldı. İstediğin zaman Öğrenme Rotası sayfasından yeniden açabilirsin.")}</p>
        ) : (
          <>
            <p>{t("Öğrenme rotası hatırlatma e-postalarını almayı bırakmak istiyor musun?")}</p>
            <button type="button" className="btn" style={{ width: "auto" }} disabled={!token || durum === "calisiyor"} onClick={kapat}>{t("Hatırlatmaları kapat")}</button>
            <div role="alert">{durum === "hata" && <p className="msg err">{t("Bağlantı geçersiz ya da süresi dolmuş olabilir. Giriş yapıp Öğrenme Rotası sayfasından kapatabilirsin.")}</p>}</div>
          </>
        )}
        <p className="links"><Link href="/rota">{t("Öğrenme Rotası")}</Link></p>
      </div>
    </div>
  );
}

export default function Abonelik() {
  return <Suspense fallback={null}><Icerik /></Suspense>;
}
