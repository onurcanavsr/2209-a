"use client";
import { useEffect, useState } from "react";
import { apiFetch, hataMesaji } from "@/lib/api";
import { useLang } from "@/lib/i18n/client";

type Prefs = { reminder_mode: "off" | "missed" | "daily"; reminder_hour: number; max_reminders_per_week: number; research_consent: boolean; consent_version?: string | null };

export default function RotaAyarlari() {
  const { lang, t } = useLang();
  const [p, setP] = useState<Prefs | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; s: string } | null>(null);

  useEffect(() => {
    (async () => { try { const r = await apiFetch("/api/study-prefs"); if (r.ok) setP(await r.json()); } catch {} })();
  }, []);
  if (!p) return null;

  async function kaydet(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null);
    const r = await apiFetch("/api/study-prefs", { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lang, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, reminder_mode: p!.reminder_mode, reminder_hour: p!.reminder_hour,
        max_reminders_per_week: p!.max_reminders_per_week, research_consent: p!.research_consent }) });
    setMsg(r.ok ? { ok: true, s: t("Kaydedildi.") } : { ok: false, s: await hataMesaji(r, t("Kaydedilemedi.")) });
  }

  return (
    <form className="card" onSubmit={kaydet}>
      <label htmlFor="h-mod">{t("E-posta hatırlatması")}</label>
      <select id="h-mod" value={p.reminder_mode} onChange={(e) => setP({ ...p, reminder_mode: e.target.value as Prefs["reminder_mode"] })}>
        <option value="off">{t("Kapalı")}</option><option value="missed">{t("Yalnızca aksarsam")}</option><option value="daily">{t("Her çalışma günü")}</option>
      </select>
      {p.reminder_mode !== "off" && (
        <>
          <label htmlFor="h-saat">{t("Saat")}</label>
          <select id="h-saat" value={p.reminder_hour} onChange={(e) => setP({ ...p, reminder_hour: Number(e.target.value) })}>
            {Array.from({ length: 17 }, (_, i) => i + 6).map((h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}
          </select>
          <label htmlFor="h-haf">{t("Haftada en çok")}</label>
          <select id="h-haf" value={p.max_reminders_per_week} onChange={(e) => setP({ ...p, max_reminders_per_week: Number(e.target.value) })}>
            {[1, 2, 3, 4, 5, 6, 7].map((n) => <option key={n} value={n}>{t("{n} e-posta", { n })}</option>)}
          </select>
        </>
      )}
      <label style={{ fontWeight: 400, display: "flex", gap: 8, alignItems: "flex-start", marginTop: 18 }}>
        <input type="checkbox" checked={p.research_consent} onChange={(e) => setP({ ...p, research_consent: e.target.checked })} />
        <span>{t("Ölçüm sonuçlarımın, kimliğim gizlenerek (takma adlı) araştırmada kullanılmasına gönüllü olarak izin veriyorum. İstediğim zaman Hesabım'dan geri çekebilirim.")}</span>
      </label>
      <button className="btn" style={{ width: "auto" }} type="submit">{t("Kaydet")}</button>
      {msg && <p className={`msg ${msg.ok ? "ok" : "err"}`} role={msg.ok ? "status" : "alert"}>{msg.s}</p>}
    </form>
  );
}
