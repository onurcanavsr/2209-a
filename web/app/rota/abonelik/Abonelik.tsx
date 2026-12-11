"use client";
import { useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useLang } from "@/lib/i18n/client";

/** Girişsiz, jetonla tek tıkla hatırlatmaları kapatma. Buton gerekli: e-posta tarayıcıları bağlantıyı otomatik açabilir. */
export default function Abonelik() {
  const { t } = useLang();
  const token = useSearchParams()?.get("t") ?? "";
  const [durum, setDurum] = useState<"bekle" | "ok" | "hata" | "mesgul">("bekle");

  async function kapat() {
    setDurum("mesgul");
    try {
      const r = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/reminders/unsubscribe`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }),
      });
      setDurum(r.ok ? "ok" : "hata");
    } catch { setDurum("hata"); }
  }

  return (
    <div className="prose" style={{ padding: "2rem 1rem" }}>
      <h1>{t("Hatırlatmaları kapat")}</h1>
      {durum === "ok" ? <p className="msg ok" role="status">{t("Hatırlatma e-postaları kapatıldı. Dilersen Hesabım'dan yeniden açabilirsin.")}</p> : (
        <>
          <p>{t("Öğrenme rotası hatırlatma e-postalarını almayı bırakmak ister misin?")}</p>
          {durum === "hata" && <p className="msg err" role="alert">{t("Bağlantı geçersiz ya da işlem başarısız oldu.")}</p>}
          <button type="button" className="btn" style={{ width: "auto" }} disabled={!token || durum === "mesgul"} onClick={kapat}>{t("Evet, kapat")}</button>
        </>
      )}
      <p><Link href="/hesap">{t("Hesabım")}</Link></p>
    </div>
  );
}
