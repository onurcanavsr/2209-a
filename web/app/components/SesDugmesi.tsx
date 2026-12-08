"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiFetch, hataMesaji } from "@/lib/api";
import { benzerlik, esles, komutlari, normalize } from "@/lib/ses/komutlar";
import { useLang } from "@/lib/i18n/client";
import { calistir, dikteAl, duyuruAyarla, duyuruSayaci, ipuclari, metinDene, mikrofonuBildir, sesDuyur, soruGonder, soruVar, uygunIdler } from "@/lib/ses/kayit";
import { useSesKomutlari } from "@/lib/ses/useSesKomutlari";
import { desteklenir, kayitYap, MikrofonHatasi, uzanti } from "@/lib/ses/kaydedici";
import { bip, bipHazirla } from "@/lib/ses/bip";
import { uyandirmaBaslat, uyandirmaDesteklenir, uyandirmaEslesir, type UyandirmaDinleyici } from "@/lib/ses/uyandirma";
import { konus, konusmaDegisince, konusmayiDurdur } from "@/lib/ses/konus";

type Durum = "bosta" | "dinliyor" | "isleniyor";
type Yardim = { id: string; ad: string; soyle: string };
type DinleSecenek = { otomatik?: boolean; metin?: string };

// Serbest cümle yorumlayıcıya (yapay zekâ) HİÇ verilmeyen komutlar: geri alınamaz ya da oturumu etkiler; yalnızca
// sözlükteki ifadeyle (ve silmelerde ayrıca sesli onayla) çalışır.
const YORUM_DISI = new Set(["cikis", "belge.sil", "qa.temizle", "test.sil", "dinleme.kapat"]);
const bekle = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

function ayarla(detail: { tema?: string; boyutFark?: number }) {
  window.dispatchEvent(new CustomEvent("araclar:ayarla", { detail }));
}

/** Sesli komut düğmesi. Basınca bip → konuşun → sessizlikte kendiliğinden biter → sunucuda metne çevrilir →
 *  komut çalışır. Ses tarayıcıda kaydedilip sunucuda tanındığı için Chrome, Edge, Brave, Opera, Firefox ve
 *  Safari'de aynı çalışır. */
