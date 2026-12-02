import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { P, T } from "../theme";
import { interp, OUT, pop, ramp } from "../lib/anim";

export type PipelineProps = {
  title: string;
  stops: { label: string; tech: string; at: number; hero?: boolean; guard?: boolean }[];
  token: string; // what travels down the line, e.g. "appeal A-001"
  dur: number;
};

/** Under the hood, drawn as the record's route: a ruled line across the paper with one stop per step. Each stop
 *  lights as the narration names it and the token (one appeal) travels to it. Qodo's stops glow violet; the guard
 *  (only a person merges) is a red gate the token waits at. */
export const Pipeline: React.FC<PipelineProps> = ({ title, stops, token, dur }) => {
  const f = useCurrentFrame();
  const { fps, width: W } = useVideoConfig();
  const out = 1 - ramp(f, dur - 10, 10);
  const n = stops.length;
  const cols = Math.ceil(n / 2);
  const x0 = T.safeX + 170, x1 = W - T.safeX - 170;
  const pos = (i: number): [number, number] => {
    const row = i < cols ? 0 : 1;
    const c = row === 0 ? i : n - 1 - i; // snake: left to right, then right to left
    const span = row === 0 ? cols - 1 : n - cols - 1;
    const x = row === 0 ? x0 + (c / Math.max(1, cols - 1)) * (x1 - x0) : x1 - ((i - cols) / Math.max(1, span)) * (x1 - x0);
    return [x, row === 0 ? 400 : 760];
  };
  const times = stops.map((s) => Math.round(s.at * fps));
  // token position: between the stop last reached and the next, moving in the half second before each stop lights
  let ti = 0;
  for (let i = 0; i < n; i++) if (f >= times[i]) ti = i;
  const next = Math.min(n - 1, ti + 1);
  const move = Math.round(fps * 0.5);
  const k = next === ti ? 0 : ramp(f, times[next] - move, move, OUT);
  const [ax, ay] = pos(ti), [bx, by] = pos(next);
  const tx = interp(k, [0, 1], [ax, bx]), ty = interp(k, [0, 1], [ay, by]);
  return (
    <AbsoluteFill style={{ opacity: out }}>
      <div style={{ position: "absolute", left: T.safeX, top: 70, fontFamily: T.font, fontWeight: 700, fontSize: T.h2, color: P.paper,
        letterSpacing: -1.5, opacity: ramp(f, 0, 12) }}>{title}</div>
      <svg width={W} height={1080} style={{ position: "absolute", inset: 0 }}>
        {stops.slice(1).map((_, i) => {
          const [x1p, y1p] = pos(i), [x2p, y2p] = pos(i + 1);
          const d = ramp(f, times[i + 1] - move, move);
          const len = Math.hypot(x2p - x1p, y2p - y1p);
          const bend = y1p !== y2p ? `M${x1p},${y1p} C${x1p + 200},${y1p} ${x2p + 200},${y2p} ${x2p},${y2p}` : `M${x1p},${y1p} L${x2p},${y2p}`;
          return <path key={i} d={bend} fill="none" stroke={`${P.paper}66`} strokeWidth={4} strokeDasharray={len * 1.6} strokeDashoffset={len * 1.6 * (1 - d)} />;
        })}
      </svg>
      {stops.map((s, i) => {
        const [x, y] = pos(i);
        const a = times[i];
        const p = f >= a ? pop(f, fps, a) : 0;
        const active = ti === i;
        const ring = s.hero ? P.qodo : s.guard ? P.redBright : P.greenBright;
        return (
          <div key={i} style={{ position: "absolute", left: x, top: y, translate: "-50% -50%", textAlign: "center", width: 320,
            opacity: f >= a ? 1 : 0.22 }}>
            <div style={{ margin: "0 auto", width: 34, height: 34, borderRadius: 17, background: f >= a ? ring : P.nightLine,
              boxShadow: active ? `0 0 0 ${10 + 6 * Math.sin(f / 5)}px ${ring}44` : undefined, scale: `${0.7 + 0.3 * p}` }} />
            <div style={{ marginTop: 18, fontFamily: T.sansFont, fontWeight: 700, fontSize: 34, color: P.paper, whiteSpace: "nowrap" }}>{s.label}</div>
            <div style={{ marginTop: 6, fontFamily: T.monoFont, fontSize: 24, color: s.hero ? P.qodoSoft : P.goldSoft, whiteSpace: "nowrap" }}>{s.tech}</div>
          </div>
        );
      })}
      <div style={{ position: "absolute", left: tx, top: ty - 62, translate: "-50% -100%", fontFamily: T.monoFont, fontSize: 24, color: P.ink,
        background: P.gold, padding: "6px 14px", borderRadius: 6, whiteSpace: "nowrap", opacity: ramp(f, times[0], 10),
        boxShadow: "0 10px 30px rgba(0,0,0,.4)" }}>{token}</div>
    </AbsoluteFill>
  );
};
