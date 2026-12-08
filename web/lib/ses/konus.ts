import { apiFetch } from "@/lib/api";

/** Sesli yanıt: kısa metinleri sunucuda (Edge/Azure TTS) sese çevirip çalar. Ek kurulum yok; ses MP3 olarak gelir ve
 *  her tarayıcıda <audio> ile çalınır. Yeni bir yanıt gelince öncekini keser ("en yeni kazanır"). */

const PARCA_MAX = 450;     // sunucu tek istekte en çok 500 karakter (SPEAK_MAX_CHARS) kabul eder
const PARCA_ADET = 6;      // bir yanıtta en çok bu kadar parça (≈ 2700 karakter) okunur

/** Markdown işaretlerini temizleyip cümle sınırlarında `enFazla` karakterlik parçalara böler. */
export function parcala(metin: string, enFazla = PARCA_MAX): string[] {
  const temiz = metin.replace(/[*_#`>]/g, " ").replace(/\s+/g, " ").trim();
  if (!temiz) return [];
  const cumleler = temiz.match(/[^.!?…]+[.!?…]*\s*/g) ?? [temiz];
  const out: string[] = [];
  let cur = "";
  const ekle = (c: string) => {
    if (cur && cur.length + c.length > enFazla) { out.push(cur.trim()); cur = ""; }
    cur += c;
  };
  for (const c of cumleler) {
    if (c.length <= enFazla) { ekle(c); continue; }
    if (cur.trim()) { out.push(cur.trim()); cur = ""; }
    let kalan = c;                                // tek cümle bile uzunsa sözcük sınırından kes
    while (kalan.length > enFazla) {
      const kes = kalan.lastIndexOf(" ", enFazla);
      const n = kes > enFazla / 2 ? kes : enFazla;
      out.push(kalan.slice(0, n).trim()); kalan = kalan.slice(n);
    }
    cur = kalan;
  }
  if (cur.trim()) out.push(cur.trim());
  return out.filter(Boolean);
}

let nesil = 0;
let calan: HTMLAudioElement | null = null;
let calanBitir: (() => void) | null = null;
const dinleyiciler = new Set<(konusuyor: boolean) => void>();

/** Konuşma başlayıp bitince haber verir (uyandırma dinleyicisi bu sırada susturulur: kendi sesini duymasın). */
export function konusmaDegisince(fn: (konusuyor: boolean) => void): () => void {
  dinleyiciler.add(fn);
  return () => { dinleyiciler.delete(fn); };
}
const bildir = (k: boolean) => dinleyiciler.forEach((f) => f(k));

export function konusmayiDurdur(): void {
  nesil++;
  try { calan?.pause(); } catch {}
  calanBitir?.();
  calan = null; calanBitir = null;
  bildir(false);
}

async function getir(metin: string): Promise<Blob | "kota" | null> {
  try {
    const r = await apiFetch("/api/voice/speak", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: metin }),
    });
    if (r.status === 429) return "kota";
    return r.ok ? await r.blob() : null;
  } catch { return null; }
}

function cal(blob: Blob): Promise<void> {
  return new Promise((coz) => {
    const url = URL.createObjectURL(blob);
    const a = new Audio(url);
    const bitir = () => { URL.revokeObjectURL(url); if (calan === a) { calan = null; calanBitir = null; } coz(); };
    a.onended = bitir; a.onerror = bitir;
    calan = a; calanBitir = bitir;
    a.play().catch(bitir);   // otomatik çalma engellenirse sessizce geç (metin yine ekranda/ekran okuyucuda)
  });
}

/** Metni sesli okur; okuma bitince (ya da kesilince) döner. "kota": günlük seslendirme hakkı doldu. */
export async function konus(metin: string): Promise<"ok" | "kota" | "hata"> {
  konusmayiDurdur();
  const parcalar = parcala(metin).slice(0, PARCA_ADET);
  if (!parcalar.length) return "ok";
  const benim = ++nesil;
  bildir(true);
  let sonuc: "ok" | "kota" | "hata" = "ok";
  try {
    let siradaki = getir(parcalar[0]);
    for (let i = 0; i < parcalar.length; i++) {
      const simdiki = siradaki;
      if (i + 1 < parcalar.length) siradaki = getir(parcalar[i + 1]);   // bir sonrakini önceden hazırla: parçalar arası boşluk olmasın
      const b = await simdiki;
      if (benim !== nesil) return "ok";
      if (b === "kota") { sonuc = "kota"; break; }
      if (!b) { sonuc = "hata"; break; }
      await cal(b);
      if (benim !== nesil) return "ok";
    }
  } finally {
    if (benim === nesil) bildir(false);
  }
  return sonuc;
}
