"use client";

// "Taste Galaxy" on /for-you: personal picks orbit a glowing core (you); a better
// match sits closer to the core; each genre has its own tilted orbit; trending
// events sit on an outer ring. Phones get a single swipeable ring instead.
// Loaded with next/dynamic (ssr: false) because WebGL only exists in the browser.

import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { posterIcon } from "@/components/EventPoster";
import type { RecommendedEvent } from "@/lib/api";
import { galaxyLayout, ringLayout, type GalaxyNode } from "@/lib/galaxyLayout";

const ORANGE = "#f97316";
const SKY = "#38bdf8";
const CARD_W = 1.6;
const CARD_H = 2.4;

// ── card textures (canvas: poster or placeholder on the front, details on the back) ──

function formatWhen(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("en-IN", { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

function wrap(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, maxW: number, lineH: number, maxLines: number) {
  const words = text.split(/\s+/);
  let line = "";
  let lines = 0;
  for (let i = 0; i < words.length; i++) {
    const test = line ? `${line} ${words[i]}` : words[i];
    if (ctx.measureText(test).width > maxW && line) {
      lines++;
      if (lines === maxLines) {
        ctx.fillText(`${line}…`, x, y);
        return y + lineH;
      }
      ctx.fillText(line, x, y);
      y += lineH;
      line = words[i];
    } else {
      line = test;
    }
  }
  if (line) ctx.fillText(line, x, y);
  return y + lineH;
}

function drawFront(canvas: HTMLCanvasElement, node: GalaxyNode, img: HTMLImageElement | null) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const { width: w, height: h } = canvas;
  const accent = node.kind === "pick" ? ORANGE : SKY;
  if (img) {
    // cover-fit the poster
    const r = Math.max(w / img.width, h / img.height);
    ctx.drawImage(img, (w - img.width * r) / 2, (h - img.height * r) / 2, img.width * r, img.height * r);
  } else {
    const g = ctx.createLinearGradient(0, 0, w, h);
    g.addColorStop(0, "#1e293b");
    g.addColorStop(1, "#172554");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
    ctx.font = "150px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(posterIcon(node.event.event_type), w / 2, h * 0.45);
    ctx.textAlign = "left";
  }
  // title band
  const band = ctx.createLinearGradient(0, h * 0.62, 0, h);
  band.addColorStop(0, "rgba(2,6,23,0)");
  band.addColorStop(1, "rgba(2,6,23,0.95)");
  ctx.fillStyle = band;
  ctx.fillRect(0, h * 0.62, w, h * 0.38);
  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 38px system-ui, sans-serif";
  wrap(ctx, node.event.title, 28, h - 92, w - 56, 44, 2);
  // rank badge
  ctx.fillStyle = accent;
  ctx.beginPath();
  const bw = node.kind === "pick" ? 92 : 150;
  if (typeof ctx.roundRect === "function") ctx.roundRect(20, 20, bw, 46, 23);
  else ctx.rect(20, 20, bw, 46);
  ctx.fill();
  ctx.fillStyle = "#0f172a";
  ctx.font = "bold 26px system-ui, sans-serif";
  ctx.fillText(node.kind === "pick" ? `#${node.rank + 1}` : "Trending", 36, 52);
  // frame
  ctx.strokeStyle = accent;
  ctx.lineWidth = 10;
  ctx.strokeRect(5, 5, w - 10, h - 10);
}

function drawBack(canvas: HTMLCanvasElement, node: GalaxyNode) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const { width: w, height: h } = canvas;
  const e = node.event;
  const accent = node.kind === "pick" ? ORANGE : SKY;
  ctx.fillStyle = "#0b1229";
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = accent;
  ctx.lineWidth = 10;
  ctx.strokeRect(5, 5, w - 10, h - 10);
  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 40px system-ui, sans-serif";
  let y = wrap(ctx, e.title, 36, 90, w - 72, 46, 3) + 10;
  ctx.fillStyle = "#94a3b8";
  ctx.font = "28px system-ui, sans-serif";
  y = wrap(ctx, [e.event_type, e.genre].filter(Boolean).join(" · "), 36, y, w - 72, 34, 2) + 14;
  ctx.fillStyle = "#e2e8f0";
  const when = formatWhen(e.next_show_time);
  if (when) y = wrap(ctx, when, 36, y, w - 72, 34, 2);
  if (e.city) y = wrap(ctx, e.city, 36, y, w - 72, 34, 1);
  if (e.price_from != null) {
    ctx.fillStyle = "#6ee7b7";
    ctx.font = "bold 34px system-ui, sans-serif";
    y = wrap(ctx, `From ₹${Math.round(e.price_from)}`, 36, y + 14, w - 72, 40, 1) + 10;
  }
  const why = e.reason || e.match?.[0] || (e.recent_bookings ? `${e.recent_bookings} booked in the last 2 weeks` : "");
  if (why) {
    ctx.fillStyle = "#bfdbfe";
    ctx.font = "italic 26px system-ui, sans-serif";
    wrap(ctx, why, 36, y + 10, w - 72, 32, 5);
  }
  ctx.fillStyle = accent;
  ctx.font = "bold 28px system-ui, sans-serif";
  ctx.fillText("Book now →", 36, h - 44);
}

function useCardTextures(nodes: GalaxyNode[]) {
  const textures = useMemo(() => {
    const map = new Map<string, { front: THREE.CanvasTexture; back: THREE.CanvasTexture }>();
    if (typeof document === "undefined") return map;
    nodes.forEach((node) => {
      const fc = document.createElement("canvas");
      fc.width = 512;
      fc.height = 768;
      drawFront(fc, node, null);
      const bc = document.createElement("canvas");
      bc.width = 512;
      bc.height = 768;
      drawBack(bc, node);
      const front = new THREE.CanvasTexture(fc);
      const back = new THREE.CanvasTexture(bc);
      front.colorSpace = THREE.SRGBColorSpace;
      back.colorSpace = THREE.SRGBColorSpace;
      map.set(node.event.event_id + node.kind, { front, back });
      if (node.event.poster_url) {
        // needs CORS on the poster host; on failure the placeholder stays
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.referrerPolicy = "no-referrer";
        img.onload = () => {
          drawFront(fc, node, img);
          front.needsUpdate = true;
        };
        img.src = node.event.poster_url;
      }
    });
    return map;
  }, [nodes]);
  useEffect(() => () => textures.forEach((t) => (t.front.dispose(), t.back.dispose())), [textures]);
  return textures;
}

// ── scene pieces ───────────────────────────────────────────────────────────────

function mulberry32(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function Starfield() {
  const positions = useMemo(() => {
    const rand = mulberry32(218);
    const arr = new Float32Array(1600 * 3);
    for (let i = 0; i < 1600; i++) {
      const r = 30 + rand() * 50;
      const th = rand() * Math.PI * 2;
      const ph = Math.acos(2 * rand() - 1);
      arr[i * 3] = r * Math.sin(ph) * Math.cos(th);
      arr[i * 3 + 1] = r * Math.cos(ph);
      arr[i * 3 + 2] = r * Math.sin(ph) * Math.sin(th);
    }
    return arr;
  }, []);
  const ref = useRef<THREE.Points>(null);
  useFrame((_, dt) => {
    if (ref.current) ref.current.rotation.y += dt * 0.005;
  });
  return (
    <points ref={ref}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
      </bufferGeometry>
      <pointsMaterial size={0.12} color="#cbd5e1" sizeAttenuation transparent opacity={0.8} />
    </points>
  );
}

function Core({ calm }: { calm: boolean }) {
  const glow = useRef<THREE.Mesh>(null);
  useFrame(({ clock }) => {
    if (!glow.current || calm) return;
    const s = 1 + Math.sin(clock.elapsedTime * 2) * 0.08;
    glow.current.scale.setScalar(s);
  });
  return (
    <group>
      <mesh>
        <sphereGeometry args={[0.75, 48, 48]} />
        <meshBasicMaterial color="#fdba74" />
      </mesh>
      <mesh ref={glow}>
        <sphereGeometry args={[1.25, 48, 48]} />
        <meshBasicMaterial color={ORANGE} transparent opacity={0.25} blending={THREE.AdditiveBlending} depthWrite={false} />
      </mesh>
      <mesh>
        <sphereGeometry args={[2.0, 48, 48]} />
        <meshBasicMaterial color={ORANGE} transparent opacity={0.07} blending={THREE.AdditiveBlending} depthWrite={false} />
      </mesh>
    </group>
  );
}

function Orbit({ radius, tilt, color, opacity }: { radius: number; tilt: number; color: string; opacity: number }) {
  const line = useMemo(() => {
    const pts: THREE.Vector3[] = [];
    for (let i = 0; i <= 128; i++) {
      const a = (i / 128) * Math.PI * 2;
      const z0 = radius * Math.sin(a);
      pts.push(new THREE.Vector3(radius * Math.cos(a), z0 * Math.sin(tilt), z0 * Math.cos(tilt)));
    }
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = new THREE.LineBasicMaterial({ color, transparent: true, opacity });
    return new THREE.Line(geo, mat);
  }, [radius, tilt, color, opacity]);
  useEffect(() => () => (line.geometry.dispose(), (line.material as THREE.Material).dispose()), [line]);
  return <primitive object={line} />;
}

type CardProps = {
  node: GalaxyNode;
  tex: { front: THREE.CanvasTexture; back: THREE.CanvasTexture } | undefined;
  hovered: boolean;
  selected: boolean;
  register: (id: string, obj: THREE.Object3D | null) => void;
  onHover: (node: GalaxyNode | null, e?: ThreeEvent<PointerEvent>) => void;
  onSelect: (node: GalaxyNode) => void;
};

function Card({ node, tex, hovered, selected, register, onHover, onSelect }: CardProps) {
  const outer = useRef<THREE.Group | null>(null);
  const flip = useRef<THREE.Group | null>(null);
  const id = node.event.event_id + node.kind;
  useFrame(({ camera }, dt) => {
    if (!outer.current || !flip.current) return;
    outer.current.quaternion.copy(camera.quaternion); // always face the camera
    const target = selected ? 1.6 : hovered ? 1.3 : 1;
    const s = THREE.MathUtils.damp(outer.current.scale.x, target, 8, dt);
    outer.current.scale.setScalar(s);
    flip.current.rotation.y = THREE.MathUtils.damp(flip.current.rotation.y, selected ? Math.PI : 0, 6, dt);
  });
  return (
    <group
      ref={(g) => {
        outer.current = g;
        register(id, g);
      }}
      position={node.position}
    >
      <group ref={flip}>
        <mesh
          onPointerOver={(e) => {
            e.stopPropagation();
            onHover(node, e);
          }}
          onPointerMove={(e) => {
            e.stopPropagation();
            onHover(node, e);
          }}
          onPointerOut={() => onHover(null)}
          onClick={(e) => {
            e.stopPropagation();
            onSelect(node);
          }}
        >
          <planeGeometry args={[CARD_W, CARD_H]} />
          <meshBasicMaterial map={tex?.front} side={THREE.FrontSide} toneMapped={false} />
        </mesh>
        <mesh rotation={[0, Math.PI, 0]}>
          <planeGeometry args={[CARD_W, CARD_H]} />
          <meshBasicMaterial map={tex?.back} side={THREE.FrontSide} toneMapped={false} />
        </mesh>
      </group>
    </group>
  );
}

function Controls({ mode, focus, calm }: { mode: "galaxy" | "ring"; focus: THREE.Vector3 | null; calm: boolean }) {
  const { camera, gl } = useThree();
  const controls = useMemo(() => new OrbitControls(camera, gl.domElement), [camera, gl]);
  const intro = useRef(calm ? 1 : 0);
  const start = useRef(new THREE.Vector3(0, 9, 46));
  const home = useMemo(() => (mode === "galaxy" ? new THREE.Vector3(0, 3, 15.5) : new THREE.Vector3(0, 1.2, 13)), [mode]);
  useEffect(() => {
    controls.enableDamping = true;
    controls.enablePan = false;
    controls.minDistance = 5;
    controls.maxDistance = 32;
    controls.autoRotate = !calm;
    controls.autoRotateSpeed = 0.35;
    if (mode === "ring") {
      controls.minPolarAngle = Math.PI / 2 - 0.25;
      controls.maxPolarAngle = Math.PI / 2 + 0.05;
      controls.enableZoom = false;
    }
    if (calm) camera.position.copy(home);
    else camera.position.copy(start.current);
    return () => controls.dispose();
  }, [controls, mode, calm, camera, home]);
  useFrame((_, dt) => {
    if (intro.current < 1) {
      // fly in from deep space, easing out
      intro.current = Math.min(1, intro.current + dt / 2.2);
      const t = 1 - Math.pow(1 - intro.current, 3);
      camera.position.copy(start.current).lerp(home, t);
    }
    const target = focus ?? new THREE.Vector3(0, 0, 0);
    controls.target.lerp(target, 1 - Math.exp(-4 * dt));
    if (focus) {
      // fly toward the selected card, keep a reading distance
      const dir = camera.position.clone().sub(focus).normalize();
      const want = focus.clone().add(dir.multiplyScalar(5.5));
      camera.position.lerp(want, 1 - Math.exp(-3 * dt));
    }
    controls.autoRotate = !calm && !focus;
    controls.update();
  });
  return null;
}

function Scene({
  nodes, mode, calm, selectedId, onSelect, onHover, hoveredId,
}: {
  nodes: GalaxyNode[];
  mode: "galaxy" | "ring";
  calm: boolean;
  selectedId: string | null;
  hoveredId: string | null;
  onSelect: (node: GalaxyNode | null) => void;
  onHover: (node: GalaxyNode | null, e?: ThreeEvent<PointerEvent>) => void;
}) {
  const textures = useCardTextures(nodes);
  const objects = useRef(new Map<string, THREE.Object3D>());
  const [focus, setFocus] = useState<THREE.Vector3 | null>(null);
  const register = (id: string, obj: THREE.Object3D | null) => {
    if (obj) objects.current.set(id, obj);
    else objects.current.delete(id);
  };
  useEffect(() => {
    if (!selectedId) return setFocus(null);
    const obj = objects.current.get(selectedId);
    setFocus(obj ? obj.getWorldPosition(new THREE.Vector3()) : null);
  }, [selectedId]);

  const orbits = useMemo(() => {
    const seen = new Set<string>();
    return nodes.filter((n) => {
      const key = `${n.radius.toFixed(2)}|${n.tilt.toFixed(2)}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [nodes]);

  return (
    <>
      <color attach="background" args={["#020617"]} />
      <fog attach="fog" args={["#020617", 25, 70]} />
      <Starfield />
      {mode === "galaxy" && <Core calm={calm} />}
      {mode === "galaxy" &&
        orbits.map((n) => (
          <Orbit
            key={`${n.radius}-${n.tilt}`}
            radius={n.radius}
            tilt={n.tilt}
            color={n.kind === "pick" ? ORANGE : SKY}
            opacity={n.kind === "pick" ? 0.18 : 0.28}
          />
        ))}
      {mode === "ring" && <Orbit radius={nodes[0]?.radius ?? 5} tilt={0} color={ORANGE} opacity={0.25} />}
      {nodes.map((n) => {
        const id = n.event.event_id + n.kind;
        return (
          <Card
            key={id}
            node={n}
            tex={textures.get(id)}
            hovered={hoveredId === id}
            selected={selectedId === id}
            register={register}
            onHover={onHover}
            onSelect={(node) => onSelect(node)}
          />
        );
      })}
      <Controls mode={mode} focus={focus} calm={calm} />
    </>
  );
}

// ── public component ───────────────────────────────────────────────────────────

export default function TasteGalaxy({
  recommended,
  trending,
  mode,
  calm = false,
  selectedId,
  onSelect,
}: {
  recommended: RecommendedEvent[];
  trending: RecommendedEvent[];
  mode: "galaxy" | "ring";
  calm?: boolean;
  selectedId: string | null;
  onSelect: (node: GalaxyNode | null) => void;
}) {
  const nodes = useMemo(
    () => (mode === "galaxy" ? galaxyLayout(recommended, trending) : ringLayout(recommended, trending)),
    [recommended, trending, mode]
  );
  const [hover, setHover] = useState<{ node: GalaxyNode; x: number; y: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);

  const handleHover = (node: GalaxyNode | null, e?: ThreeEvent<PointerEvent>) => {
    if (!node || !e || !box.current) return setHover(null);
    const r = box.current.getBoundingClientRect();
    setHover({ node, x: e.nativeEvent.clientX - r.left, y: e.nativeEvent.clientY - r.top });
  };
  const hoveredId = hover ? hover.node.event.event_id + hover.node.kind : null;
  const why = (n: GalaxyNode) =>
    n.event.reason || n.event.match?.[0] || (n.event.recent_bookings ? `🔥 ${n.event.recent_bookings} booked in the last 2 weeks` : "Trending now");

  return (
    <div
      ref={box}
      className="relative h-full w-full"
      style={{ cursor: hover ? "pointer" : "grab" }}
      data-testid="taste-galaxy"
      data-mode={mode}
      data-nodes={nodes.length}
    >
      <Canvas
        dpr={[1, 2]}
        camera={{ fov: 50, near: 0.1, far: 200 }}
        gl={{ antialias: true, powerPreference: "high-performance" }}
        onPointerMissed={() => onSelect(null)}
        aria-label="3D view of your recommended events"
      >
        <Scene
          nodes={nodes}
          mode={mode}
          calm={calm}
          selectedId={selectedId}
          hoveredId={hoveredId}
          onSelect={onSelect}
          onHover={handleHover}
        />
      </Canvas>
      {hover && !selectedId && (
        <div
          className="pointer-events-none absolute z-10 max-w-xs rounded-xl border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm shadow-xl backdrop-blur"
          style={{ left: hover.x + 16, top: hover.y + 16 }}
          data-testid="galaxy-tooltip"
        >
          <p className="font-semibold text-white">{hover.node.event.title}</p>
          <p className="text-xs text-blue-200">✨ {why(hover.node)}</p>
        </div>
      )}
    </div>
  );
}
