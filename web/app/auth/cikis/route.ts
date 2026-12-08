import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { SITE_URL } from "@/lib/site";
import { IKI_ADIM_CEREZ } from "@/lib/ikiAdim";

export async function POST() {
  const supabase = await createClient();
  await supabase.auth.signOut();
  const res = NextResponse.redirect(`${SITE_URL}/giris`, { status: 303 });
  res.cookies.delete(IKI_ADIM_CEREZ);
  return res;
}
