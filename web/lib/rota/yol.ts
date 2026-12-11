// Harita yol noktaları (saf). N aşama için yılan (zigzag) düzeninde noktalar üretir; N büyüdükçe aralık sıklaşır.
export type Nokta = { x: number; y: number };

/** N (1-200) nokta: genişlik W içinde satır başına en çok `sutun` nokta, satırlar sırayla sola/sağa akar. Sınırlar [pad, W-pad]. */
export function yolNoktalari(n: number, W = 640, sutun = 5, pad = 40, satirYuk = 90): { noktalar: Nokta[]; H: number } {
  const N = Math.max(1, Math.min(200, Math.floor(n)));
  const sut = Math.max(2, Math.min(sutun, N));
  const kullan = W - 2 * pad;
  const adim = sut > 1 ? kullan / (sut - 1) : 0;
  const noktalar: Nokta[] = [];
  for (let i = 0; i < N; i++) {
    const satir = Math.floor(i / sut);
    const k = i % sut;
    const x = pad + (satir % 2 === 0 ? k : sut - 1 - k) * adim;
    noktalar.push({ x: Math.round(x * 10) / 10, y: pad + satir * satirYuk });
  }
  const satirlar = Math.ceil(N / sut);
  return { noktalar, H: 2 * pad + (satirlar - 1) * satirYuk };
}

/** Noktaları yumuşak bir SVG yoluna çevirir (ardışık noktalar arası ikinci derece eğri). */
export function yolSvg(p: Nokta[]): string {
  if (!p.length) return "";
  let d = `M${p[0].x} ${p[0].y}`;
  for (let i = 1; i < p.length; i++) {
    const a = p[i - 1], b = p[i];
    d += a.y === b.y ? ` L${b.x} ${b.y}` : ` Q${a.x} ${(a.y + b.y) / 2} ${b.x} ${b.y}`;
  }
  return d;
}
