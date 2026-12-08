/** Sürekli dinlemede konuşma parçalarını (klipleri) ayıklar. Saf mantık (mikrofon/DOM yok) → birim testle denenir.
 *  Her ses parçası (≈85 ms) `besle` ile verilir; bir konuşma bitince `onKlip` çağrılır.
 *  Amaç MALİYET: yalnızca uyandırma cümlesi uzunluğundaki (kısa) konuşmalar sunucuya gider; uzun konuşma
 *  (sohbet, televizyon, ders anlatımı) ve gürültü hiç gönderilmez. */

export type KlipAyar = {
  minMs: number;          // bundan kısa konuşma gönderilmez (öksürük, tıkırtı)
  maxMs: number;          // bundan uzun konuşma gönderilmez (uyandırma cümlesi değil)
  sessizlikMs: number;    // konuşma bitişi için gereken sessizlik
  onSeslerMs: number;     // konuşma başlamadan önceki kısım da klibe alınır (\"hey\" kesilmesin)
  taban: number;          // en düşük ses eşiği (RMS)
  carpan: number;         // ortam gürültüsünün kaç katı üstü konuşma sayılır
};

export const VARSAYILAN: KlipAyar = { minMs: 350, maxMs: 4500, sessizlikMs: 700, onSeslerMs: 400, taban: 0.015, carpan: 3 };

export class KlipYakalayici {
  private durum: "bekle" | "konusuyor" | "uzun" = "bekle";
  private gurultu = 0.005;
  private onSes: { s: Float32Array; ms: number }[] = [];
  private onSesMs = 0;
  private klip: Float32Array[] = [];
  private klipMs = 0;          // klipteki toplam süre (ön ses + konuşma + sessizlik kuyruğu)
  private konusmaMs = 0;       // sessizlik kuyruğu hariç konuşma süresi
  private sessizMs = 0;
  private ardisik = 0;

  constructor(private onKlip: (ornekler: Float32Array[], konusmaMs: number) => void, private ayar: KlipAyar = VARSAYILAN) {}

  /** Eşik: ortam gürültüsünün `carpan` katı, en az `taban`. */
  get esik(): number { return Math.max(this.ayar.taban, this.gurultu * this.ayar.carpan); }

  /** Dışarıdan duraklatma/dönüş (ör. sesli yanıt çalarken): yarım kalan her şeyi atar. */
  sifirla(): void {
    this.durum = "bekle"; this.onSes = []; this.onSesMs = 0; this.klip = []; this.klipMs = 0;
    this.konusmaMs = 0; this.sessizMs = 0; this.ardisik = 0;
  }

  besle(parca: Float32Array, ms: number): void {
    let toplam = 0;
    for (let i = 0; i < parca.length; i++) toplam += parca[i] * parca[i];
    const rms = Math.sqrt(toplam / Math.max(parca.length, 1));
    const yuksek = rms > this.esik;
    const a = this.ayar;

    if (this.durum === "bekle") {
      if (!yuksek) {
        this.gurultu = 0.95 * this.gurultu + 0.05 * rms;   // ortam gürültüsüne yavaşça uyum
        this.ardisik = 0;
      } else this.ardisik++;
      // Ön ses halkası (konuşma henüz kesinleşmedi)
      this.onSes.push({ s: parca, ms }); this.onSesMs += ms;
      while (this.onSesMs - (this.onSes[0]?.ms ?? 0) >= a.onSeslerMs && this.onSes.length > 1) this.onSesMs -= this.onSes.shift()!.ms;
      if (this.ardisik >= 2) {   // 2 ardışık yüksek parça: tek seferlik tıkırtı konuşma sayılmaz
        this.durum = "konusuyor";
        this.klip = this.onSes.map((p) => p.s); this.klipMs = this.onSesMs;
        this.konusmaMs = ms * this.ardisik; this.sessizMs = 0;
        this.onSes = []; this.onSesMs = 0;
      }
      return;
    }

    if (this.durum === "uzun") {   // uzun konuşma: gönderilmez; sessizlik gelince yeniden hazır
      // Kalıcı yeni bir ortam gürültüsü (vantilatör, müzik) sonsuza dek "uzun konuşma" sayılmasın: eşik yavaşça yükselir
      this.gurultu = 0.98 * this.gurultu + 0.02 * Math.min(rms, this.esik * 1.5);
      if (yuksek) this.sessizMs = 0; else if ((this.sessizMs += ms) >= a.sessizlikMs) this.sifirla();
      return;
    }

    // konuşuyor
    this.klip.push(parca); this.klipMs += ms;
    if (yuksek) { this.konusmaMs += this.sessizMs + ms; this.sessizMs = 0; } else this.sessizMs += ms;
    if (this.klipMs > a.maxMs + a.onSeslerMs) {   // uyandırma cümlesi için fazla uzun
      this.klip = []; this.durum = "uzun"; this.sessizMs = yuksek ? 0 : this.sessizMs;
      return;
    }
    if (this.sessizMs >= a.sessizlikMs) {
      const k = this.klip, s = this.konusmaMs;
      this.sifirla();
      if (s >= a.minMs) this.onKlip(k, s);
    }
  }
}

/** Dakikada en çok `n` klip: gürültülü ortamda (ör. sürekli konuşma) maliyeti sınırlar. */
export class HizSiniri {
  private zamanlar: number[] = [];
  constructor(private n: number, private pencereMs = 60_000) {}
  izinVar(simdi = Date.now()): boolean {
    this.zamanlar = this.zamanlar.filter((t) => simdi - t < this.pencereMs);
    if (this.zamanlar.length >= this.n) return false;
    this.zamanlar.push(simdi);
    return true;
  }
}
