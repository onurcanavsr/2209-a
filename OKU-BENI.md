# Öğrenme Rotası (Faz 17) - uygulama paketi

Bu klasör, projenizin kökü (`2209-a/`) üzerine kopyalanacak **yalnızca yeni ve değişen dosyaları** içerir (61 dosya).
Aynı değişiklikler `0001-ogrenme-rotasi.patch` olarak da verilmiştir (Seçenek B).

## Seçenek A - Dosyaları kopyalayarak (en güvenli; Windows'ta da sorunsuz)
Bu klasörün içeriğini (`OKU-BENI.md` ve `.patch` hariç) proje köküne kopyalayın; aynı yoldaki dosyaların üzerine yazar. Sonra:
    git checkout -b feature/ogrenme-rotasi && git add -A && git commit -m "Faz 17: öğrenme rotası"

## Seçenek B - Git yaması
Projedeki dosyalar CRLF satır sonlu olduğundan `git am` tek başına başarısız olur; `--keep-cr` gerekir:
    git checkout main && git pull && git checkout -b feature/ogrenme-rotasi
    git -c core.autocrlf=false am --keep-cr /yol/0001-ogrenme-rotasi.patch

## Sonra
    cd api && pip install -r requirements.txt && pytest -q          # 564 geçti, 5 atlandı
    cd ../web && npm install && npm test && npm run build           # 232 test geçti; yeni paketler: three, @react-three/fiber (sabit sürüm)

Yayın sırası, ortam değişkenleri, geri alma: `docs/OGRENME_ROTASI.md`. Özet:
1) Supabase'de `supabase/migrations/0012_ogrenme_rotasi.sql`   2) sunucu `.env`'ye yeni değişkenler (`.env.example`'a bakın)
3) PR → birleştir → CI yayınlar   4) `REMINDER_DRY_RUN=true` ile 2-3 gün izle, sonra e-postaları aç.
Not: `ROADMAP_ENABLED=false` varsayılandır; açana kadar canlıda hiçbir şey değişmez.
