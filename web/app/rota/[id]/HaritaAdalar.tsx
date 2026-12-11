"use client";
// "Yüzen adalar" rota haritası. Her aşama bir ada, yol parlayan bir şerit, karakter aşamalar arasında yürür.
// ZENGİNLEŞME: efektler adım sayısına değil başlangıçtan bitişe olan ORANA (0→1) bağlıdır (lib/rota/ada.ts: adaZenginlik).
//   Başlangıç adası sade ve sönüktür; sona yaklaştıkça adalar renklenir, kristal/pırlanta/parıltı/ışık huzmesi artar,
//   yol camgöbeğinden altına döner ve kalınlaşır. Kullanıcı 3 aşama da girse 40 da girse aynı ölçek otomatik uygulanır.
// Tek parça SVG: dış görsel/model dosyası yok; adalar <use> ile tek tanımdan çoğaltılır. Erişilebilir bilgi AsamaListesi'ndedir.
import { memo, useEffect, useMemo, useRef, useState } from "react";
import { useT } from "@/lib/i18n/client";
import { ASAMA_AD } from "@/lib/rota/gorev";
import { adaKarma, adaSatirTercihi, adaSusler, adaYerlesimi, adaZenginlik, ilerlemeRengi, karistir, yolDarbeleri, yumusakYol } from "@/lib/rota/ada";
import type { AsamaOzet } from "@/lib/rota/api";
import type { HaritaProps } from "./Harita2B";

// Harita her temada koyu bir "gece gökyüzü" sahnesidir; renkler bilerek tema değişkenlerinden bağımsızdır.
const RENK = { acik: "#67e8f9", bitti: "#34d399", kacirildi: "#fb7185", tekrar: "#a78bfa", altin: "#ffd666" } as const;
const ELMAS_YERI = [[-76, -108], [78, -120], [0, -192]] as const;
const PARILTI_YERI = [[-92, -44], [94, -34], [-52, -124], [58, -98], [0, -176]] as const;

function durumRengi(a: AsamaOzet): string {
  if (a.status === "done") return RENK.bitti;
  if (a.status === "missed") return RENK.kacirildi;
  return a.kind === "retention" ? RENK.tekrar : RENK.acik;
}

