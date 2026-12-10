"use client";
// 3D rota haritası (three.js + @react-three/fiber). YALNIZCA HaritaSecici içinden, next/dynamic ile ve istemcide yüklenir.
// Performans: tüm adalar tek InstancedMesh (tek çizim çağrısı), yol tek TubeGeometry, frameloop="demand" (yalnızca kamera/karakter
// hareketinde çizer), antialias kapalı, gerçek zamanlı gölge yok, metin 3B'de değil (yan panelde).
import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { sinirlar, yolNoktalari } from "@/lib/rota/yol";
import type { HaritaProps } from "./Harita2B";

type Renkler = { done: string; open: string; missed: string; retention: string; yol: string; secim: string; karakter: string };

function renkOku(): Renkler {
  const cs = getComputedStyle(document.documentElement);
  const v = (ad: string, yedek: string) => cs.getPropertyValue(ad).trim() || yedek;
  return { done: v("--ok", "#2E6B3F"), open: v("--pri", "#2B6B70"), missed: v("--err", "#9B2C2C"), retention: v("--mut", "#4F6068"),
           yol: v("--bd", "#D3DCE0"), secim: v("--txt", "#14262E"), karakter: v("--txt", "#14262E") };
}

function Adalar({ p, asamalar, secili, onSec, r }: { p: ReturnType<typeof yolNoktalari>; asamalar: HaritaProps["asamalar"]; secili: number; onSec: (n: number) => void; r: Renkler }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const invalidate = useThree((s) => s.invalidate);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const d = new THREE.Object3D(), c = new THREE.Color();
    asamalar.forEach((a, i) => {
      d.position.set(p[i].x, p[i].y, p[i].z);
      d.scale.setScalar(a.stage_no === secili ? 1.2 : 1);
      d.updateMatrix();
      m.setMatrixAt(i, d.matrix);
      m.setColorAt(i, c.set(a.status === "done" ? r.done : a.status === "missed" ? r.missed : a.kind === "retention" ? r.retention : r.open));
    });
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
    m.computeBoundingSphere();
    invalidate();
  }, [p, asamalar, secili, r, invalidate]);
  return (
    <instancedMesh ref={ref} args={[undefined, undefined, asamalar.length]}
      onClick={(e: ThreeEvent<MouseEvent>) => { e.stopPropagation(); if (e.instanceId != null && asamalar[e.instanceId]) onSec(asamalar[e.instanceId].stage_no); }}>
      <cylinderGeometry args={[0.7, 0.8, 0.28, 20]} />
      <meshStandardMaterial roughness={0.7} />
    </instancedMesh>
  );
}

function Yol({ p, renk }: { p: ReturnType<typeof yolNoktalari>; renk: string }) {
  const geo = useMemo(() => {
    if (p.length < 2) return null;
    const curve = new THREE.CatmullRomCurve3(p.map((q) => new THREE.Vector3(q.x, q.y + 0.02, q.z)), false, "centripetal");
    return new THREE.TubeGeometry(curve, Math.min(1200, p.length * 10), 0.09, 6, false);
  }, [p]);
  useEffect(() => () => geo?.dispose(), [geo]);
  return geo ? <mesh geometry={geo}><meshStandardMaterial color={renk} roughness={1} /></mesh> : null;
}

