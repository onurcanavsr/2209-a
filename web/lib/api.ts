import { createClient } from "@/lib/supabase/client";
import { currentLang } from "@/lib/i18n/current";

export type Belge = {
  id: string;
  title: string;
  kind: "pdf" | "docx" | "pptx" | "youtube";
  status: "processing" | "ready" | "failed";
  size_bytes?: number | null;
  page_count?: number | null;
  char_count?: number | null;
  used_ocr?: boolean;
  truncated?: boolean;
  note?: string | null;
  error?: string | null;
  created_at: string;
  text_preview?: string;
  page_kinds?: ("text" | "ocr" | "image")[];   // sayfa başına: metin | OCR ile okundu | görüntü (metin okunamadı)
  images?: { page: number; st: "ok" | "empty" | "skip" }[];   // görsellerden OCR ile metin okunanlar (belge sırasıyla; metin /images/{n} ile gelir)
  pages_approx?: boolean;                          // Word: sayfa sınırları yaklaşık
  page_word_starts?: number[];   // PDF/PowerPoint: her sayfa/slayttan önceki kelime sayısı (sayfa gezintisi)
};

// Türkçe kaynak etiketler; ekranda t(DURUM[durum]) ile gösterilir
export const DURUM: Record<Belge["status"], string> = {
  processing: "İşleniyor…",
  ready: "Hazır",
  failed: "Başarısız",
};

export async function apiFetch(path: string, init: RequestInit = {}) {
  const { data: { session } } = await createClient().auth.getSession();
  if (!session) {
    window.location.href = "/giris";
    throw new Error("Oturum yok");
  }
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${session.access_token}`);
  headers.set("X-Lang", currentLang());   // API hata iletilerini, özet/cevap/test dilini ve sesi buna göre seçer
  const r = await fetch(`${process.env.NEXT_PUBLIC_API_URL}${path}`, { ...init, headers });
  // E-posta 2FA: oturum açık ama kod girilmemiş (ya da doğrulama süresi dolmuş) → doğrulama sayfası
  if (r.status === 403 && window.location.pathname !== "/dogrulama") {
    try {
      const j = await r.clone().json();
      if (j?.code === "2fa_required") window.location.href = "/dogrulama";
    } catch {}
  }
  return r;
}

export async function hataMesaji(r: Response, varsayilan: string) {
  try {
    const j = await r.json();
    if (typeof j.detail === "string") return j.detail;
  } catch {}
  return varsayilan;
}