/** Ortak çizimler: bir kez tanımlanır, <use> ile her adada yeniden kullanılır. */
const Tanimlar = memo(function Tanimlar() {
  return (
    <defs>
      <linearGradient id="ada-cim" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8ddc6c" /><stop offset="1" stopColor="#3b8b47" /></linearGradient>
      <linearGradient id="ada-kaya" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8c9298" /><stop offset=".5" stopColor="#5a6068" /><stop offset="1" stopColor="#2e3238" /></linearGradient>
      <linearGradient id="ada-kaya2" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#3e434a" /><stop offset="1" stopColor="#23272c" /></linearGradient>
      <linearGradient id="ada-kristal" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#d2fbff" /><stop offset=".5" stopColor="#5ad4f5" /><stop offset="1" stopColor="#7c8cff" /></linearGradient>
      <linearGradient id="ada-kristal-buyuk" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#f3feff" /><stop offset=".45" stopColor="#8fe3ff" /><stop offset="1" stopColor="#b39cff" /></linearGradient>
      <linearGradient id="ada-isik" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stopColor="#ffe9a0" stopOpacity=".7" /><stop offset="1" stopColor="#ffe9a0" stopOpacity="0" /></linearGradient>
      <linearGradient id="ada-huzme" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stopColor="#fff1b8" stopOpacity=".55" /><stop offset="1" stopColor="#fff1b8" stopOpacity="0" /></linearGradient>
      <radialGradient id="ada-golge"><stop offset="0" stopColor="#000" stopOpacity=".5" /><stop offset="1" stopColor="#000" stopOpacity="0" /></radialGradient>
      <radialGradient id="ada-aura-c"><stop offset="0" stopColor="#67e8f9" stopOpacity=".5" /><stop offset="1" stopColor="#67e8f9" stopOpacity="0" /></radialGradient>
      <radialGradient id="ada-aura-g"><stop offset="0" stopColor="#ffd666" stopOpacity=".6" /><stop offset="1" stopColor="#ffd666" stopOpacity="0" /></radialGradient>
      <path id="ada-yildiz" d="M0 -9 Q1.5 -1.5 9 0 Q1.5 1.5 0 9 Q-1.5 1.5 -9 0 Q-1.5 -1.5 0 -9Z" />

      {/* Ada gövdesi: gölge, kaya, çimen üst yüzey, taş plakalar. Halka merkezi (0,0). */}
      <g id="ada-govde">
        <ellipse cy={150} rx={78} ry={13} fill="url(#ada-golge)" />
        <path d="M-88 8 L-82 30 L-72 58 L-54 76 L-32 86 L-12 112 L8 98 L32 86 L58 72 L74 48 L88 16 L86 6 Z" fill="url(#ada-kaya)" />
        <path d="M-12 112 L8 98 L32 86 L58 72 L74 48 L88 16 L40 36 L-30 40 L-20 70 Z" fill="url(#ada-kaya2)" opacity={0.55} />
        <path d="M-46 44 L-38 62 L-44 76 M22 52 L16 70 L24 84" stroke="#23272c" strokeWidth={2} fill="none" opacity={0.6} strokeLinecap="round" />
        <path d="M-84 4 L-40 -30 L20 -40 L80 -14 L86 10 L40 36 L-30 40 L-78 24 Z" fill="url(#ada-cim)" stroke="#3b8b47" strokeWidth={8} strokeLinejoin="round" />
        <path d="M-84 4 L-40 -30 L20 -40 L80 -14 L86 10" fill="none" stroke="#b6f08e" strokeOpacity={0.55} strokeWidth={2} strokeLinejoin="round" />
        <g fill="#9ca3a9" opacity={0.55}>
          <rect x={-62} y={6} width={22} height={11} rx={3} transform="rotate(-8 -51 11)" />
          <rect x={36} y={14} width={24} height={11} rx={3} transform="rotate(6 48 19)" />
          <rect x={-10} y={-28} width={20} height={10} rx={3} />
          <rect x={-36} y={22} width={18} height={9} rx={3} />
        </g>
        <g fill="#b6f08e"><circle cx={-66} cy={-4} r={2.4} /><circle cx={60} cy={-4} r={2.2} /><circle cx={22} cy={30} r={2.4} /><circle cx={-20} cy={-20} r={2} /></g>
      </g>
      {/* Karartma: başlangıca yakın adalar soluk görünür; üstüne bu siluet düşük opaklıkla çizilir (sona doğru kalkar) */}
      <g id="ada-siluet" fill="#0a1118">
        <path d="M-88 8 L-82 30 L-72 58 L-54 76 L-32 86 L-12 112 L8 98 L32 86 L58 72 L74 48 L88 16 L86 6 Z" />
        <path d="M-84 4 L-40 -30 L20 -40 L80 -14 L86 10 L40 36 L-30 40 L-78 24 Z" stroke="#0a1118" strokeWidth={8} strokeLinejoin="round" />
      </g>
      {/* Parlayan rünler: ilerledikçe daha parlak */}
      <g id="ada-runlar" stroke="#6df0ff" strokeWidth={2.4} fill="none" strokeLinecap="round" strokeLinejoin="round">
        <path d="M-58 52 l6 10 l-6 8" /><path d="M-8 66 v14 m-5 -9 l5 -5 l5 5" /><path d="M42 56 l8 6 l-8 8" />
      </g>

      {/* Süsler (sağ arka köşe; aynalamak için scale(-1 1) kullanılır) */}
      <g id="ada-d0">
        <circle cx={40} cy={-34} r={46} fill="url(#ada-aura-c)" />
        <path d="M30 -18 L24 -50 L34 -80 L44 -50 L42 -18Z" fill="url(#ada-kristal)" stroke="#e6fdff" strokeWidth={1.5} strokeLinejoin="round" />
        <path d="M34 -80 L34 -18" stroke="#fff" strokeOpacity={0.5} />
        <path d="M46 -16 L50 -40 L58 -58 L64 -38 L62 -16Z" fill="url(#ada-kristal)" stroke="#e6fdff" strokeWidth={1.3} strokeLinejoin="round" />
        <path d="M16 -14 L12 -30 L20 -44 L26 -28 L26 -14Z" fill="url(#ada-kristal)" stroke="#e6fdff" strokeWidth={1.3} strokeLinejoin="round" />
      </g>
      <g id="ada-d1">
        <circle cx={40} cy={-34} r={34} fill="url(#ada-aura-c)" opacity={0.5} />
        <path d="M24 -10 L24 -48 Q24 -60 34 -60 Q44 -60 44 -48 L44 -10Z" fill="#7b8189" stroke="#4b5057" strokeWidth={2} strokeLinejoin="round" />
        <path d="M52 -8 L52 -34 Q52 -43 59 -43 Q66 -43 66 -34 L66 -8Z" fill="#6a7077" stroke="#4b5057" strokeWidth={2} strokeLinejoin="round" />
        <path d="M34 -46 v14 m-4 -8 l4 -4 l4 4" stroke="#6df0ff" strokeWidth={2.2} fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </g>
      <g id="ada-d2">
        <circle cx={42} cy={-26} r={30} fill="url(#ada-aura-g)" opacity={0.6} />
        <rect x={22} y={-44} width={40} height={34} rx={3} fill="#8d939a" stroke="#4b5057" strokeWidth={2} />
        <path d="M16 -44 L42 -66 L68 -44Z" fill="#6c7279" stroke="#4b5057" strokeWidth={2} strokeLinejoin="round" />
        <rect x={36} y={-36} width={12} height={22} rx={6} fill="#ffc15a" />
      </g>
      <g id="ada-d3">
        <path d="M30 -10 V-52 Q30 -70 46 -70 Q62 -70 62 -52 V-10Z" fill="#a78bfa" opacity={0.4} />
        <path d="M24 -8 V-52 Q24 -78 46 -78 Q68 -78 68 -52 V-8" fill="none" stroke="#8d939a" strokeWidth={11} strokeLinecap="round" />
        <circle cx={46} cy={-80} r={3} fill="#6df0ff" />
        <path d="M46 -66 v10 m-4 -6 l4 -4 l4 4" stroke="#c4b5fd" strokeWidth={2} fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </g>
      {/* Adanın kenarında büyüyen küçük kristal kümesi */}
      <g id="ada-kc">
        <circle cy={-14} r={26} fill="url(#ada-aura-c)" />
        <path d="M-8 4 L-12 -14 L-4 -34 L2 -14 L0 4Z" fill="url(#ada-kristal)" stroke="#e6fdff" strokeWidth={1.2} strokeLinejoin="round" />
        <path d="M2 6 L6 -10 L14 -24 L18 -8 L14 6Z" fill="url(#ada-kristal)" stroke="#e6fdff" strokeWidth={1.2} strokeLinejoin="round" />
      </g>
      {/* Pırlanta */}
      <g id="ada-elmas">
        <circle r={22} fill="url(#ada-aura-c)" />
        <path d="M-12 -6 L-7 -14 H7 L12 -6 L0 14Z" fill="url(#ada-kristal-buyuk)" stroke="#fff" strokeWidth={1.2} strokeLinejoin="round" />
        <path d="M-12 -6 H12 M-7 -14 L-3 -6 L0 14 L3 -6 L7 -14 M-3 -6 L0 -14 L3 -6" stroke="#fff" strokeOpacity={0.65} fill="none" strokeWidth={1} strokeLinejoin="round" />
      </g>

      {/* Başlangıç: kitaplı taş kemer */}
      <g id="ada-baslangic">
        <circle cx={-58} cy={-40} r={64} fill="url(#ada-aura-c)" opacity={0.6} />
        <path d="M-84 -6 V-60 Q-84 -94 -58 -94 Q-32 -94 -32 -60 V-6" fill="none" stroke="#97a0a8" strokeWidth={12} strokeLinecap="round" />
        <path d="M-77 -8 V-60 Q-77 -87 -58 -87 Q-39 -87 -39 -60 V-8Z" fill="#35d6f0" opacity={0.3} />
        <circle cx={-58} cy={-95} r={3} fill="#6df0ff" />
        <rect x={-76} y={-14} width={36} height={10} rx={3} fill="#8d939a" />
        <path d="M-72 -17 Q-65 -26 -58 -20 V-9 Q-65 -14 -72 -11Z" fill="#fdf6e3" />
        <path d="M-58 -20 Q-51 -26 -44 -17 V-11 Q-51 -14 -58 -9Z" fill="#efe3c7" />
        <path d="M-58 -20 V-9" stroke="#b79d6b" strokeWidth={1} />
      </g>

      {/* Bitiş: büyük kristal, kupa, merdiven */}
      <g id="ada-bitis">
        <g fill="#8d939a" stroke="#4b5057" strokeWidth={1.5} strokeLinejoin="round"><path d="M-28 -2 L-54 -8 L-54 -16 L-28 -10Z" /><path d="M-24 -10 L-48 -16 L-48 -24 L-24 -18Z" /></g>
        <path d="M-44 -6 L-34 -48 L-10 -68 L12 -60 L36 -46 L48 -6Z" fill="url(#ada-kaya)" stroke="#4b5057" strokeWidth={2} strokeLinejoin="round" />
        <path d="M-34 -30 L-52 -52 L-44 -22Z M34 -30 L52 -56 L56 -22Z" fill="url(#ada-kristal)" stroke="#e6fdff" strokeWidth={1.3} strokeLinejoin="round" />
        <path d="M64 -22 L70 -50 L80 -70 L90 -48 L88 -22Z" fill="url(#ada-kristal)" stroke="#e6fdff" strokeWidth={1.3} strokeLinejoin="round" />
        <path d="M0 -152 L21 -118 L17 -56 L0 -44 L-17 -56 L-21 -118Z" fill="url(#ada-kristal-buyuk)" stroke="#f4feff" strokeWidth={2} strokeLinejoin="round" />
        <path d="M0 -152 L0 -44 M-21 -118 L0 -100 L21 -118" stroke="#fff" strokeOpacity={0.5} fill="none" strokeLinejoin="round" />
        <g transform="translate(-66 -16)">
          <rect x={-9} y={-4} width={18} height={5} rx={2} fill="#a56a2a" />
          <rect x={-2} y={-12} width={4} height={8} fill="#e0a526" />
          <path d="M-11 -38 H11 V-26 Q11 -14 0 -12 Q-11 -14 -11 -26Z" fill="#ffc83d" stroke="#b98400" strokeWidth={1.5} strokeLinejoin="round" />
          <path d="M-11 -34 Q-20 -34 -17 -26 Q-15 -21 -10 -21 M11 -34 Q20 -34 17 -26 Q15 -21 10 -21" stroke="#ffc83d" strokeWidth={3} fill="none" strokeLinecap="round" />
        </g>
      </g>
      {/* Bitiş ışınları: 8 ince kama, yavaşça döner */}
      <g id="ada-isinlar" fill="#fff1b8">
        {Array.from({ length: 8 }, (_, k) => <path key={k} d="M0 0 L-9 -115 L9 -115Z" transform={`rotate(${k * 45})`} />)}
      </g>

      <g id="ada-bulut" fill="#f2f7fb">
        <circle cx={0} cy={0} r={15} /><circle cx={20} cy={-7} r={19} /><circle cx={44} cy={1} r={14} /><rect x={-14} y={2} width={72} height={13} rx={6.5} />
        <rect x={-6} y={8} width={60} height={7} rx={3.5} fill="#cfdde8" opacity={0.7} />
      </g>
      <g id="ada-tas" fill="#6b7178" stroke="#3e434a" strokeWidth={1.2} strokeLinejoin="round">
        <path d="M0 0 L11 -4 L15 6 L5 11Z" /><path d="M-22 14 L-14 10 L-9 18 L-18 22Z" /><path d="M18 24 L25 21 L28 29 L20 32Z" />
      </g>
    </defs>
  );
});

