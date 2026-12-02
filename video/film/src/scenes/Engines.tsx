import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { P, T } from "../theme";
import { interp, OUT, pop, ramp } from "../lib/anim";

export type EnginesProps = {
  left: { name: string; lang: string };
  right: { name: string; lang: string };
  rows: { id: string; cents: number | null; status: string }[]; // golden households, as both engines must answer
  compared: number;
  disagree: number;
  countAt: number;
  footnote: string;
  dur: number;
};

const money = (c: number | null) =>
  c === null ? "—" : `$${Math.floor(c / 100).toLocaleString("en-US")}.${String(c % 100).padStart(2, "0")}`;

/** Two engines written apart, side by side: the same household goes into both, the same cents come out, and a mark
 *  lands between them. The counter runs to the number compared in evals/results/e2.json. */
export const Engines: React.FC<EnginesProps> = ({ left, right, rows, compared, disagree, countAt, footnote, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const each = Math.max(5, Math.round(fps * 0.32));
  const rowH = 64;
  const scroll = Math.max(0, (f / each - 9) * rowH);
  const out = 1 - ramp(f, dur - 10, 10);
  const k = ramp(f, Math.round(countAt * fps), Math.round(fps * 1.6), OUT);
  const panel = (side: "l" | "r") => {
    const e = side === "l" ? left : right;
    return (
      <div style={{ width: 640, height: 660, background: P.night, border: `1px solid ${P.nightLine}`, borderRadius: 16, overflow: "hidden",
        boxShadow: "0 30px 80px rgba(0,0,0,.5)" }}>
        <div style={{ padding: "22px 30px", borderBottom: `1px solid ${P.nightLine}`, display: "flex", justifyContent: "space-between",
          fontFamily: T.monoFont, fontSize: 30, color: P.paper }}>
          <span>{e.name}</span>
          <span style={{ color: side === "l" ? P.goldSoft : P.qodoSoft }}>{e.lang}</span>
        </div>
        <div style={{ position: "relative", height: 580, overflow: "hidden" }}>
          <div style={{ translate: `0 ${-scroll}px` }}>
            {rows.map((r, i) => {
              const a = i * each;
              return (
                <div key={r.id} style={{ height: rowH, display: "flex", alignItems: "center", justifyContent: "space-between", padding: "0 30px",
                  fontFamily: T.monoFont, fontSize: 26, color: `${P.paper}dd`, opacity: ramp(f, a, 6),
                  translate: `${(1 - ramp(f, a, 8, OUT)) * (side === "l" ? -40 : 40)}px 0` }}>
                  <span style={{ color: `${P.paper}88` }}>{r.id}</span>
                  <span style={{ fontWeight: 600, color: P.paper }}>{r.status === "ELIGIBLE" ? money(r.cents) : r.status}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  };
  return (
    <AbsoluteFill style={{ opacity: out }}>
      <div style={{ position: "absolute", top: 200, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 150 }}>
        {panel("l")}
        {panel("r")}
      </div>
      <div style={{ position: "absolute", top: 286, left: "50%", translate: "-50% 0", height: 580, overflow: "hidden", width: 110 }}>
        <div style={{ translate: `0 ${-scroll}px` }}>
          {rows.map((r, i) => {
            const a = i * each + 6;
            return (
              <div key={r.id} style={{ height: rowH, display: "flex", alignItems: "center", justifyContent: "center",
                fontSize: 40, fontWeight: 700, color: P.greenBright, scale: `${pop(f, fps, a)}`, opacity: f >= a ? 1 : 0 }}>=</div>
            );
          })}
        </div>
      </div>
      <div style={{ position: "absolute", top: 40, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 120,
        opacity: ramp(f, Math.round(countAt * fps), 8) }}>
        <div style={{ textAlign: "center" }}>
          <div style={{ fontFamily: T.monoFont, fontSize: 64, fontWeight: 600, color: P.paper, fontVariantNumeric: "tabular-nums" }}>
            {Math.round(compared * k).toLocaleString("en-US")}
          </div>
          <div style={{ fontFamily: T.sansFont, fontSize: 28, color: `${P.paper}bb` }}>households compared</div>
        </div>
        <div style={{ textAlign: "center" }}>
          <div style={{ fontFamily: T.monoFont, fontSize: 64, fontWeight: 600, color: P.greenBright }}>{disagree}</div>
          <div style={{ fontFamily: T.sansFont, fontSize: 28, color: `${P.paper}bb` }}>disagreements</div>
        </div>
      </div>
      <div style={{ position: "absolute", top: 868, left: 0, right: 0, textAlign: "center", fontFamily: T.monoFont, fontSize: 22,
        color: `${P.paper}88`, opacity: interp(f, [countAt * fps + 20, countAt * fps + 34], [0, 1]) }}>{footnote}</div>
    </AbsoluteFill>
  );
};
