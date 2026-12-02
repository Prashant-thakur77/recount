import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import type { Chip as ChipT } from "../film";
import { P, T } from "../theme";
import { envelope, pop, ramp } from "../lib/anim";

const TONES: Record<NonNullable<ChipT["tone"]>, [string, string]> = {
  qodo: [P.qodo, "#ffffff"], green: [P.green, "#ffffff"], red: [P.redBright, "#ffffff"], gold: [P.gold, P.ink], ink: [P.ink, P.paper],
};

/** A chip in a top corner naming what is doing the work right now ("Qodo · reviewing the pull request"). */
export const Chip: React.FC<ChipT> = ({ text, at, dur, tone = "qodo", corner = "tr" }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const a = Math.round(at * fps), b = a + Math.round(dur * fps);
  if (f < a || f > b + 8) return null;
  const [bg, fg] = TONES[tone];
  const dot = 0.5 + 0.5 * Math.sin(f / 4);
  return (
    <div style={{ position: "absolute", top: 44, [corner === "tr" ? "right" : "left"]: 56, opacity: envelope(f, a, b),
      scale: `${0.85 + 0.15 * pop(f, fps, a)}`, transformOrigin: corner === "tr" ? "100% 0" : "0 0", display: "flex", alignItems: "center", gap: 14,
      background: bg, color: fg, padding: "12px 24px", borderRadius: 999, fontFamily: T.sansFont, fontWeight: 600, fontSize: 28, zIndex: 8,
      boxShadow: "0 12px 30px rgba(0,0,0,.35)" }}>
      <span style={{ width: 14, height: 14, borderRadius: 7, background: fg, opacity: 0.35 + 0.65 * dot }} />
      {text}
    </div>
  );
};

/** What the footage is ("live site", "constructed appeal", "preview · simulated history"), bottom-left above captions. */
export const Label: React.FC<{ text: string; at?: number }> = ({ text, at = 0.3 }) => {
  const f = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const a = Math.round(at * fps);
  return (
    <div style={{ position: "absolute", left: 56, top: 48, opacity: envelope(f, a, durationInFrames), fontFamily: T.monoFont, fontSize: 24,
      letterSpacing: 1, color: P.paper, background: "#14181fdd", padding: "8px 16px", border: `1px solid ${P.paper}33`, zIndex: 7 }}>{text}</div>
  );
};

/** The film's signature: every scene is one more entry on a ledger. A small stamp prints at the top edge with a real
 *  entry's sequence number and hash from the A-001 lookback ledger, linked to the one before. */
export const LedgerTick: React.FC<{ seq: number; hash: string }> = ({ seq, hash }) => {
  const f = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const t = ramp(f, 4, Math.round(fps * 0.35));
  const typed = Math.floor(ramp(f, 8, Math.round(fps * 0.5)) * 12);
  return (
    <div style={{ position: "absolute", right: 56, bottom: 44, opacity: envelope(f, 4, durationInFrames - 4) * 0.9, translate: `0 ${(1 - t) * 16}px`,
      fontFamily: T.monoFont, fontSize: 20, color: `${P.paper}bb`, background: "#14181fcc", padding: "6px 12px", border: `1px solid ${P.paper}22`,
      zIndex: 7, display: "flex", gap: 10 }}>
      <span style={{ color: P.goldSoft }}>ledger #{seq}</span>
      <span>{hash.slice(0, typed)}{typed < 12 ? "▍" : "…"}</span>
    </div>
  );
};
