/** Ham ses örneklerini 16 kHz, 16 bit, tek kanallı WAV'a çevirir. WAV her tarayıcıda MediaRecorder'sız üretilebilir ve
 *  sunucu (api/app/routers/voice.py → sniff) bu biçimi tanır. Saf TypeScript (DOM yok) → birim testle denenir. */

export const WAV_HZ = 16000;

/** Kaynak örnekleme hızından 16 kHz'e: her çıkış örneği, kapsadığı kaynak örneklerin ortalamasıdır (basit alçak geçiren). */
export function ornekle(girdi: Float32Array, kaynakHz: number, hedefHz = WAV_HZ): Float32Array {
  if (kaynakHz <= hedefHz) return girdi;
  const oran = kaynakHz / hedefHz;
  const n = Math.floor(girdi.length / oran);
  const cikti = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const bas = Math.floor(i * oran), son = Math.min(Math.floor((i + 1) * oran), girdi.length);
    let t = 0;
    for (let j = bas; j < son; j++) t += girdi[j];
    cikti[i] = son > bas ? t / (son - bas) : 0;
  }
  return cikti;
}

export function birlestir(parcalar: Float32Array[]): Float32Array {
  const toplam = parcalar.reduce((a, p) => a + p.length, 0);
  const out = new Float32Array(toplam);
  let o = 0;
  for (const p of parcalar) { out.set(p, o); o += p.length; }
  return out;
}

/** 44 baytlık RIFF başlığı + PCM16 little-endian veri. */
export function wavKodla(ornekler: Float32Array, hz = WAV_HZ): ArrayBuffer {
  const veri = ornekler.length * 2;
  const buf = new ArrayBuffer(44 + veri);
  const v = new DataView(buf);
  const yaz = (o: number, s: string) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  yaz(0, "RIFF"); v.setUint32(4, 36 + veri, true); yaz(8, "WAVE");
  yaz(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, hz, true); v.setUint32(28, hz * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  yaz(36, "data"); v.setUint32(40, veri, true);
  for (let i = 0; i < ornekler.length; i++) {
    const x = Math.max(-1, Math.min(1, ornekler[i]));
    v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true);
  }
  return buf;
}
