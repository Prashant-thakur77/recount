import React, { useEffect, useRef } from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { P, T } from "../theme";
import { interp, OUT, pop, ramp } from "../lib/anim";

export type DotFieldProps = {
  total: number;                 // one cell per household
  lit: number;                   // how many cells end up lit
  tone: "green" | "gold";
  mode: "status" | "ripple";     // status: the lit cells appear at `litAt`; ripple: a wave from the appellant lights them
  litAt: number;
  rippleDur?: number;
  title?: string;
  counters?: { label: string; value: number; at: number; dur?: number; prefix?: string; tone?: "gold" | "green" | "ink" }[];
  legend?: string;
  dur: number;
};

const hash = (i: number) => {
  let x = (i + 1) * 2654435761;
  x ^= x >>> 15; x = Math.imul(x, 2246822519); x ^= x >>> 13; x = Math.imul(x, 3266489917); x ^= x >>> 16;
  return (x >>> 0) / 4294967296;
};

/** Every household as one cell. The appellant is the bright cell in the middle; the lookback's wave spreads out from
 *  it and lights exactly `lit` cells (the ones with the smallest hash: an illustration of where they are, not a map). */
export const DotField: React.FC<DotFieldProps> = ({ total, lit, tone, mode, litAt, rippleDur = 4, title, counters = [], legend, dur }) => {
  const f = useCurrentFrame();
  const { fps, width: W, height: H } = useVideoConfig();
  const ref = useRef<HTMLCanvasElement>(null);
  const top = title ? 250 : 200, bottom = 170;
  const areaW = W - 2 * T.safeX, areaH = H - top - bottom;
  const cols = Math.round(Math.sqrt((total * areaW) / areaH));
  const rows = Math.ceil(total / cols);
  const cell = Math.min(areaW / cols, areaH / rows);
  const ox = (W - cols * cell) / 2, oy = top + (areaH - rows * cell) / 2;
  const centre = Math.floor(rows / 2) * cols + Math.floor(cols / 2);
  const color = tone === "gold" ? P.gold : P.greenBright;

  // the lit set: the appellant plus the (lit - 1) cells with the smallest hash
  const order = useRef<Float64Array | null>(null);
  if (!order.current || order.current.length !== total) {
    const h = new Float64Array(total);
    for (let i = 0; i < total; i++) h[i] = i === centre ? -1 : hash(i);
    const sorted = Array.from(h).sort((a, b) => a - b);
    const cut = sorted[Math.min(lit, total) - 1];
    const lit2 = new Float64Array(total);
    for (let i = 0; i < total; i++) lit2[i] = h[i] <= cut ? 1 : 0;
    order.current = lit2;
  }

  const a = Math.round(litAt * fps), span = Math.round(rippleDur * fps);
  const radiusMax = Math.hypot(cols, rows) / 2 + 2;
  const r = mode === "ripple" ? interp(f, [a, a + span], [0, radiusMax], OUT) : 0;
  const shown = mode === "status" ? (f >= a ? 1 : 0) : 1;

  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const g = c.getContext("2d")!;
    g.clearRect(0, 0, W, H);
    const cx0 = centre % cols, cy0 = Math.floor(centre / cols);
    const fadeIn = ramp(f, 0, Math.round(fps * 0.8));
    const isLit = order.current!;
    for (let i = 0; i < total; i++) {
      const x = i % cols, y = Math.floor(i / cols);
      const d = Math.hypot(x - cx0, y - cy0);
      const on = isLit[i] === 1 && (i === centre || (mode === "status" ? shown : d <= r));
      const wave = mode === "ripple" && Math.abs(d - r) < 1.8 && f > a && f < a + span;
      if (on) {
        const age = mode === "ripple" ? Math.min(1, (r - d) / 6) : ramp(f, a, 10);
        g.fillStyle = color;
        g.globalAlpha = 0.55 + 0.45 * age;
        const grow = i === centre ? 1.6 + 0.3 * Math.sin(f / 6) : 1;
        const sz = cell * 0.78 * grow;
        g.fillRect(ox + x * cell + (cell - sz) / 2, oy + y * cell + (cell - sz) / 2, sz, sz);
      } else {
        g.fillStyle = wave ? P.paper : "#55606f";
        g.globalAlpha = (wave ? 0.55 : 0.32) * fadeIn;
        const sz = cell * 0.62;
        g.fillRect(ox + x * cell + (cell - sz) / 2, oy + y * cell + (cell - sz) / 2, sz, sz);
      }
    }
    // in "status" mode the few lit cells are what the scene is about: ring each one so it reads at any size
    if (mode === "status" && shown) {
      const k = ramp(f, a, 12);
      for (let i = 0; i < total; i++) {
        if (isLit[i] !== 1) continue;
        const x = ox + (i % cols + 0.5) * cell, y = oy + (Math.floor(i / cols) + 0.5) * cell;
        g.globalAlpha = 0.9 * k;
        g.strokeStyle = color;
        g.lineWidth = 4;
        g.beginPath();
        g.arc(x, y, 22 + 5 * Math.sin(f / 6), 0, Math.PI * 2);
        g.stroke();
        g.globalAlpha = 0.25 * k;
        g.fillStyle = color;
        g.beginPath();
        g.arc(x, y, 40, 0, Math.PI * 2);
        g.fill();
      }
    }
    g.globalAlpha = 1;
  });

  const out = 1 - ramp(f, dur - 10, 10);
  return (
    <AbsoluteFill style={{ opacity: out }}>
      {title && <div style={{ position: "absolute", left: T.safeX, top: 70, fontFamily: T.font, fontWeight: 700, fontSize: T.h2,
        color: P.paper, letterSpacing: -1.5, opacity: ramp(f, 0, 12) }}>{title}</div>}
      <canvas ref={ref} width={W} height={H} style={{ position: "absolute", inset: 0 }} />
      <div style={{ position: "absolute", right: T.safeX, top: 56, display: "flex", gap: 60, alignItems: "flex-end" }}>
        {counters.map((c, i) => {
          const s = Math.round(c.at * fps);
          if (f < s) return null;
          const k = ramp(f, s, Math.round((c.dur ?? 1.6) * fps), OUT);
          const v = Math.round(c.value * k);
          const col = c.tone === "gold" ? P.gold : c.tone === "green" ? P.greenBright : P.paper;
          return (
            <div key={i} style={{ opacity: ramp(f, s, 8), scale: `${0.9 + 0.1 * pop(f, fps, s)}`, transformOrigin: "0 100%" }}>
              <div style={{ fontFamily: T.monoFont, fontSize: 60, fontWeight: 600, color: col, fontVariantNumeric: "tabular-nums" }}>
                {c.prefix ?? ""}{v.toLocaleString("en-US")}
              </div>
              <div style={{ fontFamily: T.sansFont, fontSize: 28, color: `${P.paper}cc`, marginTop: 4 }}>{c.label}</div>
            </div>
          );
        })}
      </div>
      {legend && <div style={{ position: "absolute", left: T.safeX, top: title ? 168 : 120, fontFamily: T.monoFont, fontSize: 24,
        color: `${P.paper}99`, opacity: ramp(f, 20, 12) }}>{legend}</div>}
    </AbsoluteFill>
  );
};