/** Karakter: temel geometrilerden küçük bir figür (dış model dosyası yok). Aşamalar arası yürür; yürürken çizim talep eder. */
function Karakter({ p, hedef, renk }: { p: ReturnType<typeof yolNoktalari>; hedef: number; renk: string }) {
  const grp = useRef<THREE.Group>(null);
  const invalidate = useThree((s) => s.invalidate);
  const sira = useRef<number[]>([]);
  const onceki = useRef<number | null>(null);
  const konum = useRef(new THREE.Vector3());
  const yukseklik = (i: number) => p[i] ? new THREE.Vector3(p[i].x, p[i].y + 0.14, p[i].z) : new THREE.Vector3();

  useLayoutEffect(() => {
    if (!p.length) return;
    const h = Math.min(Math.max(hedef, 0), p.length - 1);
    if (onceki.current === null) { konum.current.copy(yukseklik(h)); }
    else if (h !== onceki.current) {
      const adim = h > onceki.current ? 1 : -1;
      const yol: number[] = [];
      for (let i = onceki.current + adim; adim > 0 ? i <= h : i >= h; i += adim) yol.push(i);
      sira.current = yol;
    }
    onceki.current = h;
    if (grp.current) grp.current.position.copy(konum.current);
    invalidate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hedef, p]);

  useFrame((state, dt) => {
    const g = grp.current;
    if (!g) return;
    const next = sira.current[0];
    if (next === undefined) { g.position.y = konum.current.y; return; }
    const t = yukseklik(next);
    const d = t.clone().sub(konum.current);
    const adim = Math.min(d.length(), 3.2 * Math.min(dt, 0.05));
    if (d.length() < 0.02) { sira.current.shift(); konum.current.copy(t); }
    else konum.current.add(d.normalize().multiplyScalar(adim));
    g.position.copy(konum.current);
    g.position.y += Math.abs(Math.sin(state.clock.elapsedTime * 10)) * 0.12;     // yürüyüş zıplaması
    invalidate();
  });

  return (
    <group ref={grp}>
      <mesh position={[0, 0.55, 0]}><capsuleGeometry args={[0.22, 0.5, 4, 8]} /><meshStandardMaterial color={renk} /></mesh>
      <mesh position={[0, 1.18, 0]}><sphereGeometry args={[0.24, 12, 10]} /><meshStandardMaterial color={renk} /></mesh>
      <mesh position={[0, 0.62, -0.26]}><boxGeometry args={[0.3, 0.4, 0.14]} /><meshStandardMaterial color="#C98B2B" /></mesh>
    </group>
  );
}

function Kamera({ merkez, mesafe }: { merkez: THREE.Vector3; mesafe: number }) {
  const { camera, invalidate } = useThree();
  useLayoutEffect(() => {
    camera.position.set(merkez.x, mesafe * 0.95, merkez.z + mesafe * 0.8);
    camera.lookAt(merkez);
    camera.updateProjectionMatrix();
    invalidate();
  }, [camera, merkez, mesafe, invalidate]);
  return null;
}

export default function Harita3B({ asamalar, karakter, secili, onSec }: HaritaProps) {
  const p = useMemo(() => yolNoktalari(asamalar.length), [asamalar.length]);
  const s = useMemo(() => sinirlar(p), [p]);
  const merkez = useMemo(() => new THREE.Vector3((s.minX + s.maxX) / 2, 0, (s.minZ + s.maxZ) / 2), [s]);
  const mesafe = Math.max(8, Math.max(s.genislik, s.derinlik) * 1.05 + 4);
  const renkler = useMemo(() => (typeof document === "undefined" ? null : renkOku()), []);
  if (!renkler) return null;
  const kIdx = Math.min(Math.max(karakter - 1, 0), Math.max(0, p.length - 1));
  return (
    <div className="rota-harita-3b" aria-hidden="true">
      <Canvas frameloop="demand" dpr={[1, 1.5]} camera={{ fov: 38, near: 0.1, far: 400 }}
        gl={{ antialias: false, powerPreference: "low-power", alpha: true }}>
        <Kamera merkez={merkez} mesafe={mesafe} />
        <ambientLight intensity={1.1} />
        <directionalLight position={[merkez.x + 6, 14, merkez.z + 6]} intensity={1.6} />
        <Yol p={p} renk={renkler.yol} />
        <Adalar p={p} asamalar={asamalar} secili={secili} onSec={onSec} r={renkler} />
        <Karakter p={p} hedef={kIdx} renk={renkler.karakter} />
      </Canvas>
    </div>
  );
}
