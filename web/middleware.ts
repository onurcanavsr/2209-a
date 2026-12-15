import { createServerClient, type CookieOptions } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import { jwtSessionId } from "@/lib/jwt";
import { DOGRULAMA_YOLU, IKI_ADIM_CEREZ, dogrulamaGerekli } from "@/lib/ikiAdim";

// Girişsiz erişime açık sayfalar ("/" tanıtım sayfasıdır; girişli kullanıcıya Çalışma Alanı gösterilir)
const PUBLIC = ["/giris", "/kayit", "/parola-sifirla", "/aydinlatma", "/kullanim-sartlari", "/iletisim", "/auth/callback", "/rota/abonelik"];

export async function middleware(req: NextRequest) {
  let res = NextResponse.next({ request: req });
  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    {
      cookies: {
        getAll: () => req.cookies.getAll(),
        setAll: (list: { name: string; value: string; options: CookieOptions }[]) => {
          list.forEach(({ name, value }) => req.cookies.set(name, value));
          res = NextResponse.next({ request: req });
          list.forEach(({ name, value, options }) => res.cookies.set(name, value, options));
        },
      },
    }
  );

  // getUser() belirteci Supabase'e doğrulatır (getSession'a güvenilmez)
  const { data: { user } } = await supabase.auth.getUser();
  const path = req.nextUrl.pathname;
  const isPublic = path === "/" || PUBLIC.some((p) => path === p || path.startsWith(p + "/"));

  // E-posta 2FA: giriş yapmış ama kodu girmemiş oturum yalnızca doğrulama sayfasına gidebilir (gerçek kapı API'dedir)
  if (user) {
    const { data: { session } } = await supabase.auth.getSession();   // jeton yukarıda getUser ile doğrulandı
    const sid = jwtSessionId(session?.access_token);
    const dogrulandi = !!sid && req.cookies.get(IKI_ADIM_CEREZ)?.value === sid;
    if (dogrulamaGerekli(path, true, dogrulandi)) {
      const url = req.nextUrl.clone();
      url.pathname = DOGRULAMA_YOLU;
      url.search = "";
      return NextResponse.redirect(url);
    }
  }

  if (!user && !isPublic) {
    const url = req.nextUrl.clone();
    url.pathname = "/giris";
    return NextResponse.redirect(url);
  }
  if (user && (path === "/giris" || path === "/kayit")) {
    const url = req.nextUrl.clone();
    url.pathname = "/";
    return NextResponse.redirect(url);
  }
  if (path.startsWith("/admin") && user?.app_metadata?.role !== "admin") {
    const url = req.nextUrl.clone();
    url.pathname = "/";
    return NextResponse.redirect(url);
  }
  return res;
}

export const config = {
  // Görseller, simgeler ve metin dosyaları (logo, favicon...) giriş gerektirmez; yoksa çıkışsız ziyaretçide girişe yönlenip bozuk görünür
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:png|jpg|jpeg|gif|svg|webp|ico|txt|xml)$).*)"],
};
