import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { P, T } from "../theme";
import { interp, OUT, pop, ramp } from "../lib/anim";

export type DecisionProps = {
  heading: string;          // e.g. "Fair hearing decision A-001"
  tag: string;              // "CONSTRUCTED"
  lines: { text: string; at: number; mark?: string; kind?: "label" | "body" }[];
  stampAt: number;
  stamp: string;            // "APPEAL WON"
  total?: { text: string; at: number };
  dur: number;
};

/** The cold open: the won decision on court paper. Lines type in as they are read, the disputed amount is ringed in
 *  red ink, then the stamp lands. Text comes from data/appeals/A-001.md (make_film.py), never typed here. */
export const Decision: React.FC<DecisionProps> = ({ heading, tag, lines, stampAt, stamp, total, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = (t: number) => Math.round(t * fps);
  const push = interp(f, [0, dur], [1.0, 1.08]);
  const tilt = interp(f, [0, dur], [-1.2, 0.4]);
  const enter = ramp(f, 0, s(0.8), OUT);
  const st = pop(f, fps, s(stampAt), 9);
  const shake = f >= s(stampAt) && f < s(stampAt) + 6 ? Math.sin(f * 3) * 6 : 0;
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <div style={{ width: 1180, height: 780, marginTop: -60, background: P.paper, borderRadius: 6, position: "relative", padding: "70px 90px",
        boxShadow: "0 50px 140px rgba(0,0,0,.55)", rotate: `${tilt}deg`, scale: `${push * (0.94 + 0.06 * enter)}`, opacity: enter,
        translate: `${shake}px ${(1 - enter) * 60}px`,
        backgroundImage: `repeating-linear-gradient(180deg, transparent 0 55px, ${P.rule}66 55px 56px)` }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
          <div style={{ fontFamily: T.font, fontWeight: 700, fontSize: 54, color: P.ink, letterSpacing: -1 }}>{heading}</div>
          <div style={{ fontFamily: T.monoFont, fontSize: 24, color: P.amber, background: P.amberBg, padding: "6px 14px", letterSpacing: 2 }}>{tag}</div>
        </div>
        <div style={{ height: 3, background: P.ink, margin: "22px 0 34px" }} />
        {lines.map((l, i) => {
          const a = s(l.at);
          const chars = Math.floor(interp(f, [a, a + Math.max(8, l.text.length * 0.9)], [0, l.text.length]));
          if (f < a) return null;
          const shown = l.text.slice(0, chars);
          const ring = l.mark ? ramp(f, a + l.text.length + 6, s(0.6)) : 0;
          const parts = l.mark ? shown.split(l.mark) : [shown];
          return (
            <div key={i} style={{ fontFamily: l.kind === "label" ? T.sansFont : T.font, fontSize: l.kind === "label" ? 26 : 38,
              fontWeight: l.kind === "label" ? 600 : 400, letterSpacing: l.kind === "label" ? 3 : 0,
              textTransform: l.kind === "label" ? "uppercase" : "none", color: l.kind === "label" ? P.muted : P.ink,
              lineHeight: 1.45, marginTop: l.kind === "label" ? 26 : 4 }}>
              {parts.map((p, k) => (
                <React.Fragment key={k}>
                  {p}
                  {k < parts.length - 1 && (
                    <span style={{ position: "relative", fontWeight: 700 }}>
                      {l.mark}
                      <svg width="190" height="96" viewBox="0 0 190 96" style={{ position: "absolute", left: -34, top: -18, overflow: "visible" }}>
                        <path d="M20 50 C 12 12, 170 6, 176 46 S 30 98, 14 52" fill="none" stroke={P.redBright} strokeWidth={5}
                          strokeLinecap="round" strokeDasharray={520} strokeDashoffset={520 * (1 - ring)} />
                      </svg>
                    </span>
                  )}
                </React.Fragment>
              ))}
            </div>
          );
        })}
        {f >= s(stampAt) && (
          <div style={{ position: "absolute", right: 80, bottom: 90, rotate: "-11deg", scale: `${2.2 - 1.2 * st}`, opacity: Math.min(1, st * 1.4),
            border: `8px solid ${P.green}`, color: P.green, padding: "14px 34px", fontFamily: T.sansFont, fontWeight: 700, fontSize: 64,
            letterSpacing: 6, mixBlendMode: "multiply", filter: "url(#rough)" }}>{stamp}</div>
        )}
        <svg width="0" height="0"><filter id="rough"><feTurbulence baseFrequency="0.8" numOctaves="2" seed="3" /><feDisplacementMap in="SourceGraphic" scale="5" /></filter></svg>
      </div>
      {total && f >= s(total.at) && (
        <div style={{ position: "absolute", top: 40, right: 120, fontFamily: T.monoFont, fontSize: 40, color: P.paper, background: P.ink,
          padding: "14px 30px", border: `2px solid ${P.gold}`, opacity: ramp(f, s(total.at), 10), scale: `${pop(f, fps, s(total.at))}` }}>
          {total.text}
        </div>
      )}
    </AbsoluteFill>
  );
};
