import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { P, T } from "../theme";
import { OUT, pop, ramp } from "../lib/anim";

/** The close on court paper: the name, the line, the live site in full (it is what a judge types), the repository. */
export const EndCard: React.FC<{ name: string; tagline: string; live: string; links: string[]; dur: number }> = ({ name, tagline, live, links }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rule = ramp(f, 8, Math.round(fps * 0.8), OUT);
  return (
    <AbsoluteFill style={{ background: P.paper, color: P.ink, justifyContent: "center", alignItems: "center",
      backgroundImage: `repeating-linear-gradient(180deg, transparent 0 55px, ${P.rule}55 55px 56px)` }}>
      <div style={{ display: "flex", alignItems: "center", gap: 34, opacity: ramp(f, 0, 12), translate: `0 ${(1 - ramp(f, 0, 16)) * 30}px` }}>
        <div style={{ width: 150, height: 150, background: P.ink, color: P.paper, display: "flex", alignItems: "center", justifyContent: "center",
          fontFamily: T.font, fontWeight: 700, fontSize: 112 }}>R</div>
        <div style={{ fontFamily: T.font, fontWeight: 700, fontSize: 190, letterSpacing: -5, lineHeight: 1 }}>{name}</div>
      </div>
      <div style={{ width: 1100 * rule, height: 4, background: P.ink, marginTop: 30 }} />
      <div style={{ marginTop: 30, fontFamily: T.font, fontSize: 56, opacity: ramp(f, 12, 12) }}>{tagline}</div>
      <div style={{ marginTop: 56, fontFamily: T.sansFont, fontSize: 28, fontWeight: 600, letterSpacing: 3, color: P.muted, textTransform: "uppercase",
        opacity: ramp(f, 20, 10) }}>Try it live</div>
      <div style={{ marginTop: 14, fontFamily: T.monoFont, fontSize: 34, fontWeight: 600, color: P.paper, background: P.green, padding: "18px 34px",
        borderRadius: 10, scale: `${pop(f, fps, 22)}`, boxShadow: "0 20px 50px rgba(13,92,67,.35)" }}>{live}</div>
      <div style={{ marginTop: 40, display: "flex", gap: 50, fontFamily: T.monoFont, fontSize: 32, opacity: ramp(f, 32, 12) }}>
        {links.map((l) => <span key={l}>{l}</span>)}
      </div>
    </AbsoluteFill>
  );
};
