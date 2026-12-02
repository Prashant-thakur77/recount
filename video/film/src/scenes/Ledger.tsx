import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { P, T } from "../theme";
import { OUT, pop, ramp } from "../lib/anim";

export type LedgerProps = {
  title: string;
  file: string;
  entries: { seq: number; actor: string; action: string; to: string; hash: string; prev: string; why?: string }[];
  stampAt: number;
  stamp: string;
  dur: number;
};

/** The appeal's own hash-chained ledger, entry by entry, read from evidence/appeals/A-022/appeal-ledger.jsonl.
 *  Each row's prev_hash links to the row above; the refused move is the last row, in red, with its reason. */
export const Ledger: React.FC<LedgerProps> = ({ title, file, entries, stampAt, stamp, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const each = Math.round(fps * 0.42);
  const out = 1 - ramp(f, dur - 10, 10);
  const st = pop(f, fps, Math.round(stampAt * fps), 9);
  return (
    <AbsoluteFill style={{ padding: `${T.safeY}px ${T.safeX}px`, opacity: out }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <div style={{ fontFamily: T.font, fontWeight: 700, fontSize: T.h2 - 8, color: P.paper, letterSpacing: -1, opacity: ramp(f, 0, 12) }}>{title}</div>
        <div style={{ fontFamily: T.monoFont, fontSize: 24, color: `${P.paper}88` }}>{file}</div>
      </div>
      <div style={{ marginTop: 40, display: "flex", flexDirection: "column", gap: 14 }}>
        {entries.map((e, i) => {
          const a = 8 + i * each;
          const refused = e.action === "appeal-refused";
          const t = ramp(f, a, Math.round(fps * 0.35), OUT);
          const link = ramp(f, a + 4, 8);
          return (
            <div key={e.seq} style={{ position: "relative", opacity: t, translate: `0 ${(1 - t) * 24}px` }}>
              {i > 0 && <div style={{ position: "absolute", left: 46, top: -16, width: 3, height: 18 * link, background: refused ? P.redBright : P.greenBright }} />}
              <div style={{ display: "grid", gridTemplateColumns: "90px 170px 330px 1fr 380px", alignItems: "center", gap: 20,
                background: refused ? `${P.redBright}22` : P.night, border: `1px solid ${refused ? P.redBright : P.nightLine}`, borderRadius: 10,
                padding: "16px 26px", fontFamily: T.monoFont, fontSize: 27, color: P.paper }}>
                <span style={{ color: `${P.paper}88` }}>#{e.seq}</span>
                <span style={{ color: e.actor === "agent" ? P.qodoSoft : P.goldSoft }}>{e.actor}</span>
                <span style={{ color: refused ? P.redBright : `${P.paper}cc` }}>{e.action}</span>
                <span style={{ fontWeight: 600 }}>→ {e.to}</span>
                <span style={{ color: `${P.paper}77`, fontSize: 22, textAlign: "right" }}>{e.hash.slice(0, 16)}…</span>
              </div>
              {refused && e.why && (
                <div style={{ marginTop: 10, marginLeft: 26, fontFamily: T.monoFont, fontSize: 30, color: P.redBright, opacity: ramp(f, a + 10, 10) }}>
                  why: “{e.why}”
                </div>
              )}
            </div>
          );
        })}
      </div>
      {f >= Math.round(stampAt * fps) && (
        <div style={{ position: "absolute", right: 120, bottom: 120, rotate: "-8deg", scale: `${2 - st}`, opacity: Math.min(1, st * 1.4),
          border: `7px solid ${P.redBright}`, color: P.redBright, padding: "10px 30px", fontFamily: T.sansFont, fontWeight: 700, fontSize: 60,
          letterSpacing: 6 }}>{stamp}</div>
      )}
    </AbsoluteFill>
  );
};
