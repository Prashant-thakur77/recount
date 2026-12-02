import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { P, T } from "../theme";
import { interp, OUT, pop, ramp } from "../lib/anim";

export type QuoteProps = { big: string; caption: string; quote: string; cite: string; mark?: string; dur: number };

/** The rule, verbatim: a big figure, the quoted regulation text with the key words underlined, and its citation. */
export const Quote: React.FC<QuoteProps> = ({ big, caption, quote, cite, mark, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const out = 1 - ramp(f, dur - 10, 10);
  const parts = mark ? quote.split(mark) : [quote];
  const u = ramp(f, Math.round(fps * 1.4), Math.round(fps * 0.6), OUT);
  const drift = interp(f, [0, dur], [0, -30]);
  return (
    <AbsoluteFill style={{ justifyContent: "center", padding: `0 ${T.safeX + 40}px`, opacity: out, translate: `0 ${drift}px` }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 36 }}>
        <div style={{ fontFamily: T.font, fontWeight: 800, fontSize: 230, color: P.gold, lineHeight: 0.9, letterSpacing: -6,
          scale: `${pop(f, fps, 4)}`, transformOrigin: "0 100%" }}>{big}</div>
        <div style={{ fontFamily: T.sansFont, fontSize: 46, color: P.paper, fontWeight: 600, opacity: ramp(f, 10, 12) }}>{caption}</div>
      </div>
      <div style={{ marginTop: 50, background: P.paper, color: P.ink, padding: "40px 52px", maxWidth: 1500, borderLeft: `10px solid ${P.gold}`,
        fontFamily: T.font, fontSize: 44, lineHeight: 1.4, opacity: ramp(f, 14, 14), translate: `0 ${(1 - ramp(f, 14, 18)) * 30}px` }}>
        “{parts.map((p, i) => (
          <React.Fragment key={i}>
            {p}
            {i < parts.length - 1 && (
              <span style={{ fontWeight: 700, backgroundImage: `linear-gradient(${P.goldSoft}, ${P.goldSoft})`,
                backgroundSize: `${u * 100}% 40%`, backgroundPosition: "0 88%", backgroundRepeat: "no-repeat" }}>{mark}</span>
            )}
          </React.Fragment>
        ))}”
        <div style={{ marginTop: 22, fontFamily: T.monoFont, fontSize: 28, color: P.muted }}>{cite}</div>
      </div>
    </AbsoluteFill>
  );
};
