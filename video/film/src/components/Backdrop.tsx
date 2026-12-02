import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { P } from "../theme";

/** Two grounds from the record room. "night": ink with a slow lamp pool and faint ledger rules. "paper": the site's
 *  court paper with ruled lines. Both always move a little. */
export const Backdrop: React.FC<{ ground?: "night" | "paper" }> = ({ ground = "night" }) => {
  const f = useCurrentFrame();
  const a = f / 240;
  const x = 40 + Math.sin(a) * 12, y = 36 + Math.cos(a * 0.8) * 10;
  const paper = ground === "paper";
  return (
    <AbsoluteFill style={{ backgroundColor: paper ? P.paper : P.ink }}>
      <AbsoluteFill style={{
        backgroundImage: `repeating-linear-gradient(180deg, transparent 0 55px, ${paper ? P.rule + "88" : "#ffffff0b"} 55px 56px)`,
        backgroundPosition: `0 ${(f * 0.3) % 56}px`,
      }} />
      {!paper && (
        <>
          <AbsoluteFill style={{ background: `radial-gradient(55% 60% at ${x}% ${y}%, #e0a52618, transparent 70%)` }} />
          <AbsoluteFill style={{ background: `radial-gradient(45% 45% at ${100 - x}% ${100 - y}%, ${P.green}40, transparent 70%)` }} />
        </>
      )}
      <AbsoluteFill style={{ background: "radial-gradient(130% 100% at 50% 45%, transparent 60%, rgba(0,0,0,.30))" }} />
    </AbsoluteFill>
  );
};
