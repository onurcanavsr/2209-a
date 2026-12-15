import "./globals.css";
import Link from "next/link";
import { cookies } from "next/headers";
import { jwtSessionId } from "@/lib/jwt";
import { IKI_ADIM_ACIK, IKI_ADIM_CEREZ } from "@/lib/ikiAdim";
import Araclar from "./components/Araclar";
import Kabuk from "./components/Kabuk";
import { createClient } from "@/lib/supabase/server";
import { SITE_ADI, SITE_ACIKLAMA, SITE_URL } from "@/lib/site";
import { LangProvider } from "@/lib/i18n/client";
import { getLang } from "@/lib/i18n/server";
import { makeT } from "@/lib/i18n/core";

export const metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: `${SITE_ADI} – ${SITE_ACIKLAMA}`, template: `%s · ${SITE_ADI}` },
  description: SITE_ACIKLAMA,
  openGraph: { title: SITE_ADI, description: SITE_ACIKLAMA, images: ["/og.png"] },
};

const ONCEDEN_UYGULA = `try{var t=localStorage.getItem("tema"),b=localStorage.getItem("boyut"),r=document.documentElement;if(t&&t!=="auto")r.setAttribute("data-theme",t);if(b)r.style.setProperty("--fs",b+"px")}catch(e){}`;

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();
  const admin = user?.app_metadata?.role === "admin";
  // E-posta kodu girilmeden uygulama çerçevesi (menü, araçlar, sesli komut) gösterilmez
  let kodBekliyor = false;
  if (user && IKI_ADIM_ACIK) {
    const { data: { session } } = await supabase.auth.getSession();
    const sid = jwtSessionId(session?.access_token);
    kodBekliyor = !sid || (await cookies()).get(IKI_ADIM_CEREZ)?.value !== sid;
  }
  const lang = await getLang();
  const t = makeT(lang);

  return (
    <html lang={lang} suppressHydrationWarning>
      <head>
        <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&display=swap" />
        <script dangerouslySetInnerHTML={{ __html: ONCEDEN_UYGULA }} />
      </head>
      <body>
        <LangProvider lang={lang}>
        <a className="skip" href="#icerik">{t("Ana içeriğe geç")}</a>
        {user && !kodBekliyor ? (
          <Kabuk admin={admin} eposta={user.email ?? ""}>{children}</Kabuk>
        ) : (
          <>
            <header className="ust ust-sade">
              <Link href="/" className="brand"><img src="/logo-amblem.png" alt="" className="brand-img" width={63} height={52} />{SITE_ADI}</Link>
              <div className="tools"><Link href="/iletisim">{t("İletişim")}</Link><Araclar /></div>
            </header>
            <main id="icerik" className="sade">{children}</main>
            <footer>
              <Link href="/iletisim">{t("İletişim")}</Link> · <Link href="/aydinlatma">{t("Aydınlatma Metni")}</Link> · <Link href="/kullanim-sartlari">{t("Kullanım Şartları")}</Link>
            </footer>
          </>
        )}
        </LangProvider>
      </body>
    </html>
  );
}
