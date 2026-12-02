import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { P, T } from "../theme";
import { OUT, pop, ramp } from "../lib/anim";

export type ChecklistProps = { title: string; items: { text: string; evidence: string; at: number }[]; dur: number };

/** "What makes it different": each line ticks as it is said, with the file that proves it underneath. */
export const Checklist: React.FC<ChecklistProps> = ({ title, items, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const out = 1 - ramp(f, dur - 10, 10);
  return (
    <AbsoluteFill style={{ padding: `${T.safeY + 10}px ${T.safeX + 40}px`, opacity: out }}>
      <div style={{ fontFamily: T.font, fontWeight: 700, fontSize: T.h2, color: P.paper, letterSpacing: -1.5, opacity: ramp(f, 0, 12) }}>{title}</div>
      <div style={{ marginTop: 56, display: "flex", flexDirection: "column", gap: 34 }}>
        {items.map((it, i) => {
          const a = Math.round(it.at * fps);
          const t = ramp(f, a, Math.round(fps * 0.4), OUT);
          const tick = ramp(f, a + 4, Math.round(fps * 0.35));
          return (
            <div key={i} style={{ display: "flex", gap: 34, alignItems: "flex-start", opacity: f >= a ? 1 : 0.18, translate: `${(1 - t) * 30}px 0` }}>
              <svg width="64" height="64" viewBox="0 0 64 64" style={{ flexShrink: 0, scale: `${f >= a ? pop(f, fps, a) : 1}` }}>
                <rect x="3" y="3" width="58" height="58" rx="10" fill="none" stroke={f >= a ? P.greenBright : `${P.paper}55`} strokeWidth="4" />
                <path d="M16 33 L28 45 L49 20" fill="none" stroke={P.greenBright} strokeWidth="7" strokeLinecap="round" strokeLinejoin="round"
                  strokeDasharray={60} strokeDashoffset={60 * (1 - tick)} />
              </svg>
              <div>
                <div style={{ fontFamily: T.font, fontWeight: 700, fontSize: 58, color: P.paper, letterSpacing: -0.5, lineHeight: 1.1 }}>{it.text}</div>
                <div style={{ marginTop: 8, fontFamily: T.monoFont, fontSize: 26, color: P.goldSoft, opacity: ramp(f, a + 8, 10) }}>{it.evidence}</div>
              </div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
