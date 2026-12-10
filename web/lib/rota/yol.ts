/** Rota haritasının yol noktaları. SAF fonksiyon: hem 2D (SVG) hem 3D (three.js) harita aynı yerleşimi kullanır.
 *  N (kullanıcının seçtiği aşama sayısı) kadar nokta, yılan (boustrophedon) düzeninde üretilir; satır uzunluğu N'e göre ölçeklenir. */

export type Nokta = { x: number; y: number; z: number };

export const ARALIK = 2.2;          // iki ada arası mesafe (dünya birimi)

/** Bir satırdaki ada sayısı: küçük rotalarda 3-4, büyüklerde en çok 10 (harita çok uzamasın). */
export function satirUzunlugu(n: number): number {
  return Math.max(3, Math.min(10, Math.ceil(Math.sqrt(Math.max(1, n) * 1.6))));
}

export function yolNoktalari(n: number): Nokta[] {
  const sayi = Math.max(0, Math.floor(n));
  const w = satirUzunlugu(sayi);
  const out: Nokta[] = [];
  for (let i = 0; i < sayi; i++) {
    const satir = Math.floor(i / w);
    const sutun = i % w;
    const x = satir % 2 === 0 ? sutun : w - 1 - sutun;                 // yılan: tek satırlar ters yönde
    out.push({ x: x * ARALIK, z: satir * ARALIK * 1.25, y: Math.sin(i * 0.9) * 0.18 });
  }
  return out;
}

/** Noktaları orijin ortada olacak şekilde kaydırır (kamera/viewBox için) ve sınırları verir. */
export function sinirlar(p: Nokta[]) {
  if (!p.length) return { minX: 0, maxX: 0, minZ: 0, maxZ: 0, genislik: 0, derinlik: 0 };
  const xs = p.map((q) => q.x), zs = p.map((q) => q.z);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minZ = Math.min(...zs), maxZ = Math.max(...zs);
  return { minX, maxX, minZ, maxZ, genislik: maxX - minX, derinlik: maxZ - minZ };
}
