"use client";
import { useState } from "react";
import { ILETISIM } from "@/lib/site";
import { useLang, useT } from "@/lib/i18n/client";

<<<<<<< HEAD
export default function IletisimFormu() {
=======
export default function IletisimFormu({ gomulu = false }: { gomulu?: boolean }) {
  const Baslik = gomulu ? "h2" : "h1";
>>>>>>> ef5dd8f (Faz 17: ogrenme rotasi, giris duzeltmesi, iletisim ve aydinlatma metni)
  const t = useT();
  const { lang } = useLang();
  const [mesgul, setMesgul] = useState(false);
  const [hata, setHata] = useState("");
  const [bilgi, setBilgi] = useState("");

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    setMesgul(true); setHata(""); setBilgi("");
    try {
      const r = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/contact`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Lang": lang },
        body: JSON.stringify(Object.fromEntries(f)),
      });
      if (r.ok) { setBilgi(t("İletiniz gönderildi. Teşekkür ederiz.")); form.reset(); return; }
      const j = await r.json().catch(() => ({}));
      setHata(typeof j.detail === "string" ? j.detail : t("Lütfen alanları kontrol edin."));
    } catch {
      setHata(t("Sunucuya ulaşılamadı. Lütfen tekrar deneyin."));
    } finally { setMesgul(false); }
  }

  return (
    <div className="iletisim">
      <div className="iletisim-bas">
        <span className="iletisim-etiket">{t("Bize Ulaşın")}</span>
<<<<<<< HEAD
        <h1><span>{t("Birlikte")}</span> {t("çalışalım")}</h1>
=======
        <Baslik><span>{t("Birlikte")}</span> {t("çalışalım")}</Baslik>
>>>>>>> ef5dd8f (Faz 17: ogrenme rotasi, giris duzeltmesi, iletisim ve aydinlatma metni)
        <p>{t("Herhangi bir sorunuz veya öneriniz mi var? Bize yazın!")}</p>
      </div>
      <div className="iletisim-izgara">
        <aside className="iletisim-yan">
          <svg viewBox="0 0 320 240" aria-hidden="true" focusable="false">
            <circle cx="165" cy="115" r="105" fill="var(--surf2)" />
            <rect x="62" y="78" width="196" height="128" rx="12" fill="var(--surf)" stroke="var(--pri)" strokeWidth="4" />
            <path d="M64 86 L160 154 L256 86" fill="none" stroke="var(--pri)" strokeWidth="4" strokeLinejoin="round" />
            <path d="M188 28 h86 a12 12 0 0 1 12 12 v34 a12 12 0 0 1 -12 12 h-50 l-20 18 v-18 h-16 a12 12 0 0 1 -12 -12 v-34 a12 12 0 0 1 12 -12z" fill="var(--pri)" />
            <circle cx="208" cy="57" r="6" fill="var(--pri-t)" /><circle cx="232" cy="57" r="6" fill="var(--pri-t)" /><circle cx="256" cy="57" r="6" fill="var(--pri-t)" />
          </svg>
          <p><strong>{t("E-posta")}</strong><br /><a href={`mailto:${ILETISIM}`}>{ILETISIM}</a></p>
        </aside>
        <section className="card" aria-labelledby="mesaj-baslik">

          <h2 id="mesaj-baslik">{t("Mesaj Gönderin")}</h2>

          <h3 id="mesaj-baslik">{t("Mesaj Gönderin")}</h3>
          <p>{t("Projemizle ilgili bir konuyu görüşmek, geri bildirimde bulunmak veya iş birliği olanaklarını değerlendirmek isterseniz doğru yerdesiniz.")}</p>
          <form onSubmit={onSubmit}>
            <div className="iletisim-ikili">
              <div>

                <label htmlFor="name">{t("Ad Soyad")}</label>
                <input id="name" name="name" type="text" autoComplete="name" placeholder={t("Adınız Soyadınız")} minLength={2} maxLength={100} required />
              </div>
              <div>
                <label htmlFor="email">{t("E-posta")}</label>
                <input id="email" name="email" type="email" autoComplete="email" placeholder={t("ornek@mail.com")} maxLength={200} required />
              </div>
            </div>
            <label htmlFor="message">{t("Mesajınız")}</label>
            <textarea id="message" name="message" rows={7} placeholder={t("Mesajınızı buraya yazın")} minLength={10} maxLength={3000} required />
                <label htmlFor="iletisim-ad">{t("Ad Soyad")}</label>
                <input id="iletisim-ad" name="name" type="text" autoComplete="name" placeholder={t("Adınız Soyadınız")} minLength={2} maxLength={100} required />
              </div>
              <div>
                <label htmlFor="iletisim-eposta">{t("E-posta")}</label>
                <input id="iletisim-eposta" name="email" type="email" autoComplete="email" placeholder={t("ornek@mail.com")} maxLength={200} required />
              </div>
            </div>
            <label htmlFor="iletisim-mesaj">{t("Mesajınız")}</label>
            <textarea id="iletisim-mesaj" name="message" rows={7} placeholder={t("Mesajınızı buraya yazın")} minLength={10} maxLength={3000} required />
            <input type="text" name="website" tabIndex={-1} autoComplete="off" aria-hidden="true" className="iletisim-tuzak" />
            <p className="hint">{t("Bilgileriniz yalnızca iletinizi yanıtlamak için kullanılır.")} <a href="/aydinlatma">{t("Aydınlatma Metni")}</a></p>
            <div role="status" aria-live="polite">{bilgi && <p className="msg ok">{bilgi}</p>}</div>
            <div role="alert" aria-live="assertive">{hata && <p className="msg err">{hata}</p>}</div>
            <button className="btn iletisim-gonder" disabled={mesgul}>{mesgul ? t("Gönderiliyor…") : t("Gönder")}</button>
          </form>
        </section>
      </div>
    </div>
  );
}
