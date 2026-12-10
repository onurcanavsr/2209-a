# Öğrenme Rotası (Faz 17)

Kullanıcının seçtiği süre, günlük tempo, hedef, konu ve araç tercihlerine göre ön testten başlayan dinamik bir çalışma planı
üretir; planı mevcut araçlara (özet, belgeye soru sor, kartlar, test, sesli okuma) bağlar; kartları aralıklı tekrarla (SM-2)
yeniden sunar; ön test / son test / 7-30 gün kalıcılık testiyle öğrenme kazanımını ölçer; aksayan günlerde e-posta ile destek verir.

## Dosyalar
- `supabase/migrations/0012_ogrenme_rotasi.sql` - tablolar, RLS, `touch_activity`, `reminder_candidates`, `research_export`
- `api/app/roadmap/` - `planner.py` (saf plan), `srs.py` (SM-2), `metrics.py`, `topics.py`, `service.py`, `emails.py`, `reminders.py`
- `api/app/routers/roadmap.py` - uç noktalar; `api/app/activity.py` - günlük etkinlik izleme; `api/app/jobs/runner.py` - işçi
- `web/app/rota/**` - sihirbaz, harita (SVG + three.js), Bugün paneli, ölçüm, tekrar, rapor; `web/app/components/RotaGorevSeridi.tsx`
- Testler: `api/tests/test_roadmap_*.py`, `web/lib/rota/yol.test.ts`

## Yayın sırası
1. Supabase SQL Editor'de `0012_ogrenme_rotasi.sql` (yalnızca ekleme yapar; tekrar çalıştırılabilir).
2. Sunucudaki `.env`'ye `.env.example`'daki "Öğrenme rotası" değişkenlerini ekleyin (`ROADMAP_ENABLED=true`, `REMINDERS_ENABLED=false`,
   `REMINDER_DRY_RUN=true`, `RESEARCH_SALT=$(openssl rand -hex 32)`). `.env` rsync ile gönderilmez, elle düzenlenir.
3. PR'ı birleştirin (CI testleri çalıştırır, `up -d --build` yeni `worker` servisini de kaldırır).
4. Kendi hesabınızla rota oluşturun. 2-3 gün `reminder_log`'da `dry_run` kayıtlarını inceleyin.
5. `REMINDER_DRY_RUN=false`, `REMINDERS_ENABLED=true` → `docker compose -f docker-compose.prod.yml up -d worker`.

Acil kapatma: `REMINDERS_ENABLED=false` (e-postalar durur) ya da `ROADMAP_ENABLED=false` (uç noktalar 404; menü bağlantısı için
web yeniden derlenir). Yeni tablolar kalır, zararsızdır.

## Tasarım kararları
- **Plan deterministiktir** (yapay zekâ yok); yapay zekâ yalnızca konu çıkarmada ve test üretiminde kullanılır. Aynı girdi aynı planı verir.
- **Ölçüm verisi istemciden yazılamaz:** tüm yazmalar API (service role) üzerindendir; RLS yalnızca sahibine okuma verir.
- **Görev tamamlanması sunucuda doğrulanır** (gerçek kayıtlar sayılır). Doğrulanamayan görevler (sesli okuma, metin okuma) kullanıcı beyanıdır
  ve en az 1 dakika şartı vardır; raporda ayrı raporlanmalıdır. Özet görevi belge düzeyindedir: özet var + görev açıldıktan 45 sn sonra.
- **Tekrar gönderim imkânsızdır:** `reminder_log` üzerinde `unique(user_id, local_date)`; kayıt göndermeden ÖNCE yazılır.
- **Araştırma verisi:** yalnızca açık rıza (`study_prefs.research_consent`) verenler, takma adla (`md5(user_id || RESEARCH_SALT)`).
  `GET /api/admin/research/summary` ve `/export.csv` (yönetici).

## Bilinen sınırlar
- Ön/son test soru sayısı en çok 15'tir (mevcut test servisinin sınırı).
- Özet görevinin kanıtı belge düzeyindedir (özetler konuya özgü değil).
- Sesli komutlara ("rotam", "bugünkü görev") henüz eklenmedi; çevrimdışı mod ve kavram haritası görünümü sonraki faz.
- Görev şeridi ilerlemeyi 20 sn'de bir ve "Kontrol et" ile yoklar; `rota:ilerleme` tarayıcı olayını dinler (mevcut bileşenler henüz yayınlamıyor).
- Hatırlatma saati kullanıcı saat dilimine göre saatlik hassasiyettedir (işçi 15 dk'da bir çalışır).
