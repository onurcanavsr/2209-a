# E-posta koduyla iki adımlı giriş (2FA)

Parola doğru girildikten sonra kullanıcının e-postasına 6 haneli bir kod gönderilir; kod girilmeden giriş tamamlanmaz.
Özellik **varsayılan olarak kapalıdır** (`EMAIL_2FA_ENABLED=false`); mevcut kurulumu etkilemez.

## Nasıl çalışır
1. Kullanıcı e-posta + parolayla giriş yapar (Supabase oturumu açılır) ve `/dogrulama` sayfasına yönlenir.
2. Sayfa açılırken API oturum için kod üretir ve e-postaya gönderir (`POST /api/auth/2fa/send`).
3. Kullanıcı kodu girer (`POST /api/auth/2fa/verify`). Doğruysa **o oturum** doğrulanmış sayılır ve uygulamaya girilir.

**Güvenlik nerede sağlanıyor?** Yalnızca arayüzde değil, **API'de**. `TwoFactorGuard` (`api/app/two_factor.py`), doğrulanmamış bir oturumla
2FA uç noktaları dışındaki her isteği `403` (`code: "2fa_required"`) ile reddeder. Yani parolayı bilen biri arayüzü atlayıp doğrudan
API'ye gitse de veriye ulaşamaz. Web tarafındaki yönlendirme (middleware + `yz_2fa` çerezi) yalnızca kullanıcıyı doğru sayfaya götürür.

- Kod 6 hanelidir, **10 dk** geçerlidir, **tek kullanımlıktır**, yalnızca **HMAC özeti** olarak saklanır (düz kod veritabanına/günlüğe yazılmaz).
- Kod **oturuma bağlıdır** (JWT `session_id`): başka oturumda ya da başka kullanıcıda geçmez.
- Hatalı deneme sınırı **5**'tir (sayaç veritabanında atomik artırılır; eşzamanlı isteklerle aşılamaz); dolunca kod yakılır, yenisi istenir.
- Gönderim sınırı: aynı oturum için **60 sn** aralık, kullanıcı başına **saatte 5** kod.
- Doğrulanmış oturum **30 gün** geçerlidir; sonra yeniden kod istenir. Çıkış yapınca ya da yeniden girince yeni oturum = yeni kod.
- Doğrulama durumu veritabanından okunamazsa istek **geçirilmez** (503): güvenlik kapısı açık kalmaz.
- Başlangıçta `EMAIL_2FA_ENABLED=true` ama ayar eksik/zayıfsa API **başlamaz** (yarım yapılandırma herkesi kilitlerdi).

## Kurulum (sırayla)
1. **Migrasyon:** Supabase → SQL Editor'de `supabase/migrations/0011_email_2fa.sql` dosyasını çalıştırın.
2. **SMTP:** Kod e-postasını API'nin kendisi gönderir (Supabase'in SMTP ayarından bağımsız). Brevo için `docs/EPOSTA_KURULUM.md`
   bölüm 2'deki SMTP anahtarını kullanın. `.env`:
   ```
   SMTP_HOST=smtp-relay.brevo.com
   SMTP_PORT=587
   SMTP_USER=<Brevo SMTP kullanıcı adı>
   SMTP_PASSWORD=<Brevo SMTP anahtarı>
   SMTP_FROM=noreply@yzders.com        # alan adı Brevo'da doğrulanmış olmalı
   ```
3. **Gizli anahtar:** `EMAIL_2FA_SECRET=$(openssl rand -hex 32)`
4. **Aç:** `.env` içinde `EMAIL_2FA_ENABLED=true`, ardından **yeniden derleyin** (web bayrağı derleme sırasında gömülür):
   ```
   docker compose -f docker-compose.prod.yml up -d --build
   ```
5. **Dene:** gizli pencerede giriş yapın; e-posta gelmeli, doğru kod girince uygulama açılmalı. Yanlış kodla girişin reddedildiğini de deneyin.

