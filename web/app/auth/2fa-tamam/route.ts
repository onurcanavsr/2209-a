import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { jwtSessionId } from "@/lib/jwt";
import { CEREZ_GUN, IKI_ADIM_CEREZ } from "@/lib/ikiAdim";
import { SITE_URL } from "@/lib/site";

// Doğrulama sonrası arayüz çerezini yazar. Çerez yalnızca API "bu oturum doğrulandı" (ya da 2FA kapalı) dediyse verilir;
// sahte çerez API'ye erişim sağlamaz, yalnızca sayfa kabuğunu açar.
export async function POST() {
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();
  const { data: { session } } = await supabase.auth.getSession();
  const sid = jwtSessionId(session?.access_token);
  if (!user || !session || !sid) return NextResponse.json({ ok: false }, { status: 401 });

  let j: { enabled?: boolean; verified?: boolean };
  try {
    const r = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/auth/2fa/status`, {
      headers: { Authorization: `Bearer ${session.access_token}` }, cache: "no-store",
    });
    if (!r.ok) return NextResponse.json({ ok: false }, { status: 502 });
    j = await r.json();
  } catch {
    return NextResponse.json({ ok: false }, { status: 502 });
  }
  if (j.enabled && !j.verified) return NextResponse.json({ ok: false }, { status: 403 });

  const res = NextResponse.json({ ok: true });
  res.cookies.set(IKI_ADIM_CEREZ, sid, {
    httpOnly: true, sameSite: "lax", secure: SITE_URL.startsWith("https://"), path: "/", maxAge: CEREZ_GUN * 86400,
  });
  return res;
}
