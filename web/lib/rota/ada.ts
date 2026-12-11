/** "Yüzen adalar" rota haritasının yerleşimi. SAF fonksiyonlar: bileşen (HaritaAdalar) yalnızca çizer, hesap burada ve testlidir.
 *  Düğüm 0 = başlangıç adası, 1..N = aşamalar, N+1 = bitiş adası. Yılan düzeni: tek numaralı satırlar ters yönde ilerler. */

export type AdaNokta = { x: number; y: number };

export const ADA = {
  ARALIK_X: 210,   // yan yana iki adanın halka merkezleri arası (çizim birimi)
  ARALIK_Y: 320,   // iki satır arası (üstteki adanın gövdesi ile alttaki adanın süsü/kristali çakışmasın)
  KENAR_X: 130,    // sol/sağ boşluk
  UST: 310,        // üst boşluk (rozet, BİTİŞ yazısı, kristal ve pırlantalar için)
  ALT: 250,        // alt boşluk (kaya gövdesi, gölge ve bitiş adasının altındaki BİTİŞ yazısı için)
  DALGA: 28,       // yolun dalgalı görünmesi için ± dikey sapma
} as const;

/** Bir satırdaki ada sayısı. `tercih` verilirse (ekran genişliğine göre, bkz. adaSatirTercihi) en çok o kadar ada yan yana dizilir;
 *  verilmezse küçük rotalarda tek satır, büyüklerde 4. */
export function adaSatirUzunlugu(dugum: number, tercih?: number): number {
  if (tercih === undefined) return dugum <= 5 ? Math.max(1, dugum) : 4;
  return Math.max(1, Math.min(dugum, Math.min(6, Math.max(2, Math.floor(tercih)))));
}

/** Harita kutusunun piksel genişliğine göre satır başına ada sayısı: ada çizimi çok küçülüp okunmaz olmasın (en az ~%60 ölçek),
 *  ama geniş ekranda da 6'dan fazla ada yan yana dizilmesin. Yatay kaydırma gerekmez, yükseklik aşama sayısıyla uzar. */
export function adaSatirTercihi(genislikPx: number): number {
  const g = Number.isFinite(genislikPx) && genislikPx > 0 ? genislikPx : 700;
  return Math.min(6, Math.max(2, Math.floor((g / 0.6 - 2 * ADA.KENAR_X) / ADA.ARALIK_X) + 1));
}

export function adaYerlesimi(asamaSayisi: number, satirTercihi?: number) {
  const n = Math.max(0, Math.floor(asamaSayisi));
  const dugum = n + 2;
  const w = adaSatirUzunlugu(dugum, satirTercihi);
  const noktalar: AdaNokta[] = [];
  for (let i = 0; i < dugum; i++) {
    const satir = Math.floor(i / w), sutun = i % w;
    const c = satir % 2 === 0 ? sutun : w - 1 - sutun;
    noktalar.push({ x: ADA.KENAR_X + c * ADA.ARALIK_X, y: ADA.UST + satir * ADA.ARALIK_Y + Math.sin(i * 1.25) * ADA.DALGA });
  }
  const satirSayisi = Math.ceil(dugum / w);
  return {
    noktalar,
    satirUzunlugu: w,
    genislik: 2 * ADA.KENAR_X + (Math.min(w, dugum) - 1) * ADA.ARALIK_X,
    yukseklik: ADA.UST + (satirSayisi - 1) * ADA.ARALIK_Y + ADA.DALGA + ADA.ALT,
  };
}

/** p[bas] → p[son] arasını yumuşak (Catmull-Rom → kübik Bézier) bir yol olarak verir. Her parça kendi "M" ile başlar;
 *  denetim noktaları TÜM nokta listesinden hesaplanır, bu yüzden yolu ikiye bölmek (yürünen / kalan) eğriyi değiştirmez. */
export function yumusakYol(p: AdaNokta[], bas = 0, son = p.length - 1): string {
  const f = (v: number) => v.toFixed(1);
  const parcalar: string[] = [];
  for (let i = Math.max(0, bas); i < Math.min(son, p.length - 1); i++) {
    const p0 = p[i - 1] ?? p[i], p1 = p[i], p2 = p[i + 1], p3 = p[i + 2] ?? p[i + 1];
    parcalar.push(
      `M${f(p1.x)} ${f(p1.y)} C${f(p1.x + (p2.x - p0.x) / 6)} ${f(p1.y + (p2.y - p0.y) / 6)} ${f(p2.x - (p3.x - p1.x) / 6)} ${f(p2.y - (p3.y - p1.y) / 6)} ${f(p2.x)} ${f(p2.y)}`);
  }
  return parcalar.join(" ");
}

/** Deterministik küçük karma: aynı ada her çizimde aynı süsü alır (rastgelelik yok, titreme yok). */
export function adaKarma(i: number): number {
  let h = Math.imul(i + 1, 0x9e3779b1) >>> 0;
  h ^= h >>> 15; h = Math.imul(h, 0x85ebca77) >>> 0;
  h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae3d) >>> 0;
  return (h ^ (h >>> 16)) >>> 0;
}

/* ───────── İlerlemeye göre zenginlik: efektler ADIM SAYISINA DEĞİL, başlangıçtan bitişe oranına bağlıdır ───────── */

/** 0 = başlangıç adası (sade, sönük), 1 = bitiş adası (en zengin). Aşama sayısı 3 de olsa 40 da olsa aynı ölçeğe oturur. */
export function adaZenginlik(i: number, asamaSayisi: number): number {
  const son = Math.max(1, Math.floor(asamaSayisi) + 1);
  return Math.min(1, Math.max(0, i / son));
}

/** Zenginlik oranına göre ada başına efekt miktarları. */
export function adaSusler(r: number) {
  return {
    elmas: r < 0.3 ? 0 : r < 0.55 ? 1 : r < 0.8 ? 2 : 3,     // havada süzülen pırlantalar
    parilti: Math.round(r * 5),                                 // yanıp sönen yıldız parıltıları
    tabanKristal: r > 0.65 ? 2 : r > 0.35 ? 1 : 0,             // adanın kenarında büyüyen kristal kümeleri
    isin: r > 0.7,                                              // ada üstünde ışık huzmesi
    dekor: r < 0.3 ? [1, 2] : r < 0.65 ? [2, 3] : [0, 3],       // süs havuzu: taş → mabet/kemer → kristal/kemer
  };
}

function hexRgb(h: string): number[] { return [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); }
export function karistir(a: string, b: string, t: number): string {
  const x = hexRgb(a), y = hexRgb(b), k = Math.min(1, Math.max(0, t));
  return "#" + x.map((v, i) => Math.round(v + (y[i] - v) * k).toString(16).padStart(2, "0")).join("");
}
/** Yolun ve ışıltının rengi: camgöbeği → mavi-mor → altın. */
export function ilerlemeRengi(r: number): string {
  return r < 0.5 ? karistir("#67e8f9", "#8ab4ff", r * 2) : karistir("#8ab4ff", "#ffd666", (r - 0.5) * 2);
}

/** Yol boyunca akan enerji noktalarının sayısı ve tur süresi (yol uzadıkça nokta sayısı artar, hız sabit kalır). */
export function yolDarbeleri(p: AdaNokta[]): { sayi: number; sure: number } {
  let uzun = 0;
  for (let i = 1; i < p.length; i++) uzun += Math.hypot(p[i].x - p[i - 1].x, p[i].y - p[i - 1].y) * 1.12;
  return { sayi: Math.min(8, Math.max(2, Math.round(uzun / 650))), sure: Math.max(6, Math.round(uzun / 85)) };
}
