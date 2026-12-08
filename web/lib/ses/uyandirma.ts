import { normalize } from "./komutlar";
import { HizSiniri, KlipYakalayici } from "./klipYakalayici";
import { birlestir, ornekle, wavKodla } from "./wav";

/** "Hey Asistan" uyandırma. Ek kurulum, indirme ya da tarayıcıya özel servis YOK: mevcut sesli komut altyapısıyla aynı
 *  yol kullanılır (tarayıcı mikrofonu → sunucuda tanıma), bu yüzden Chrome, Edge, Brave, Opera, Firefox ve Safari'de
 *  aynı çalışır.
 *
 *  Sürekli dinleme nasıl ucuz tutulur: mikrofon tarayıcıda dinlenir, yalnızca KISA konuşma parçaları (uyandırma cümlesi
 *  uzunluğunda) WAV olarak sunucuya gider (/api/voice/wake); sessizlik, gürültü ve uzun konuşma hiç gönderilmez, dakikada
 *  en çok N klip gider (HizSiniri), sunucuda ayrıca günlük sınır vardır. Uyandırma cümlesi yakalanınca komut bilinen
 *  akışla alınır (bip → kayıt → tanıma) ya da cümlenin devamı (\"hey asistan, koyu tema\") doğrudan kullanılır. */

// Tanıyıcının "hey asistan" için ürettiği yaygın yazımlar (normalize edilmiş metin üzerinde)
const UYANDIRMA = /\b(?:hey+|hay|ey|hei|he|hi)\s*(?:a\s?sist[ae]n(?:t|im|a)?|assistant)\b/;

/** Metinde uyandırma cümlesi var mı? `kalan`: uyandırmadan sonra söylenen kısım (aynı nefeste verilen komut). */
export function uyandirmaEslesir(metin: string): { eslesti: boolean; kalan: string } {
  const n = normalize(metin);
  const m = UYANDIRMA.exec(n);
  if (!m) return { eslesti: false, kalan: "" };
  return { eslesti: true, kalan: n.slice(m.index + m[0].length).trim() };
}

type AC = typeof AudioContext;
function ses(): AC | null {
  if (typeof window === "undefined") return null;
  return window.AudioContext || (window as unknown as { webkitAudioContext?: AC }).webkitAudioContext || null;
}

export function uyandirmaDesteklenir(): boolean {
  return typeof window !== "undefined" && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia && ses() !== null;
}

export type UyandirmaHatasi = "izin" | "yok" | "diger";

export type UyandirmaSecenek = {
  onKlip: (wav: Blob) => void;                 // kısa bir konuşma yakalandı (uyandırma adayı)
  onHata?: (h: UyandirmaHatasi) => void;       // dinleme başlatılamadı: dinleyici kapanır
  dakikadaMax?: number;                        // dakikada sunucuya gidecek en çok klip
};

export type UyandirmaDinleyici = {
  durdur: () => void;                          // mikrofonu bırakır
  askiya: (a: boolean) => void;                // geçici sustur (ör. sesli yanıt çalarken kendini duymasın)
};

export function uyandirmaBaslat(o: UyandirmaSecenek): UyandirmaDinleyici {
  let acik = true, askida = false;
  let akim: MediaStream | null = null;
  let ctx: AudioContext | null = null;
  let dugum: ScriptProcessorNode | null = null;
  let kaynak: MediaStreamAudioSourceNode | null = null;
  const hiz = new HizSiniri(o.dakikadaMax ?? 10);

  const yak = new KlipYakalayici((parcalar) => {
    if (!acik || !ctx || !hiz.izinVar()) return;
    const pcm = ornekle(birlestir(parcalar), ctx.sampleRate);
    o.onKlip(new Blob([wavKodla(pcm)], { type: "audio/wav" }));
  });

  const kapat = () => {
    acik = false;
    window.removeEventListener("pointerdown", surdur);
    window.removeEventListener("keydown", surdur);
    try { if (dugum) dugum.onaudioprocess = null; kaynak?.disconnect(); dugum?.disconnect(); } catch {}
    akim?.getTracks().forEach((t) => t.stop());
    ctx?.close().catch(() => {});
    akim = null; ctx = null; dugum = null; kaynak = null;
  };
  // Sayfa yenilenince tarayıcı sesi bir kullanıcı etkileşimine kadar askıda tutabilir: ilk tıklama/tuşta sürdür
  function surdur() { if (ctx && ctx.state !== "running") void ctx.resume().catch(() => {}); }

  (async () => {
    const AC = ses();
    if (!AC) { o.onHata?.("diger"); return; }
    try {
      akim = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
    } catch (e) {
      const ad = (e as DOMException).name;
      kapat();
      o.onHata?.(ad === "NotAllowedError" || ad === "SecurityError" ? "izin" : ad === "NotFoundError" || ad === "OverconstrainedError" ? "yok" : "diger");
      return;
    }
    if (!acik) { akim.getTracks().forEach((t) => t.stop()); return; }
    ctx = new AC();
    try { await ctx.resume(); } catch {}
    if (!acik) return;
    window.addEventListener("pointerdown", surdur);
    window.addEventListener("keydown", surdur);
    kaynak = ctx.createMediaStreamSource(akim);
    // ScriptProcessor "eski" sayılır ama her tarayıcıda çalışır ve dosya/derleme gerektirmez (AudioWorklet ayrı dosya ister)
    dugum = ctx.createScriptProcessor(4096, 1, 1);
    const hz = ctx.sampleRate;
    dugum.onaudioprocess = (e) => {
      if (!acik || askida) return;
      const d = e.inputBuffer.getChannelData(0);
      yak.besle(new Float32Array(d), (d.length / hz) * 1000);   // kopya: tarayıcı tamponu yeniden kullanır
    };
    kaynak.connect(dugum);
    dugum.connect(ctx.destination);   // çıkış tamponu boş bırakılır (sessiz); bağlanmazsa bazı tarayıcılar çalıştırmaz
  })();

  return {
    durdur: kapat,
    askiya: (a) => { askida = a; if (a) yak.sifirla(); },
  };
}
