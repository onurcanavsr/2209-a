# Faz 17: Kişiselleştirilmiş Öğrenme Rotası

Öğrenci kendi süresini ve hedefini seçer; sistem ön teste göre deterministik bir plan kurar, aksarsa yeniden dengeler,
kartları aralıklı tekrarla (SM-2) zamanlar ve öğrenme kazanımını ön test / son test / 7–30 gün kalıcılık testiyle ölçer.

## Kurulum sırası (güvenli yayın)
1. `supabase/migrations/0012_ogrenme_rotasi.sql` dosyasını Supabase SQL Editor'de çalıştırın (yalnızca ekleme yapar; API yayınından ÖNCE).
2. Sunucuda `~/app/.env` dosyasına ekleyin: `ROADMAP_ENABLED=true`, `REMINDERS_ENABLED=false`, `REMINDER_DRY_RUN=true`, `RESEARCH_SALT=$(openssl rand -hex 32)`.
3. `docker compose -f docker-compose.prod.yml up -d --build` (web yeniden derlenir; `worker` konteyneri de kalkar).
4. 2–3 gün `reminder_log` tablosundaki `dry_run` kayıtlarını inceleyin (kime, hangi gün, hangi türde gönderilecekti?).
5. Makulse `REMINDER_DRY_RUN=false` + `REMINDERS_ENABLED=true`, `docker compose -f docker-compose.prod.yml up -d worker`. İlk hafta `REMINDER_DAILY_CAP=30`.

## Acil kapatma
- E-postaları durdur: `REMINDERS_ENABLED=false` (worker'ı yeniden başlat).
- Tüm özellik: `ROADMAP_ENABLED=false` (rota uç noktaları 404 döner; yeni tablolar zararsız kalır).

## Mimari
| Parça | Dosya |
|---|---|
| Planlayıcı (saf), SM-2 (saf), metrikler (saf) | `api/app/roadmap/planner.py`, `srs.py`, `metrics.py` |
| Konu çıkarma, görev kanıtı, e-posta şablonu, hatırlatma | `roadmap/topics.py`, `verify.py`, `emails.py`, `reminders.py` |
| Veritabanı iş mantığı (plan kaydı, yeniden planlama, dengeleme) | `roadmap/service.py` |
| Uç noktalar | `routers/roadmap.py`, `routers/reviews.py`, `routers/admin.py` (araştırma) |
| Günlük etkinlik ara katmanı | `app/activity.py` |
| Worker | `app/jobs/runner.py` |
| Web | `web/app/rota/*`, `web/app/components/RotaGorevSeridi.tsx`, `web/lib/rota/*` |

## Tasarım kararları ve plandan farklar
- **Ölçüm testleri `assessments` tablosunda tutulur** (sorular + cevaplar); mevcut `quizzes` listesini kirletmez ve 15 soru / 20 test sınırlarına takılmaz. Puanlama sunucuda; sorular istemciye cevapsız gider.
- **Görev tamamlama sunucu kanıtıyla**: özet/soru/kart/test/tekrar sunucudaki kayıtlardan sayılır; dinleme/okuma "Tamamladım" + en az süre ile.
- **Konu önbelleği** bellek içidir (6 saat); asıl kalıcılık, sihirbazın gönderdiği konu listesinin `roadmap_topics`'e yazılmasıdır.
- **Ön testi atlayan rota**: tüm konular 0,5 ustalıkla planlanır, rapora ön test olmadan girer.
- Yeniden planlamada zaten öğrenilmiş (öğrenme görevi tamamlanmış) konular yalnızca tekrar ağırlığıyla planlanır.
- Yerinde yetmeyen süre: en düşük öncelikli konular `deferred_topics` olur; kapasite asla %10'dan fazla aşılmaz.
- Hatırlatma e-postalarında RFC 8058 tek tıkla çıkış için `API_PUBLIC_URL` gerekir (compose'ta tanımlı).

## Bu sürümde YOK (sonraki fazlar)
- 3B harita ve karakter (`three` / `@react-three/fiber`): 2B SVG harita ve erişilebilir aşama listesi var. `lib/rota/yol.ts` 3B için de kullanılabilir.
- Sesli komutlar ("rotam", "bugünkü görev"), kaynak sayfa bağlantıları, kavram haritası görünümü, çevrimdışı destek.

## Testler
`cd api && pytest -q` (planlayıcı, SM-2, rota API'si, hatırlatma, etkinlik, quiz etiketi) · `cd web && npm test`.
