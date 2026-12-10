"use client";
import { useEffect, useState } from "react";
import { rota, type Tercihler } from "@/lib/rota/api";
import { useT } from "@/lib/i18n/client";

export default function RotaTercihleri({ degistiginde }: { degistiginde?: (p: Tercihler) => void }) {
  const t = useT();
  const [p, setP] = useState<Tercihler | null>(null);
  const [durum, setDurum] = useState("");
  const [hata, setHata] = useState("");
  const [kaydediyor, setKaydediyor] = useState(false);

  useEffect(() => {
    (async () => {
      const r = await rota<Tercihler>("/api/study-prefs", t("Ayarlar yüklenemedi."));
      if (r.ok) { setP(r.veri); degistiginde?.(r.veri); } else setHata(r.hata);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function kaydet(e: React.FormEvent) {
    e.preventDefault();
    if (!p || kaydediyor) return;
    setHata(""); setDurum(""); setKaydediyor(true);
    const r = await rota<Tercihler>("/api/study-prefs", t("Ayarlar kaydedilemedi."), {
      method: "PUT",
      body: { reminder_mode: p.reminder_mode, reminder_hour: p.reminder_hour, max_reminders_per_week: p.max_reminders_per_week, research_consent: p.research_consent },
    });
    if (r.ok) { setP(r.veri); degistiginde?.(r.veri); setDurum(t("Ayarlar kaydedildi.")); } else setHata(r.hata);
    setKaydediyor(false);
  }

  if (!p) return hata ? <p className="msg err" role="alert">{hata}</p> : <p>{t("Yükleniyor…")}</p>;
  return (
    <form className="card" onSubmit={kaydet}>
      <label htmlFor="hat-mod">{t("E-posta hatırlatması")}</label>
      <select id="hat-mod" value={p.reminder_mode} onChange={(e) => setP({ ...p, reminder_mode: e.target.value as Tercihler["reminder_mode"] })}>
        <option value="off">{t("Kapalı")}</option>
        <option value="missed">{t("Yalnızca görev aksarsa ya da birkaç gün girmezsem")}</option>
        <option value="daily">{t("Her çalışma günü")}</option>
      </select>
      <label htmlFor="hat-saat">{t("Hatırlatma saati")}</label>
      <select id="hat-saat" value={p.reminder_hour} onChange={(e) => setP({ ...p, reminder_hour: Number(e.target.value) })}>
        {Array.from({ length: 17 }, (_, i) => i + 6).map((h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}
      </select>
      <label htmlFor="hat-hafta">{t("Haftada en çok kaç e-posta")}</label>
      <select id="hat-hafta" value={p.max_reminders_per_week} onChange={(e) => setP({ ...p, max_reminders_per_week: Number(e.target.value) })}>
        {[0, 1, 2, 3, 4, 5, 6, 7].map((n) => <option key={n} value={n}>{n}</option>)}
      </select>
      <p className="hint">{t("Günde en çok bir e-posta gönderilir. Her e-postada tek tıkla kapatma bağlantısı bulunur.")}</p>
      <label className="check">
        <input type="checkbox" checked={p.research_consent} onChange={(e) => setP({ ...p, research_consent: e.target.checked })} />
        <span>
          {t("Öğrenme kazanımı ölçümlerimin (ön test, son test, kalıcılık testi ve çalışma alışkanlıklarımın) kimliğim saklanarak, takma adla ve toplu biçimde akademik araştırmada kullanılmasına gönüllü olarak izin veriyorum.")}
          <span className="hint" style={{ display: "block" }}>{t("İstediğin zaman geri çekebilirsin; geri çekince sonraki dışa aktarımlara dahil edilmezsin. Bu izin olmadan da rotanın tüm özelliklerini kullanırsın.")}</span>
        </span>
      </label>
      <div role="status" aria-live="polite">
        {durum && <p className="msg ok">{durum}</p>}
        {hata && <p className="msg err" role="alert">{hata}</p>}
      </div>
      <button type="submit" className="btn" style={{ width: "auto" }} disabled={kaydediyor}>{t("Kaydet")}</button>
    </form>
  );
}
