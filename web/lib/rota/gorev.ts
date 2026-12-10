import type { Arac, Gorev } from "./api";

/** Görev aracı → mevcut belge bölümü (BelgeDetay'daki ?b= değerleri). `review` belge bölümüne değil rota sayfasına gider. */
export const ARAC_BOLUM: Record<Exclude<Arac, "review" | "assessment">, string> = {
  summary: "ozet", qa: "soru", cards: "kartlar", audio: "dinle", quiz: "test", read: "metin",
};

/** Türkçe kaynak etiketler; ekranda t(ARAC_AD[tool]) ile gösterilir. */
export const ARAC_AD: Record<Arac, string> = {
  summary: "Özet", qa: "Belgeye soru sor", cards: "Öğrenme kartları", review: "Kart tekrarı",
  audio: "Sesli okuma", quiz: "Pekiştirme testi", read: "Metni oku", assessment: "Değerlendirme testi",
};

export function gorevBaglantisi(docId: string, rotaId: string, g: Pick<Gorev, "id" | "tool" | "params" | "topic_position">): string {
  if (g.tool === "review") return `/rota/${rotaId}?tekrar=1&gorev=${g.id}`;
  if (g.tool === "assessment") return `/rota/${rotaId}?olcum=${String((g.params as { kind?: string }).kind ?? "post")}&gorev=${g.id}`
    + (((g.params as { offset?: number }).offset ?? 0) ? `&gun=${(g.params as { offset?: number }).offset}` : "");
  const q = new URLSearchParams({ b: ARAC_BOLUM[g.tool], rota: rotaId, gorev: g.id });
  if (g.tool === "summary" && typeof g.params.level === "string") q.set("seviye", g.params.level);
  if (g.topic_position != null) q.set("konu", String(g.topic_position));
  return `/belge/${docId}?${q.toString()}`;
}

/** Aşama türü → kısa Türkçe etiket (t() ile gösterilir). */
export const ASAMA_AD: Record<string, string> = {
  pretest: "Ön test", learn: "Öğrenme", review: "Tekrar", mixed: "Karışık tekrar", mock: "Deneme",
  posttest: "Son test", retention: "Kalıcılık testi",
};

export const GUN_AD = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"];   // ISO 1-7