function KarakterCizim({ yuruyor }: { yuruyor: boolean }) {
  return (
    <g className={yuruyor ? "ada-yuruyor" : undefined}>
      <ellipse cy={3} rx={18} ry={5.5} fill="#000" opacity={0.35} />
      <rect x={-24} y={-64} width={15} height={30} rx={6} fill="#a8652b" stroke="#6e3f17" strokeWidth={1.5} />
      <rect x={-10} y={-26} width={8} height={22} rx={3.5} fill="#33405c" />
      <rect x={3} y={-26} width={8} height={22} rx={3.5} fill="#33405c" />
      <ellipse cx={-7} cy={-2} rx={8} ry={4.5} fill="#4a3426" />
      <ellipse cx={8} cy={-2} rx={8} ry={4.5} fill="#4a3426" />
      <rect x={-15} y={-66} width={30} height={44} rx={11} fill="#c97c3f" stroke="#8a4f22" strokeWidth={1.5} />
      <path d="M-5 -66 L0 -56 L5 -66Z" fill="#f6e8d2" />
      <path d="M0 -56 V-24" stroke="#e8b27a" strokeWidth={2} />
      <rect x={-22} y={-62} width={9} height={28} rx={4.5} fill="#c97c3f" stroke="#8a4f22" strokeWidth={1.2} />
      <g className="ada-el">
        <path d="M13 -58 L30 -82" stroke="#8a4f22" strokeWidth={11} strokeLinecap="round" />
        <path d="M13 -58 L30 -82" stroke="#c97c3f" strokeWidth={8.5} strokeLinecap="round" />
        <circle cx={31} cy={-85} r={5.5} fill="#f6c9a0" />
      </g>
      <circle cx={-16} cy={-80} r={3.5} fill="#f0bb90" /><circle cx={16} cy={-80} r={3.5} fill="#f0bb90" />
      <circle cy={-82} r={16} fill="#f6c9a0" stroke="#d8a67c" strokeWidth={1} />
      <path d="M-17 -84 C-19 -102 15 -106 18 -86 C11 -94 0 -93 -9 -88 C-13 -87 -16 -85 -17 -84Z" fill="#5b3a29" />
      <circle cx={-5.5} cy={-81} r={2} fill="#2b1d14" /><circle cx={5.5} cy={-81} r={2} fill="#2b1d14" />
      <path d="M-4 -75 Q0 -71 4 -75" stroke="#7a3b2a" strokeWidth={1.8} fill="none" strokeLinecap="round" />
      <circle cx={-10} cy={-76} r={2.6} fill="#f29c8f" opacity={0.6} /><circle cx={10} cy={-76} r={2.6} fill="#f29c8f" opacity={0.6} />
    </g>
  );
}

