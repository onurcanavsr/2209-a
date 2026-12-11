// Öğrenme rotası: tipler, derleme anahtarı ve görev → ekran bağlantısı (saf; Vitest ile test edilir).
export const ROTA_ACIK = process.env.NEXT_PUBLIC_ROADMAP === "true";

export type Arac = "summary" | "qa" | "cards" | "quiz" | "audio" | "review" | "read" | "notes" | "assessment";
export const SECILEBILIR_ARACLAR: Arac[] = ["summary", "qa", "cards", "quiz", "audio"];

export type Konu = {
  position: number; title: string; summary: string; page_from: number | null; page_to: number | null;
  weight: number; is_focus?: boolean; mastery?: number; prereq_positions: number[];
};
export type Rota = {
  id: string; document_id: string; title: string; status: "draft" | "pretest" | "active" | "completed" | "archived";
  start_date: string; exam_date: string; study_days: number[]; daily_minutes: number; target_score: number;
  level: "easy" | "medium" | "hard"; preferred_tools: string[]; pretest_questions: number; retention_days: number[];
  coverage: number | null; plan_version: number; character_stage: number;
  stages_total?: number; stages_done?: number;
};
export type Asama = {
  id: string; stage_no: number; scheduled_date: string; kind: "pretest" | "learn" | "review" | "mixed" | "mock" | "posttest" | "retention";
  status: "open" | "done" | "missed"; planned_minutes: number; topic_positions: number[]; completed_at: string | null;
};
export type Gorev = {
  id: string; stage_id: string; position: number; tool: Arac; topic_position: number | null; minutes: number;
  params: Record<string, any>; goal: Record<string, any>; required: boolean; status: "todo" | "done" | "skipped";
  moved_from_stage: number | null;
};
export type Olcum = { id: string; kind: "pre" | "post" | "retention"; offset_days: number; scheduled_for: string; score: number | null; total: number | null; completed_at: string | null };
export type Uygunluk = { coverage: number; needed_minutes: number; recommended_minutes: number; deferred_topics: number[]; study_days: number; daily_minutes: number };
export type Detay = { roadmap: Rota; today: string; today_stage: number | null; stages: Asama[]; topics: Konu[]; assessments: Olcum[]; tasks: Gorev[] };

/** Görevin açılacağı ekran. Tüm bağlantılar &rota=<id>&gorev=<taskId> taşır (görev şeridi bunlardan çalışır). */
export function gorevBaglantisi(g: Pick<Gorev, "id" | "tool" | "params">, rotaId: string, belgeId: string): string {
  const q = `rota=${rotaId}&gorev=${g.id}`;
  const bolum: Partial<Record<Arac, string>> = { summary: "ozet", qa: "soru", cards: "kartlar", audio: "dinle", quiz: "test", read: "metin", notes: "notlar" };
  if (g.tool === "review") return `/rota/${rotaId}?tekrar=1&gorev=${g.id}`;
  if (g.tool === "assessment") {
    const p = g.params ?? {};
    return `/rota/${rotaId}?olcum=${p.kind ?? "post"}${p.offset_days ? `&gun=${p.offset_days}` : ""}&gorev=${g.id}`;
  }
  return `/belge/${belgeId}?b=${bolum[g.tool] ?? "ozet"}&${q}`;
}

export const ARAC_AD: Record<Arac, string> = {
  summary: "Özet oku", qa: "Belgeye soru sor", cards: "Kart çalış", quiz: "Mini test çöz", audio: "Sesli dinle",
  review: "Kart tekrarı", read: "Metni oku", notes: "Not al", assessment: "Ölçüm testi",
};
export const ASAMA_AD: Record<Asama["kind"], string> = {
  pretest: "Ön test", learn: "Öğrenme", review: "Tekrar günü", mixed: "Karışık tekrar", mock: "Genel tekrar + deneme",
  posttest: "Son test", retention: "Kalıcılık testi",
};
export const GUN_AD = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"];

/** Görev ilerleme olayı: çalışma ekranları iş bitince çağırır, görev şeridi dinleyip sunucudan kontrol ister. */
export const ROTA_OLAY = "rota:ilerleme";
export function rotaIlerleme() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(ROTA_OLAY));
}
