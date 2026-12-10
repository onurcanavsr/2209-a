import { apiFetch, hataMesaji } from "@/lib/api";

export type Arac = "summary" | "qa" | "cards" | "review" | "audio" | "quiz" | "read" | "assessment";
export type AsamaTur = "pretest" | "learn" | "review" | "mixed" | "mock" | "posttest" | "retention";
export type AsamaDurum = "open" | "done" | "missed";

export type Konu = {
  position: number; title: string; summary?: string; page_from?: number | null; page_to?: number | null;
  weight?: number; is_focus?: boolean; mastery?: number; prereq?: number[]; prereq_positions?: number[];
};
export type RotaDegiskenleri = {
  total_days?: number; start_date?: string; exam_date?: string; study_days: number[]; daily_minutes: number;
  target_score: number; level: "easy" | "medium" | "hard"; preferred_tools: string[]; pretest_questions: number;
  retention_days: number[];
};
export type Rota = {
  id: string; document_id: string; title: string; status: "pretest" | "active" | "completed" | "archived";
  start_date: string; exam_date: string; study_days: number[]; daily_minutes: number; target_score: number;
  level: "easy" | "medium" | "hard"; preferred_tools: string[]; pretest_questions: number; retention_days: number[];
  coverage: number | null; recommended_minutes: number | null; plan_version: number; character_stage: number;
};
export type AsamaOzet = {
  stage_no: number; date: string; kind: AsamaTur; status: AsamaDurum; planned_minutes: number;
  topic_positions: number[]; tasks_done: number; tasks_total: number;
};
export type Olcum = { kind: "pre" | "post" | "retention"; offset_days: number; scheduled_for: string; completed: boolean; pct: number | null };
export type PlanOzeti = { stage_count: number; coverage: number; recommended_minutes: number; skipped_topics: number[]; total_minutes: number };
export type RotaDetayVeri = { roadmap: Rota; today: string; topics: Konu[]; stages: AsamaOzet[]; assessments: Olcum[]; plan?: PlanOzeti };
export type Gorev = {
  id: string; position: number; tool: Arac; topic_position: number | null; minutes: number;
  params: Record<string, unknown>; goal: Record<string, unknown>; required: boolean;
  status: "todo" | "done" | "skipped"; moved_from_stage: number | null; started_at: string | null;
};
export type AsamaAyrinti = { stage_no: number; date: string; kind: AsamaTur; status: AsamaDurum; planned_minutes: number; tasks: Gorev[] };
export type Tercihler = {
  timezone: string; reminder_mode: "off" | "missed" | "daily"; reminder_hour: number; max_reminders_per_week: number;
  research_consent: boolean; research_consent_at?: string | null; consent_version?: string | null;
};
export type Rapor = {
  pre: { pct: number } | null; post: { pct: number } | null; gain: number | null; normalized_gain: number | null;
  retention: { offset_days: number; scheduled_for: string; pct: number | null; ratio: number | null }[];
  adherence: number | null; tasks_done: number; tasks_total: number; active_days: number; study_days: number; reviews: number;
  by_tool: Record<string, { done: number; total: number }>;
  topics: { position: number; title: string; mastery: number; pre: number | null; post: number | null }[];
  coverage: number | null; recommended_minutes: number | null; target_score: number;
};

export type Sonuc<T> = { ok: true; veri: T } | { ok: false; hata: string };

/** JSON istek; ağ ve sunucu hatalarını tek biçimde döndürür (arayüz iletiyi doğrudan gösterir). */
export async function rota<T>(yol: string, varsayilanHata: string, init: { method?: string; body?: unknown } = {}): Promise<Sonuc<T>> {
  try {
    const r = await apiFetch(yol, {
      method: init.method ?? (init.body !== undefined ? "POST" : "GET"),
      headers: init.body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
    });
    if (!r.ok) return { ok: false, hata: await hataMesaji(r, varsayilanHata) };
    if (r.status === 204) return { ok: true, veri: undefined as T };
    return { ok: true, veri: (await r.json()) as T };
  } catch {
    return { ok: false, hata: varsayilanHata };
  }
}
