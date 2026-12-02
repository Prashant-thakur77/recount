import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { P, T } from "../theme";
import { OUT, pop, ramp } from "../lib/anim";

/** Ours against a named baseline on the same data, with how it was measured in the footnote. The baseline draws
 *  first, ours last in green; values are shown exactly as the result file states them (`shown`). */
export const Proof: React.FC<{ title: string; metric: string; unit?: string; better: "higher" | "lower";
  rows: { label: string; value: number; shown?: string; ours?: boolean; note?: string }[]; footnote?: string; badge?: string; dur: number }> = ({
  title, metric, unit = "", better, rows, footnote, badge, dur,
}) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const max = Math.max(...rows.map((r) => r.value)) * 1.05;
  const ordered = [...rows.filter((r) => !r.ours), ...rows.filter((r) => r.ours)];
  const step = Math.round(fps * 0.7);
  const badgeAt = 12 + ordered.length * step + Math.round(fps * 0.4);
  const out = 1 - ramp(f, dur - 10, 10);
  return (
    <AbsoluteFill style={{ padding: `${T.safeY + 10}px ${T.safeX + 40}px`, opacity: out }}>
      <div style={{ fontFamily: T.font, fontWeight: 700, fontSize: T.h2, color: P.paper, letterSpacing: -1.5, opacity: ramp(f, 0, 12) }}>{title}</div>
      <div style={{ fontFamily: T.monoFont, fontSize: T.label, color: `${P.paper}99`, marginTop: 10, letterSpacing: 1.5, textTransform: "uppercase",
        opacity: ramp(f, 6, 12) }}>{metric} · {better} is better</div>
      <div style={{ display: "flex", flexDirection: "column", gap: 40, marginTop: 80 }}>
        {ordered.map((r, i) => {
          const s = 12 + i * step;
          const g = ramp(f, s, Math.round(fps * 0.9), OUT);
          return (
            <div key={r.label} style={{ opacity: ramp(f, s, 8) }}>
              <div style={{ display: "flex", alignItems: "center", gap: 30 }}>
                <div style={{ width: 420, textAlign: "right", fontFamily: T.sansFont, fontSize: 34, fontWeight: r.ours ? 700 : 500,
                  color: r.ours ? P.paper : `${P.paper}aa` }}>{r.label}</div>
                <div style={{ flex: 1, height: 70, background: `${P.paper}12`, borderRadius: 8, overflow: "hidden" }}>
                  <div style={{ width: `${Math.max(0.6, (r.value / max) * 100) * g}%`, height: "100%", borderRadius: 8,
                    background: r.ours ? `linear-gradient(90deg, ${P.green}, ${P.greenBright})` : `${P.paper}55`,
                    boxShadow: r.ours ? `0 0 40px ${P.greenBright}55` : undefined }} />
                </div>
                <div style={{ width: 300, fontFamily: T.monoFont, fontWeight: 600, fontSize: 50, color: r.ours ? P.paper : `${P.paper}aa`,
                  fontVariantNumeric: "tabular-nums" }}>{g > 0.98 ? (r.shown ?? `${r.value}${unit}`) : ""}</div>
              </div>
              {r.note && <div style={{ marginLeft: 450, marginTop: 8, fontFamily: T.monoFont, fontSize: 26, color: r.ours ? P.goldSoft : `${P.paper}88`,
                opacity: ramp(f, s + 14, 10) }}>{r.note}</div>}
            </div>
          );
        })}
      </div>
      {badge && (
        <div style={{ alignSelf: "flex-start", marginTop: 50, transformOrigin: "0 50%", scale: `${pop(f, fps, badgeAt, 10)}`,
          fontFamily: T.sansFont, fontWeight: 700, fontSize: 40, color: P.ink, background: P.gold, padding: "12px 28px", borderRadius: 999 }}>
          {badge}
        </div>
      )}
      {footnote && <div style={{ marginTop: 50, fontFamily: T.monoFont, fontSize: 24, color: `${P.paper}88`, opacity: ramp(f, badgeAt, 14) }}>{footnote}</div>}
    </AbsoluteFill>
  );
};