export default function SesDugmesi({ admin }: { admin: boolean }) {
  const { lang, t } = useLang();
  const router = useRouter();
  const [hazir, setHazir] = useState(false);
  const [kalan, setKalan] = useState<number | null>(null);
  const [durum, setDurum] = useState<Durum>("bosta");
  const [duyuru, setDuyuru] = useState({ n: 0, metin: "" });
  const [duyulan, setDuyulan] = useState("");
  const [yardim, setYardim] = useState<Yardim[]>([]);
  const [uyandirmaVar, setUyandirmaVar] = useState(false);   // sunucu uyandırmayı sunuyor ve tarayıcı mikrofonu destekliyor
  const [uyanik, setUyanik] = useState(false);                 // kullanıcı uyandırmayı açtı mı (tarayıcıda hatırlanır)
  const [wakeBitti, setWakeBitti] = useState(false);           // günlük uyandırma hakkı doldu
  const [sesliVar, setSesliVar] = useState(false);             // sunucuda sesli yanıt (TTS) açık
  const [sesli, setSesli] = useState(false);                   // kullanıcı sesli yanıtı açtı mı
  const [yorumVar, setYorumVar] = useState(false);             // serbest cümle yorumlama (hızlı LLM) açık
  const dlg = useRef<HTMLDialogElement>(null);
  const iptal = useRef<AbortController | null>(null);
  const mesgul = useRef(false);
  const dinleRef = useRef<(o?: DinleSecenek) => Promise<void>>(async () => {});
  const klipRef = useRef<(wav: Blob) => Promise<void>>(async () => {});
  const dinleyici = useRef<UyandirmaDinleyici | null>(null);
  const klipMesgul = useRef(false);
  const sesliRef = useRef(false);
  const konusuyor = useRef(false);
  const sessizlikZ = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  sesliRef.current = sesli;

  // Özellik açık mı (sunucuda anahtar tanımlı mı), kalan günlük hak ve eklentiler (uyandırma, sesli yanıt, serbest cümle)
  useEffect(() => {
    let canli = true;
    if (!desteklenir()) return;
    (async () => {
      try {
        const r = await apiFetch("/api/voice/status");
        if (!r.ok) return;
        const j: { enabled: boolean; remaining: number; wake?: boolean; wake_remaining?: number; speak?: boolean; interpret?: boolean } = await r.json();
        if (!canli) return;
        setHazir(j.enabled); setKalan(j.remaining);
        setUyandirmaVar(!!j.wake && uyandirmaDesteklenir());
        setWakeBitti(j.wake_remaining === 0);
        setSesliVar(!!j.speak); setYorumVar(!!j.interpret);
      } catch {}
    })();
    return () => { canli = false; };
  }, []);

  // Kayıtlı tercihler
  useEffect(() => {
    try {
      setUyanik(localStorage.getItem("uyandirma") === "1");
      setSesli(localStorage.getItem("sesliYanit") === "1");
    } catch {}
  }, []);

  // Sesli yanıt çalarken uyandırma dinleyicisi susar (kendi sesini "Hey Asistan" sanmasın); bittikten kısa süre sonra açılır
  useEffect(() => konusmaDegisince((k) => {
    konusuyor.current = k;
    clearTimeout(sessizlikZ.current);
    if (k) dinleyici.current?.askiya(true);
    else sessizlikZ.current = setTimeout(() => { if (!konusuyor.current) dinleyici.current?.askiya(false); }, 600);
  }), []);

  function uyandirmayiKapat() {
    setUyanik(false);
    try { localStorage.setItem("uyandirma", "0"); } catch {}
  }

  /** Dinleyici yakaladığı kısa konuşmayı sunucuda metne çevirtir; uyandırma cümlesi varsa komut akışını başlatır. */
  async function klipKontrol(wav: Blob) {
    if (mesgul.current || klipMesgul.current) return;
    klipMesgul.current = true;
    try {
      const fd = new FormData();
      fd.append("audio", wav, "uyandirma.wav");
      const r = await apiFetch("/api/voice/wake", { method: "POST", body: fd });
      if (!r.ok) {
        if (r.status === 429) { setWakeBitti(true); uyandirmayiKapat(); duyur(await hataMesaji(r, t("Günlük sesle uyandırma hakkınız doldu."))); }
        return;   // ağ/servis hatası: sessizce sonraki konuşmayı bekle
      }
      const { text }: { text: string } = await r.json();
      const u = uyandirmaEslesir(text);
      if (!u.eslesti || mesgul.current) return;
      void dinleRef.current({ otomatik: true, metin: u.kalan || undefined });
    } catch {} finally { klipMesgul.current = false; }
  }
  klipRef.current = klipKontrol;

  // Uyandırma dinleyicisi: yalnızca boştayken çalışır. Komut kaydı/işleme sürerken kapanır (mikrofon çakışmasın),
  // bitince kendiliğinden yeniden başlar.
  const hakBitti = kalan === 0;
  useEffect(() => {
    if (!hazir || !uyandirmaVar || !uyanik || durum !== "bosta" || hakBitti || wakeBitti) return;
    const d = uyandirmaBaslat({
      onKlip: (wav) => { void klipRef.current(wav); },
      onHata: (h) => {
        uyandirmayiKapat();
        duyur(h === "izin" ? t("Mikrofon izni verilmedi. Tarayıcının adres çubuğundan mikrofona izin verin.")
          : h === "yok" ? t("Mikrofon bulunamadı.")
          : t("Uyandırma dinlemesi başlatılamadı. Düğmeyle komut vermeye devam edebilirsiniz."));
      },
    });
    dinleyici.current = d;
    if (konusuyor.current) d.askiya(true);
    return () => { d.durdur(); if (dinleyici.current === d) dinleyici.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hazir, uyandirmaVar, uyanik, durum, hakBitti, wakeBitti, lang]);

  function uyandirmaDegistir() {
    const yeni = !uyanik;
    if (yeni) bipHazirla();   // tıklama anında: sonraki otomatik bip'lerin çalabilmesi için
    setUyanik(yeni);
    try { localStorage.setItem("uyandirma", yeni ? "1" : "0"); } catch {}
    // Duyuruda uyandırma cümlesi geçmez: ekran okuyucu söylerse kendi kendini uyandırırdı
    duyur(yeni ? t("Sesle uyandırma açıldı.") : t("Sesle uyandırma kapatıldı."));
  }

  function sesliDegistir() {
    const yeni = !sesli;
    setSesli(yeni); sesliRef.current = yeni;
    try { localStorage.setItem("sesliYanit", yeni ? "1" : "0"); } catch {}
    if (yeni) void sesliOku(t("Sesli yanıt açıldı."));   // tıklama anı: tarayıcı sesi bu sayede çalmaya izin verir
    else { konusmayiDurdur(); duyur(t("Sesli yanıt kapatıldı.")); }
  }

  async function sesliOku(metin: string) {
    const s = await konus(metin);
    if (s === "kota") {
      setSesli(false); sesliRef.current = false;
      try { localStorage.setItem("sesliYanit", "0"); } catch {}
      setDuyuru((d) => ({ n: d.n + 1, metin: t("Günlük sesli yanıt hakkı doldu; sesli yanıt kapatıldı.") }));
    }
  }

  // Esc: dinlemeyi iptal et
  useEffect(() => {
    if (durum !== "dinliyor") return;
    const f = (e: KeyboardEvent) => { if (e.key === "Escape") iptal.current?.abort(); };
    window.addEventListener("keydown", f);
    return () => window.removeEventListener("keydown", f);
  }, [durum]);

  /** Canlı bölgeye yazar (ekran okuyucu); sesli yanıt açıksa ayrıca sesli okur. Sesli okuma bitince çözülür. */
  function duyur(metin: string): Promise<void> {
    setDuyuru((d) => ({ n: d.n + 1, metin }));
    return sesliRef.current && metin ? sesliOku(metin) : Promise.resolve();
  }
  // Bileşenler (test, soru-cevap, çalışma alanı) sonuçlarını aynı canlı bölge üzerinden duyurur
  useEffect(() => duyuruAyarla(duyur), []);

  function yardimAc() {
    const var_ = uygunIdler();
    setYardim(komutlari(lang).filter((k) => var_.has(k.id)).map((k) => ({ id: k.id, ad: k.ad, soyle: k.ifadeler[0] })));
    dlg.current?.showModal();
  }

  // Her sayfada geçerli komutlar (belgeye özgü olanları ilgili bileşenler kendi bağlar)
  useSesKomutlari({
    "git.calisma": () => { router.push("/"); },
    "git.hesap": () => { router.push("/hesap"); },
    ...(admin ? { "git.yonetim": () => { router.push("/admin"); } } : {}),
    "geri.sayfa": () => { router.back(); },
    "cikis": () => { document.querySelector<HTMLFormElement>('form[action="/auth/cikis"]')?.requestSubmit(); },
    "yazi.buyut": () => { ayarla({ boyutFark: 2 }); },
    "yazi.kucult": () => { ayarla({ boyutFark: -2 }); },
    "tema.koyu": () => { ayarla({ tema: "dark" }); },
    "tema.acik": () => { ayarla({ tema: "light" }); },
    "tema.otomatik": () => { ayarla({ tema: "auto" }); },
    "yardim": () => { yardimAc(); },
    "tur.baslat": () => { window.dispatchEvent(new Event("tur:baslat")); },
    ...(uyanik ? { "dinleme.kapat": () => { uyandirmayiKapat(); duyur(t("Sesle uyandırma kapatıldı.")); } } : {}),
    "dil.tr": () => { window.dispatchEvent(new CustomEvent("araclar:dil", { detail: { lang: "tr" } })); sesDuyur("Türkçeye geçildi."); },
    "dil.en": () => { window.dispatchEvent(new CustomEvent("araclar:dil", { detail: { lang: "en" } })); sesDuyur("Switched to English."); },
  });

  async function calis(id: string, ad: string) {
    const once = duyuruSayaci();
    const tamam = await calistir(id);
    // Bileşen kendi sonucunu duyurduysa ("B şıkkı işaretlendi. Soru 3…") genel onay mesajı eklenmez
    if (!tamam) duyur(t("{ad} şu an kullanılamıyor.", { ad }));
    else if (duyuruSayaci() === once) duyur(t("Anlaşıldı: {ad}.", { ad }));
  }

  /** Sabit sözlüğe uymayan cümleyi hızlı model yorumlar: o an geçerli bir komuta eşler ya da açık belgeye soru olarak iletir.
   *  Model yalnızca BURADA gönderilen komutlardan birini seçebilir; geri alınamaz komutlar listeye hiç girmez. */
  async function yorumla(metin: string): Promise<boolean> {
    if (!yorumVar) return false;
    const var_ = uygunIdler();
    const adaylar = komutlari(lang).filter((k) => var_.has(k.id) && !YORUM_DISI.has(k.id)).map((k) => ({ id: k.id, name: k.ad }));
    const sorabilir = soruVar();
    if (!adaylar.length && !sorabilir) return false;
    try {
      const r = await apiFetch("/api/voice/interpret", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: metin.slice(0, 300), commands: adaylar.slice(0, 80), can_ask: sorabilir }),
      });
      if (!r.ok) return false;
      const j: { action: string; id?: string; question?: string } = await r.json();
      const aday = adaylar.find((k) => k.id === j.id);
      if (j.action === "command" && aday) { await calis(aday.id, aday.name); return true; }
      if (j.action === "ask" && j.question) return await soruGonder(j.question);
    } catch {}
    return false;
  }

  async function isle(metin: string) {
    const s = esles(metin, uygunIdler(), lang);
    // 1) birebir sabit komut  2) serbest cümle (belge adı, "3. soruya git" …)  3) yaklaşık sabit komut  4) yapay zekâ yorumu
    if (s.durum === "ok" && s.skor >= 0.999) return calis(s.id, s.ad);
    if (await metinDene(metin)) return;
    if (s.durum === "ok") return calis(s.id, s.ad);
    if (s.durum === "belirsiz") duyur(t("Emin olamadım. {liste} demek istediniz? Lütfen tekrar söyleyin.", { liste: lang === "en" ? s.adaylar.join(" or ") : s.adaylar.map((a) => a + " mı").join(", ") }));
    else if (s.durum === "yok") {
      if (!(await yorumla(metin))) duyur(t("“{metin}” anlaşılamadı. Komutlar için “yardım” deyin.", { metin }));
    }
    else duyur(t("Ses algılanmadı. Tekrar deneyin."));
  }

  /** Bir kayıt al, sunucuda metne çevir. Hata/boşlukta kullanıcıya bildirip null döner. */
  async function kaydetVeCoz(ac: AbortController): Promise<string | null> {
    await bip(880, 110);   // "dinliyorum" işareti; kayıt bundan SONRA başlar, bip kayda karışmaz
    if (ac.signal.aborted) { duyur(t("Dinleme iptal edildi.")); return null; }
    setDurum("dinliyor");  // dinlerken canlı bölge güncellenmez: ekran okuyucu mikrofona konuşmasın
    const k = await kayitYap({ signal: ac.signal });
    if (k.neden === "iptal") { duyur(t("Dinleme iptal edildi.")); return null; }
    await bip(520, 110);   // "bitti" işareti
    if (!k.blob) { duyur(t("Ses algılanmadı. Tekrar deneyin.")); return null; }
    setDurum("isleniyor");
    const fd = new FormData();
    fd.append("audio", k.blob, `komut.${uzanti(k.blob.type)}`);
    fd.append("hints", JSON.stringify(ipuclari()));   // belge başlıkları gibi özel adlar: tanımayı iyileştirir
    const r = await apiFetch("/api/voice/transcribe", { method: "POST", body: fd });
    if (!r.ok) {
      if (r.status === 429) setKalan(0);
      duyur(await hataMesaji(r, t("Ses anlaşılamadı.")));
      return null;
    }
    const { text }: { text: string } = await r.json();
    setKalan((n) => (n === null ? n : Math.max(n - 1, 0)));
    setDuyulan(text);
    return text;
  }

  /** `otomatik`: "Hey Asistan" ile tetiklendi (düğmeye basılmadı). `metin`: uyandırma cümlesiyle aynı nefeste söylenen komut
   *  ("Hey Asistan, koyu tema"): bip ve ikinci kayıt beklenmeden doğrudan çalıştırılır (ek tanıma maliyeti yok). */
  async function dinle({ otomatik = false, metin: hazirMetin }: DinleSecenek = {}) {
    if (mesgul.current) { if (!otomatik) iptal.current?.abort(); return; }   // dinlerken tekrar basmak iptal eder
    mesgul.current = true;
    dinleyici.current?.durdur(); dinleyici.current = null;   // uyandırma dinleyicisi mikrofonu bıraksın
    konusmayiDurdur();
    bipHazirla();            // tıklama anında: tarayıcı sesi ancak böyle açar
    mikrofonuBildir();       // sesli okuma kendi sesini komut sanmasın diye duraklar
    setDuyulan("");
    const ac = new AbortController();
    iptal.current = ac;
    try {
      let metin: string | null;
      if (hazirMetin) {
        setDurum("isleniyor");   // dinleyiciyi geri açan etki, durum bosta'ya dönünce çalışır
        setDuyulan(hazirMetin);
        await bip(660, 90);      // "uyandım" işareti
        metin = hazirMetin;
      } else {
        if (otomatik) await bekle(300);
        metin = await kaydetVeCoz(ac);
      }
      if (metin === null) return;
      await isle(metin);

      // Takip konuşmaları (soru metni, evet/hayır, "hangisi?"): düğmeye yeniden basmadan mikrofon kendiliğinden açılır
      for (let tur = 0; tur < 3 && !ac.signal.aborted; tur++) {
        const d = dikteAl();
        if (!d) break;
        const okundu = duyur(d.istem);
        // Sesli yanıt açıksa istem bitene dek beklenir; değilse ekran okuyucu için süre, metin uzunluğuna göre
        if (sesliRef.current) await okundu; else await bekle(Math.min(6000, 1200 + d.istem.length * 65));
        const yanit = await kaydetVeCoz(ac);
        if (yanit === null) break;
        // Mikrofon istemin kendisini yakaladıysa yanıt sayma
        if (benzerlik(normalize(yanit), normalize(d.istem)) > 0.6) { duyur(t("Ses algılanmadı. Tekrar deneyin.")); break; }
        await d.uygula(yanit);
      }
    } catch (e) {
      duyur(e instanceof MikrofonHatasi ? e.message : t("Sesli komut çalışmadı. Lütfen tekrar deneyin."));
    } finally {
      dikteAl();             // yarım kalmış takip isteği sonraki komuta sızmasın
      mesgul.current = false;
      setDurum("bosta");
    }
  }

  dinleRef.current = dinle;
  if (!hazir) return null;
  const bitti = kalan === 0;
  return (
    <>
      <button type="button" data-tur="ses" onClick={() => dinle()} disabled={durum === "isleniyor" || bitti}
        className={`ses-btn${durum === "dinliyor" ? " dinliyor" : ""}`}>
        <span aria-hidden="true">🎤 </span>
        {bitti ? t("Sesli komut (günlük hak doldu)") : durum === "dinliyor" ? t("Dinleniyor, iptal") : durum === "isleniyor" ? t("Anlaşılıyor…") : t("Sesli komut")}
      </button>
      {uyandirmaVar && !bitti && !wakeBitti && (
        <button type="button" aria-pressed={uyanik} onClick={uyandirmaDegistir}>
          <span aria-hidden="true">👂 </span>{uyanik ? t("Sesle uyandırma: açık") : t("Sesle uyandırma: kapalı")}
        </button>
      )}
      {sesliVar && (
        <button type="button" aria-pressed={sesli} onClick={sesliDegistir}>
          <span aria-hidden="true">🔊 </span>{sesli ? t("Sesli yanıt: açık") : t("Sesli yanıt: kapalı")}
        </button>
      )}
      {/* Mikrofon açıkken HER ZAMAN görünen gösterge (gizlilik). Metin ekran okuyucuya okutulmaz: uyandırma dinleyicisini tetiklemesin */}
      {uyanik && uyandirmaVar && !bitti && !wakeBitti && (
        <span className="ses-canli" aria-hidden="true"><span className="ses-nokta" /> {t("Mikrofon açık")}</span>
      )}
      <button type="button" onClick={yardimAc}>{t("Komutlar")}</button>

      {/* Sonuç duyuruları: yalnızca dinleme BİTTİKTEN sonra güncellenir */}
      <div role="status" aria-live="polite" className="sr-only"><span key={duyuru.n}>{duyuru.metin}</span></div>
      {duyulan && <span className="ses-duyulan" aria-hidden="true">“{duyulan}”</span>}

      <dialog ref={dlg} aria-labelledby="ses-yardim-baslik" className="ses-dlg">
        <h2 id="ses-yardim-baslik" style={{ marginTop: 0 }}>{t("Sesli komutlar")}</h2>
        <p>{t("“Sesli komut” düğmesine basın, bip sesinden sonra komutu söyleyin. Konuşmanız bitince kendiliğinden algılanır; Esc ile iptal edebilirsiniz. Okuma sürerken düğmeye basarsanız okuma duraklar, devam için “devam et” deyin.")}</p>
        <ul>
          {yardim.map((k) => <li key={k.id}><strong>“{k.soyle}”</strong> — {k.ad}</li>)}
        </ul>
        <p className="hint">{t("Çalışma alanında bir belgeyi açmak için adını söylemeniz yeterli (ör. “staj raporu”); “ikinci belge” gibi sıra numarası da olur. Silme gibi geri alınamaz işlemlerde sizden “evet” demeniz istenir.")}</p>
        <p className="hint">{t("Komutları söylediğiniz dil, arayüz dilidir. Dili değiştirmek için üstteki dil seçiciyi ya da “İngilizceye geç” komutunu kullanın.")}</p>
        {uyandirmaVar && <p className="hint">{t("“Sesle uyandırma”yı açarsanız düğmeye basmadan “Hey Asistan” diyebilirsiniz; bip sesinden sonra komutunuzu söyleyin ya da aynı cümlede söyleyin (ör. “Hey Asistan, koyu tema”). Açıkken mikrofon sürekli dinlenir: yalnızca kısa konuşma parçaları uyandırma cümlesi aranmak üzere tanıma servisimize gönderilir, sessizlik ve uzun konuşma gönderilmez. “Dinlemeyi kapat” diyerek ya da düğmeyle kapatabilirsiniz. Sayfa açık olmalıdır.")}</p>}
        {sesliVar && <p className="hint">{t("“Sesli yanıt” açıkken sonuçlar ve cevaplar ayrıca sesli okunur. Ekran okuyucu kullanıyorsanız çift okuma olmaması için kapalı bırakın.")}</p>}
        {yorumVar && <p className="hint">{t("Komutu sabit ifadelerle söylemeseniz de anlaşılmaya çalışılır (ör. “ekran çok parlak”, “bu belgenin ana fikri ne?”). Silme ve çıkış gibi işlemler yalnızca sabit ifadeyle çalışır.")}</p>}
        {kalan !== null && <p className="hint">{t("Bugün kalan sesli komut hakkınız: {kalan}", { kalan })}</p>}
        <p className="hint">{t("Ses sunucumuzda saklanmaz; komutun anlaşılması için bir yapay zekâ konuşma tanıma servisine iletilir.")}{" "}
          {t("Ayrıntı:")} <Link href="/aydinlatma">{t("Aydınlatma Metni")}</Link>.</p>
        <form method="dialog"><button className="btn sec">{t("Kapat")}</button></form>
      </dialog>
    </>
  );
}