export default function HaritaAdalar({ asamalar, karakter, secili, onSec }: HaritaProps) {
  const t = useT();
  const n = asamalar.length;
  // Kutu genişliğine göre satır başına ada sayısı: harita her zaman kutuya SIĞAR (yatay kaydırma yok), aşama çoksa sayfa uzar.
  const [satirTercihi, setSatirTercihi] = useState(4);
  const { noktalar, genislik, yukseklik } = useMemo(() => adaYerlesimi(n, satirTercihi), [n, satirTercihi]);
  const kIdx = Math.min(Math.max(Math.floor(karakter), 0), n + 1);          // 0 = başlangıç, N+1 = bitiş
  const bitti = n > 0 ? asamalar.every((a) => a.status === "done") : false;

  // Yol: her parça kendi ilerleme oranının rengini ve kalınlığını alır (camgöbeği → mavi-mor → altın, sona doğru kalınlaşır)
  const parcalar = useMemo(() => Array.from({ length: noktalar.length - 1 }, (_, i) => {
    const r = adaZenginlik(i + 0.5, n);
    return { d: yumusakYol(noktalar, i, i + 1), r, renk: ilerlemeRengi(r) };
  }), [noktalar, n]);
  const tamYol = useMemo(() => yumusakYol(noktalar), [noktalar]);
  const darbe = useMemo(() => yolDarbeleri(noktalar), [noktalar]);

  // Arka plan: deterministik toz parıltıları
  const parilti = useMemo(() => {
    const say = Math.min(54, 12 + (n + 2) * 3);
    return Array.from({ length: say }, (_, i) => {
      const h = adaKarma(i + 101), g = adaKarma(i + 977);
      return { x: (h % 1000) / 1000 * genislik, y: (g % 1000) / 1000 * yukseklik, r: 0.8 + (h % 7) / 5, yildiz: i % 9 === 0 };
    });
  }, [n, genislik, yukseklik]);

  // Karakter aşama değiştirince küçük bir zıplama
  const kapRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [yuruyor, setYuruyor] = useState(false);
  const [tam, setTam] = useState(false);
  const onceki = useRef(kIdx);
  useEffect(() => {
    if (onceki.current === kIdx) return;
    onceki.current = kIdx;
    setYuruyor(true);
    const id = setTimeout(() => setYuruyor(false), 950);
    return () => clearTimeout(id);
  }, [kIdx]);
  useEffect(() => {
    const kap = kapRef.current;
    if (!kap) return;
    const ol = () => setSatirTercihi(adaSatirTercihi(kap.clientWidth));
    ol();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(ol);
    ro.observe(kap);
    return () => ro.disconnect();
  }, []);

  // Tam ekran: önce tarayıcının gerçek tam ekranı, olmazsa (ör. iPhone) sayfayı kaplayan kaplama; Esc ile çıkılır
  useEffect(() => {
    const ol = () => { if (!document.fullscreenElement) setTam((t) => (kapRef.current?.dataset.sahte === "1" ? t : false)); };
    document.addEventListener("fullscreenchange", ol);
    return () => document.removeEventListener("fullscreenchange", ol);
  }, []);
  useEffect(() => {
    if (!tam) return;
    const tus = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.fullscreenElement) { delete kapRef.current?.dataset.sahte; setTam(false); } };
    window.addEventListener("keydown", tus);
    // Tam ekranda kutunun kendi kaydırması var (çubuk gizli); açılınca karakterin olduğu adaya götür
    const kap = kapRef.current, svg = svgRef.current, q = noktalar[kIdx];
    if (kap && svg && q && svg.clientWidth) kap.scrollTo?.({ top: Math.max(0, q.y * (svg.clientWidth / genislik) - kap.clientHeight / 2) });
    return () => window.removeEventListener("keydown", tus);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tam]);
  function tamDegistir() {
    const kap = kapRef.current;
    if (!kap) return;
    if (document.fullscreenElement) { void document.exitFullscreen(); return; }
    if (tam) { delete kap.dataset.sahte; setTam(false); return; }
    if (kap.requestFullscreen) kap.requestFullscreen().then(() => setTam(true), () => { kap.dataset.sahte = "1"; setTam(true); });
    else { kap.dataset.sahte = "1"; setTam(true); }
  }

  const k = noktalar[kIdx];
  const sonNokta = noktalar[n + 1];
  return (
    <div className={`rota-oyun${tam ? " tam" : ""}`} ref={kapRef}>
      <div className="ada-arac"><button type="button" className="ada-tam" aria-pressed={tam} onClick={tamDegistir}>{tam ? t("Tam ekrandan çık") : t("Tam ekran")}</button></div>
      <svg ref={svgRef} className="rota-oyun-svg" viewBox={`0 0 ${genislik} ${yukseklik}`} focusable="false" aria-hidden="true">
        <Tanimlar />

        <g fill="#cfefff">
          {parilti.map((s, i) => s.yildiz
            ? <use key={i} href="#ada-yildiz" transform={`translate(${s.x.toFixed(0)} ${s.y.toFixed(0)}) scale(${(s.r * 0.9).toFixed(2)})`} fill="#ffe9a0" opacity={0.6} />
            : <circle key={i} cx={s.x.toFixed(0)} cy={s.y.toFixed(0)} r={s.r.toFixed(1)} opacity={0.35} />)}
        </g>
        {/* Hedefin uzaktan görünen altın ışıltısı: bitince yoğunlaşır */}
        {sonNokta && <circle cx={sonNokta.x} cy={sonNokta.y - 60} r={230} fill="url(#ada-aura-g)" opacity={bitti ? 0.4 : 0.14} />}

        {/* 1) Adaların gövdesi, karartması, rünleri ve ışıltısı: hepsi ilerleme oranına (r) göre */}
        {noktalar.map((q, i) => {
          const a = i >= 1 && i <= n ? asamalar[i - 1] : null;
          const son = i === n + 1;
          const secildi = a?.stage_no === secili;
          const h = adaKarma(i);
          const r = adaZenginlik(i, n);
          const s = adaSusler(r);
          const taban = 0.1 + 0.4 * r + (secildi ? 0.18 : 0);
          return (
            <g key={i} transform={`translate(${q.x.toFixed(1)} ${q.y.toFixed(1)})`}>
              <circle cy={30} r={80 + 50 * r} fill="url(#ada-aura-c)" opacity={taban * (1 - r)} />
              <circle cy={30} r={80 + 50 * r} fill="url(#ada-aura-g)" opacity={taban * r * 1.1} />
              <g transform={son ? "scale(1.12)" : undefined}>
                <use href="#ada-govde" />
                <use href="#ada-siluet" opacity={(1 - r) * 0.45} />
                <use href="#ada-runlar" opacity={0.2 + 0.8 * r} />
                {h % 3 === 0 && <use href="#ada-bulut" x={-96} y={88} opacity={0.9} />}
                {h % 2 === 0 && <use href="#ada-tas" x={h % 4 === 0 ? 92 : -112} y={62} opacity={0.8} />}
                {s.tabanKristal >= 1 && <use href="#ada-kc" x={-66} y={14} opacity={0.35 + 0.65 * r} className={r > 0.6 ? "ada-kristal-parla" : undefined} />}
                {s.tabanKristal >= 2 && <use href="#ada-kc" x={70} y={20} transform="translate(0 0) scale(.9)" opacity={0.35 + 0.65 * r} className="ada-kristal-parla" />}
              </g>
            </g>
          );
        })}

        {/* 2) Parlayan yol */}
        <g fill="none">
          {parcalar.map((p, i) => {
            const yur = i < kIdx;                                   // yürünen kısım: sıcak, parlak, hızlı akış
            const c = yur ? karistir(p.renk, RENK.altin, 0.55) : p.renk;
            return (
              <g key={i}>
                <path d={p.d} stroke={c} strokeOpacity={yur ? 0.2 : 0.14} strokeWidth={26 + 24 * p.r} />
                <path d={p.d} stroke={c} strokeOpacity={yur ? 0.4 : 0.28} strokeWidth={13 + 9 * p.r} />
                <path d={p.d} stroke={c} strokeOpacity={yur ? 0.95 : 0.85} strokeWidth={5 + 4 * p.r} strokeLinecap="round" />
                <path d={p.d} stroke={yur ? "#fff7d6" : "#eafcff"} strokeOpacity={yur ? 1 : 0.7} strokeWidth={2 + 1.2 * p.r} strokeLinecap="round" className={yur ? "ada-akis-hizli" : "ada-akis"} />
              </g>
            );
          })}
        </g>
        {/* Yol boyunca akan enerji noktaları: rengi yolla birlikte camgöbeğinden altına döner; hız sabit, yol uzadıkça nokta sayısı artar */}
        {tamYol && (
          <g className="ada-puls">
            {Array.from({ length: darbe.sayi }, (_, j) => {
              const sure = darbe.sure, bas = -((j * sure) / darbe.sayi);
              const renkler = `${ilerlemeRengi(0)};${ilerlemeRengi(0.5)};${ilerlemeRengi(1)}`;
              return (
                <g key={j}>
                  <animateMotion dur={`${sure}s`} begin={`${bas.toFixed(2)}s`} repeatCount="indefinite" path={tamYol} />
                  <circle r={16} opacity={0.18}><animate attributeName="fill" values={renkler} keyTimes="0;.5;1" dur={`${sure}s`} begin={`${bas.toFixed(2)}s`} repeatCount="indefinite" /></circle>
                  <circle r={8} opacity={0.4}><animate attributeName="fill" values={renkler} keyTimes="0;.5;1" dur={`${sure}s`} begin={`${bas.toFixed(2)}s`} repeatCount="indefinite" /></circle>
                  <circle r={3.6} fill="#fff" />
                </g>
              );
            })}
          </g>
        )}

        {/* 3) Halka, süsler, pırlantalar, parıltılar, rozet; aşama adaları tıklanabilir */}
        {noktalar.map((q, i) => {
          const a = i >= 1 && i <= n ? asamalar[i - 1] : null;
          const bas = i === 0, son = i === n + 1;
          const secildi = a?.stage_no === secili;
          const h = adaKarma(i);
          const r = adaZenginlik(i, n);
          const s = adaSusler(r);
          const c = a ? durumRengi(a) : RENK.altin;
          const yon = i % 2 === 0 ? 1 : -1;
          const no = a ? String(a.stage_no) : "";
          const dekor = s.dekor[i % s.dekor.length];
          return (
            <g key={i} className={a ? "ada-dugum" : undefined} transform={`translate(${q.x.toFixed(1)} ${q.y.toFixed(1)})`}
               onClick={a ? () => onSec(a.stage_no) : undefined}>
              {a && <ellipse cy={-4} rx={94} ry={64} fill="transparent"><title>{`${a.stage_no}. ${t(ASAMA_AD[a.kind] ?? a.kind)} · ${a.date} · ${a.tasks_done}/${a.tasks_total}`}</title></ellipse>}

              <g className="ada-dekor">
                {/* ışık huzmesi: sona yakın adalarda */}
                {a && s.isin && <path d="M-16 -22 L-34 -210 L34 -210 L16 -22Z" fill="url(#ada-huzme)" opacity={(r - 0.6) * 1.4} />}
                {bas && <use href="#ada-baslangic" />}
                {son && <g transform="scale(1.12)">
                  <g transform="translate(0 -100)" className="ada-donus" opacity={bitti ? 0.15 : 0.05}><use href="#ada-isinlar" /></g>
                  <path d="M-16 -40 L-52 -232 L52 -232 L16 -40Z" fill="url(#ada-isik)" opacity={bitti ? 0.55 : 0.15} />
                  <path d="M-9 -40 L-24 -232 L24 -232 L9 -40Z" fill="url(#ada-isik)" opacity={bitti ? 0.9 : 0.25} />
                  <circle cy={-100} r={110} fill="url(#ada-aura-g)" opacity={bitti ? 1 : 0.4} />
                  <use href="#ada-bitis" opacity={bitti ? 1 : 0.8} className="ada-kristal-parla" />
                  {[[-78, -150, 1.0], [88, -140, 0.8], [-20, -196, 0.7], [58, -176, 0.9]].map(([x, y, m], j) => (
                    <g key={j} transform={`translate(${x} ${y}) scale(${m})`} opacity={bitti ? 1 : 0.7}>
                      <g className="ada-yuz" style={{ animationDelay: `${j * -0.9}s` }}><use href="#ada-elmas" /></g>
                    </g>
                  ))}
                  {[[92, -112], [-34, -168], [24, -124], [-90, -96], [62, -178], [0, -200]].map(([x, y], j) => (
                    <use key={j} href="#ada-yildiz" x={x} y={y} fill="#fff1b8" className="ada-tw" style={{ animationDelay: `${j * -0.5}s` }} opacity={bitti ? 1 : 0.55} />
                  ))}
                </g>}
                {a && <g transform={yon === 1 ? undefined : "scale(-1 1)"} opacity={a.status === "open" ? 0.5 + 0.5 * r : 1}><use href={`#ada-d${dekor}`} /></g>}

                {/* pırlantalar ve parıltılar: oran arttıkça sayıları ve boyları artar */}
                {a && Array.from({ length: s.elmas }, (_, j) => (
                  <g key={`e${j}`} transform={`translate(${ELMAS_YERI[j][0]} ${ELMAS_YERI[j][1]}) scale(${(0.6 + 0.5 * r).toFixed(2)})`}>
                    <g className="ada-yuz" style={{ animationDelay: `${-((h % 7) * 0.5 + j * 1.1)}s` }}><use href="#ada-elmas" /></g>
                  </g>
                ))}
                {a && Array.from({ length: s.parilti }, (_, j) => (
                  <use key={`p${j}`} href="#ada-yildiz" x={PARILTI_YERI[j][0]} y={PARILTI_YERI[j][1]} fill={j % 2 ? "#ffe9a0" : "#bff6ff"} className="ada-tw"
                       style={{ animationDelay: `${-((h % 5) * 0.4 + j * 0.6)}s` }} />
                ))}
              </g>

              <g className="ada-halka" opacity={0.92}>
                <ellipse rx={42} ry={18} fill="none" stroke={c} strokeOpacity={0.28} strokeWidth={7} />
                <ellipse rx={30} ry={13} fill={c} fillOpacity={0.15} stroke={c} strokeWidth={3} strokeDasharray={a?.status === "missed" ? "6 5" : undefined} />
                {secildi && <ellipse rx={52} ry={23} fill="none" stroke="#fff" strokeWidth={2} strokeOpacity={0.85} className="ada-nabiz" />}
                {a?.status === "done" && <path d="M-9 0 L-3 5 L9 -5" stroke={c} strokeWidth={3} fill="none" strokeLinecap="round" strokeLinejoin="round" />}
                {a?.status === "missed" && <path d="M-7 -4 L7 4 M7 -4 L-7 4" stroke={c} strokeWidth={3} fill="none" strokeLinecap="round" />}
              </g>

              {a && (
                <g transform={`translate(0 ${i === kIdx ? -138 : secildi ? -96 : -92}) scale(${secildi ? 1.18 : 1})`}>
                  <path d="M-19 -17 H19 Q25 -17 25 -11 V11 Q25 17 19 17 H8 L0 27 L-8 17 H-19 Q-25 17 -25 11 V-11 Q-25 -17 -19 -17Z"
                        fill="#0d2a36" fillOpacity={0.9} stroke={c} strokeWidth={secildi ? 3.2 : 2.5} strokeLinejoin="round" />
                  <text y={no.length > 2 ? 6 : 7.5} textAnchor="middle" fontSize={no.length > 2 ? 16 : 21} fontWeight={800} fill="#fff" style={{ fontFamily: "inherit" }}>{no}</text>
                </g>
              )}
              {bas && <Etiket x={-20} y={-122} renk="#7ee7ff" yazi={t("Başlangıç")} />}
              {son && <Etiket x={0} y={198} renk={RENK.altin} yazi={t("Bitiş")} />}
            </g>
          );
        })}

        {/* 4) Karakter: konumu CSS geçişiyle kayar */}
        {k && (
          <g className="ada-karakter" style={{ transform: `translate(${k.x.toFixed(1)}px, ${(k.y + 4).toFixed(1)}px)` }}>
            <KarakterCizim yuruyor={yuruyor} />
          </g>
        )}
      </svg>
    </div>
  );
}

function Etiket({ x, y, renk, yazi }: { x: number; y: number; renk: string; yazi: string }) {
  const stil = { fontFamily: "inherit", textTransform: "uppercase" as const, letterSpacing: ".04em" };
  return (
    <g textAnchor="middle" fontSize={26} fontWeight={800}>
      <text x={x} y={y} fill={renk} fillOpacity={0.35} stroke={renk} strokeOpacity={0.35} strokeWidth={7} strokeLinejoin="round" style={stil}>{yazi}</text>
      <text x={x} y={y} fill={renk} style={stil}>{yazi}</text>
    </g>
  );
}
