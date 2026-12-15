"use client";
import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { SITE_ADI } from "@/lib/site";
import { useT } from "@/lib/i18n/client";

type Yanit = { detail?: string; retry_after?: number; remaining?: number; expired?: boolean; email?: string; resend_after?: number };

/** Parola doğru girildikten sonra e-postaya gelen 6 haneli kod burada doğrulanır. Kod girilene dek oturum API'ye erişemez. */
export default function DogrulamaFormu() {
  const t = useT();
  const [email, setEmail] = useState("");
  const [kod, setKod] = useState("");
  const [hata, setHata] = useState("");
  const [bilgi, setBilgi] = useState("");
  const [yukleniyor, setYukleniyor] = useState(true);   // ilk durum sorgusu
  const [mesgul, setMesgul] = useState(false);
  const [bekle, setBekle] = useState(0);                // yeniden gönderme için kalan saniye
  const basladi = useRef(false);
  const kilit = useRef(false);                          // çift tıklamada ikinci istek gitmesin
<<<<<<< HEAD
=======
  const onaylandi = useRef(false);                      // kod kabul edildi (kod tek kullanımlıktır, tekrar gönderilmez)
>>>>>>> ef5dd8f (Faz 17: ogrenme rotasi, giris duzeltmesi, iletisim ve aydinlatma metni)
  const girdi = useRef<HTMLInputElement>(null);

  async function tamamla() {
    const r = await fetch("/auth/2fa-tamam", { method: "POST" });
    if (!r.ok) {
      setHata(t("Doğrulama tamamlanamadı. Lütfen sayfayı yenileyip tekrar deneyin."));
      setYukleniyor(false); setMesgul(false); kilit.current = false;
      return;
    }
    // Tam sayfa yükleme: istemci önbelleğinde kalmış "doğrulamaya yönlendir" yanıtları kullanılmaz
    window.location.replace("/");
  }

  async function gonder(otomatik = false) {
    setMesgul(true); setHata(""); setBilgi("");
    try {
      const r = await apiFetch("/api/auth/2fa/send", { method: "POST" });
      const j: Yanit & { sent?: boolean; verified?: boolean } = await r.json().catch(() => ({}));
      if (r.ok && j.verified) return tamamla();
      if (r.ok) {
        if (j.email) setEmail(j.email);
        setBekle(j.resend_after ?? 60);
        setBilgi(t("Doğrulama kodu e-posta adresinize gönderildi."));
        girdi.current?.focus();
      } else if (r.status === 429) {
        setBekle(j.retry_after ?? 60);
        if (otomatik) setBilgi(t("Doğrulama kodu e-posta adresinize gönderildi.")); else setHata(j.detail ?? t("Çok fazla kod istediniz. Bir süre sonra yeniden deneyin."));
      } else setHata(j.detail ?? t("Doğrulama e-postası gönderilemedi. Lütfen biraz sonra tekrar deneyin."));
    } catch {
      setHata(t("Sunucuya ulaşılamadı. Lütfen tekrar deneyin."));
    } finally { setMesgul(false); }
  }

  // Açılışta: zaten doğrulanmışsa (ya da 2FA kapalıysa) içeri al; değilse kodu e-postayla gönder
  useEffect(() => {
    if (basladi.current) return;
    basladi.current = true;
    (async () => {
      try {
        const r = await apiFetch("/api/auth/2fa/status");
        if (!r.ok) { setHata(t("Doğrulama durumu alınamadı. Lütfen tekrar giriş yapın.")); return; }
        const j: { enabled: boolean; verified: boolean; email: string } = await r.json();
        if (!j.enabled || j.verified) return tamamla();
        setEmail(j.email);
        setYukleniyor(false);
        await gonder(true);
      } catch {
        setHata(t("Sunucuya ulaşılamadı. Lütfen tekrar deneyin."));
      } finally { setYukleniyor(false); }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (bekle <= 0) return;
    const id = setInterval(() => setBekle((n) => Math.max(n - 1, 0)), 1000);
    return () => clearInterval(id);
  }, [bekle > 0]);   // eslint-disable-line react-hooks/exhaustive-deps

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (kilit.current) return;
    kilit.current = true;
    setMesgul(true); setHata(""); setBilgi("");
    let basarili = false;
    try {
      if (onaylandi.current) { basarili = true; await tamamla(); return; }
      const r = await apiFetch("/api/auth/2fa/verify", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: kod }),
      });

      if (r.ok) { basarili = true; await tamamla(); return; }
      if (r.ok) { onaylandi.current = true; basarili = true; await tamamla(); return; }
      const j: Yanit = await r.json().catch(() => ({}));
      setHata(j.remaining !== undefined ? `${j.detail ?? t("Kod hatalı.")} ${t("Kalan deneme: {n}", { n: j.remaining })}` : j.detail ?? t("Kod doğrulanamadı."));
      if (j.expired) setBekle(0);
      setKod("");
      girdi.current?.focus();
    } catch {
      basarili = false;
      setHata(t("Sunucuya ulaşılamadı. Lütfen tekrar deneyin."));
    } finally {
      // Başarılıysa sayfa değişene kadar düğme kapalı kalır
      if (!basarili) { kilit.current = false; setMesgul(false); }
    }
  }

  return (
    <div className="card login">
      <img src="/logo-amblem.png" alt={SITE_ADI} className="login-logo" width={120} height={99} />
      <h1>{t("E-posta doğrulaması")}</h1>
      <p>{email ? t("Giriş yapmak için {email} adresine gönderilen 6 haneli kodu girin.", { email }) : t("Giriş yapmak için e-postanıza gönderilen 6 haneli kodu girin.")}</p>
      <form onSubmit={onSubmit}>
      <label htmlFor="kod">{t("Doğrulama kodu")}</label>
      <input id="kod" ref={girdi} name="kod" value={kod} onChange={(e) => setKod(e.target.value.replace(/[^0-9 -]/g, ""))}
        inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 -]*" maxLength={7} required autoFocus
        disabled={yukleniyor} aria-describedby="kod-ipucu" />
      <p id="kod-ipucu" className="hint">{t("Kod 10 dakika geçerlidir. E-posta gelmediyse gereksiz (spam) klasörüne bakın.")}</p>
      <div role="status" aria-live="polite">{bilgi && <p className="msg ok">{bilgi}</p>}</div>
      <div role="alert" aria-live="assertive">{hata && <p className="msg err">{hata}</p>}</div>
      <button className="btn" disabled={mesgul || yukleniyor || kod.replace(/\D/g, "").length !== 6}>
        {mesgul ? t("Doğrulanıyor…") : t("Doğrula ve giriş yap")}
      </button>
      </form>
      <p className="links">
        <button type="button" className="linkbtn" onClick={() => gonder()} disabled={mesgul || yukleniyor || bekle > 0}>
          {bekle > 0 ? t("Yeniden gönder ({n} sn)", { n: bekle }) : t("Kodu yeniden gönder")}
        </button>
      </p>
      <form action="/auth/cikis" method="post"><button type="submit" className="btn sec">{t("Vazgeç ve çıkış yap")}</button></form>
    </div>
  );
}
