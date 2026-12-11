from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    supabase_service_role_key: str = ""
    llm_provider: str = "anthropic"
    llm_model: str = "claude-sonnet-5-5"
    llm_model_fast: str = "claude-haiku-4-5-20251001"
    anthropic_api_key: str = ""
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: str = "http://localhost:3000"
    max_upload_mb: int = 10
    daily_limit_per_user: int = 20
    daily_summary_limit: int = 30
    daily_qa_limit: int = 60              # kullanıcı başına günlük soru sayısı
    daily_quiz_limit: int = 15            # kullanıcı başına günlük test üretimi
    daily_card_limit: int = 10            # kullanıcı başına günlük yapay zekâ ile kart üretimi
    youtube_proxy_url: str = ""            # YouTube sunucu IP'sini engellerse: http://kullanici:parola@host:port (boşsa doğrudan)
    tts_provider: str = "edge"            # "edge" (ücretsiz, resmî olmayan) | "azure" (resmî)
    tts_voice: str = "tr-TR-EmelNeural"      # Türkçe varsayılan ses
    tts_voice_en: str = "en-US-AriaNeural"   # İngilizce varsayılan ses
    azure_speech_key: str = ""
    azure_speech_region: str = "westeurope"
    audio_dir: str = "/data/audio"
    audio_ttl_days: int = 14
    daily_tts_chars: int = 100_000        # kullanıcı başına günlük yeni sentezlenen karakter
    tts_segment_chars: int = 1200
    pdf_font_dir: str = ""  # DejaVu Sans klasörü (boşsa sistem yolları aranır; Docker imajında hazırdır)
    tts_max_download_chars: int = 60_000  # asıl metnin tek MP3 olarak indirilebileceği üst sınır
    tts_concurrency: int = 3
    max_pages: int = 300
    ocr_max_pages: int = 40
    ocr_max_images: int = 40              # belgedeki görsellerden (resim/fotoğraf) OCR ile okunacak en çok görsel sayısı
    ocr_min_image_px: int = 48            # bundan küçük görseller (simge, madde işareti) okunmaz
    ocr_images_seconds: int = 240         # görsellerin OCR'ı için toplam süre bütçesi (aşılırsa kalanlar atlanır)
    image_text_max_chars: int = 6000      # tek görselden saklanacak en çok karakter
    max_text_chars: int = 400_000
    max_uncompressed_mb: int = 300
    max_concurrent_extractions: int = 2
    # ---- E-posta ile iki adımlı doğrulama (2FA) ----
    # Açıkken parola doğru olsa da oturum, e-postaya gelen 6 haneli kod girilene dek API'ye erişemez. Ayrıntı: docs/EPOSTA_2FA.md
    email_2fa_enabled: bool = False
    email_2fa_secret: str = ""            # kod özetleri için HMAC anahtarı (en az 32 karakter): openssl rand -hex 32
    email_2fa_code_ttl_s: int = 600       # kod geçerlilik süresi
    email_2fa_max_attempts: int = 5       # kod başına hatalı deneme sınırı
    email_2fa_resend_s: int = 60          # yeniden kod isteme aralığı
    email_2fa_max_sends_per_hour: int = 5 # kullanıcı başına saatlik kod sayısı
    email_2fa_session_days: int = 30      # doğrulanmış oturumun geçerlilik süresi (sonra yeniden kod istenir)
    site_name: str = "yzders"             # e-postalarda görünen ad
    smtp_host: str = ""                   # örn. smtp-relay.brevo.com
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""                   # örn. noreply@yzders.com (alan adı doğrulanmış olmalı)
    smtp_from_name: str = "yzders"
    smtp_starttls: bool = True            # 587 için true; 465 için smtp_ssl=true
    smtp_ssl: bool = False
    smtp_timeout_s: float = 15.0
    # ---- Sesli komut (STT) ----
    stt_provider: str = "openai"
    openai_api_key: str = ""
    stt_model: str = "gpt-transcribe"
    stt_language: str = "tr"              # istekte dil verilmezse kullanılan dil (arayüz dili istekle gelir: tr | en)
    stt_hints: bool = True                # komut sözcüklerini tanıyıcıya ipucu olarak ver
    stt_timeout_s: float = 20.0
    stt_max_bytes: int = 400_000          # tek komut kaydı için üst sınır (yaklaşık 20-40 sn ses)
    daily_stt_requests: int = 300         # kullanıcı başına günlük komut sayısı (maliyet koruması)
    # "Hey Asistan" uyandırma: tarayıcı konuşma kliplerini (en çok birkaç sn) sunucuya gönderir; komuttan AYRI sayaç
    daily_wake_requests: int = 400        # kullanıcı başına günlük uyandırma kontrolü (sürekli dinleme maliyet koruması)
    wake_max_bytes: int = 200_000         # tek uyandırma klibi için üst sınır (16 kHz WAV ≈ 6 sn)
    cost_wake_avg_seconds: float = 2.5    # bir uyandırma klibinin ortalama süresi (maliyet tahmini)
    # Sesli yanıt (kısa metinlerin TTS ile okunması) ve serbest cümle yorumlama (hızlı LLM)
    speak_max_chars: int = 500            # /api/voice/speak tek istekte en çok karakter
    daily_interpret_requests: int = 60    # kullanıcı başına günlük serbest cümle yorumlama (LLM)
    cost_stt_per_min: float = 0.0045      # USD / ses dakikası (gpt-transcribe); yönetim paneli TAHMİNİ
    cost_stt_avg_seconds: float = 3.0     # bir komutun ortalama süresi (tahmin için)
    # Yönetim paneli maliyet TAHMİNİ (USD / milyon token). Varsayılanlar, Claude Platform fiyat sayfasına göre
    # Sonnet 5.5 ($2/$10) ve Haiku 4.5 ($1/$5) içindir; modeli değiştirirseniz bunları da güncelleyin.
    cost_llm_main_in_per_mtok: float = 2.0
    cost_llm_main_out_per_mtok: float = 10.0
    cost_llm_fast_in_per_mtok: float = 1.0
    cost_llm_fast_out_per_mtok: float = 5.0
    cost_tts_per_mchar: float = 15.0      # USD / milyon karakter, yalnızca TTS_PROVIDER=azure iken (edge ücretsiz sayılır)
    # ---- Kişiselleştirilmiş öğrenme rotası (Faz 17). Ayrıntı: docs/OGRENME_ROTASI.md ----
    roadmap_enabled: bool = False         # false: rota uç noktaları 404 döner (acil kapatma)
    daily_roadmap_limit: int = 3          # kullanıcı başına günlük konu çıkarma (LLM) sayısı
    reminders_enabled: bool = False       # false: hatırlatma işçisi e-posta göndermez
    reminder_dry_run: bool = True         # true: e-posta GÖNDERİLMEZ, yalnızca reminder_log'a dry_run yazılır
    reminder_daily_cap: int = 150         # tüm kullanıcılar için günlük hatırlatma üst sınırı (SMTP planının altında tutun)
    reminder_max_per_run: int = 50        # işçinin tek turda göndereceği en çok e-posta
    reminder_send_interval_s: float = 1.0 # gönderimler arası bekleme (SMTP'ye yumuşak hız)
    research_salt: str = ""               # araştırma dışa aktarımında takma ad tuzu: openssl rand -hex 32 (boşsa dışa aktarım kapalı)
    research_consent_version: str = "2026-12-v1"
    site_url: str = "https://yzders.com"  # e-posta bağlantıları için
    api_public_url: str = ""              # örn. https://api.yzders.com: doluysa e-postalara tek tıkla abonelikten çıkma (RFC 8058) başlığı eklenir
    cost_chars_per_token: float = 3.0     # Türkçe için kaba oran (İngilizce ~4; yine de gerçek faturayla karşılaştırıp ayarlayın); gerçek faturayla karşılaştırıp ayarlayın


@lru_cache
def get_settings() -> Settings:
    return Settings()