Yerel geliştirmede gerçek e-posta göndermeden denemek için [Mailpit](https://mailpit.axllent.org/) kullanın:
`docker run -p 8025:8025 -p 1025:1025 axllent/mailpit`, `.env`: `SMTP_HOST=localhost`, `SMTP_PORT=1025`, `SMTP_STARTTLS=false`, `SMTP_FROM=test@localhost`;
gelen kutusu http://localhost:8025. Yerel web için `web/.env.local` içine `NEXT_PUBLIC_EMAIL_2FA=true` ekleyin.

## Acil durum: herkes kilitlendiyse
SMTP bozulursa kimse kod alamaz. `.env` içinde `EMAIL_2FA_ENABLED=false` yapıp `docker compose -f docker-compose.prod.yml up -d --build`
çalıştırın; giriş eski haline döner. (Veritabanındaki 2FA tabloları zararsızdır, silmeniz gerekmez.)

## Önemli bilgi: doğrudan Supabase erişimi (isteğe bağlı sıkılaştırma)
2FA, **uygulamanın API'si** üzerinden erişimi korur. Supabase'in kendi REST arayüzü (PostgREST) herkese açıktır ve parola doğruysa,
RLS politikalarının izin verdiği satırlara (kullanıcının **kendi** satırları) 2FA'yı atlayarak erişilebilir. Bu projede arayüz
Supabase tablolarını doğrudan **hiç sorgulamaz** (tüm veri API'den geçer, API `service_role` ile çalışır), bu yüzden `authenticated`
rolünün tablo yetkisini kaldırmak güvenlidir ve boşluğu kapatır. **Önce test ortamında deneyin**, sonra SQL Editor'de çalıştırın:
```sql
revoke all on all tables in schema public from authenticated;
alter default privileges in schema public revoke all on tables from authenticated;
```
Geri almak için (`grant select, insert, update, delete on all tables in schema public to authenticated;`) ve ardından mevcut RLS
politikaları yine geçerli olur. Bu adımı uygulamazsanız 2FA, uygulama içi tüm işlevleri (belgeler, özet, soru-cevap, ses…) korumaya devam eder.

## Parola sıfırlama, e-posta doğrulama ve davet bağlantıları
Bu bağlantılar da bir oturum açar; o oturum da kod girilmeden API'ye erişemez (kullanıcı `/dogrulama`'ya yönlenir). Parola sıfırlama sayfası
(`/parola-yenile`) doğrulama beklemeden çalışır, çünkü zaten e-posta sahipliğini kanıtlar.

## Yapılandırma özeti (`.env`)
| Anahtar | Varsayılan | Açıklama |
|---|---|---|
| `EMAIL_2FA_ENABLED` | `false` | API'yi ve (compose üzerinden) web derlemesini açar |
| `EMAIL_2FA_SECRET` | — | ≥32 karakter; kod özetleri için |
| `EMAIL_2FA_CODE_TTL_S` | `600` | Kod geçerlilik süresi |
| `EMAIL_2FA_MAX_ATTEMPTS` | `5` | Kod başına hatalı deneme |
| `EMAIL_2FA_RESEND_S` | `60` | Yeniden gönderim aralığı |
| `EMAIL_2FA_MAX_SENDS_PER_HOUR` | `5` | Kullanıcı başına saatlik kod |
| `EMAIL_2FA_SESSION_DAYS` | `30` | Doğrulanmış oturumun ömrü (`web/lib/ikiAdim.ts` içindeki `CEREZ_GUN` ile aynı tutun) |
| `SMTP_HOST/PORT/USER/PASSWORD` | — / `587` | Kod e-postası için SMTP |
| `SMTP_FROM`, `SMTP_FROM_NAME` | — / `yzders` | Gönderen |
| `SMTP_STARTTLS` / `SMTP_SSL` | `true` / `false` | 587: STARTTLS; 465: SSL |
| `SITE_NAME` | `yzders` | E-postada görünen ad |
