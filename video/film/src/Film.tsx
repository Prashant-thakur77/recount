import React from "react";
import { AbsoluteFill, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Audio } from "@remotion/media";
import { linearTiming, TransitionSeries, type TransitionPresentation, type TransitionPresentationComponentProps } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import { wipe } from "@remotion/transitions/wipe";
import { film, type Scene, type Transition } from "./film";
import { INOUT } from "./lib/anim";
import { P } from "./theme";
import { Backdrop } from "./components/Backdrop";
import { Chip, Label, LedgerTick } from "./components/Marks";
import { Kinetic } from "./scenes/Kinetic";
import { Screen } from "./scenes/Screen";
import { Decision } from "./scenes/Decision";
import { DotField } from "./scenes/DotField";
import { Quote } from "./scenes/Quote";
import { Engines } from "./scenes/Engines";
import { Ledger } from "./scenes/Ledger";
import { Checklist } from "./scenes/Checklist";
import { Pipeline } from "./scenes/Pipeline";
import { Proof } from "./scenes/Proof";
import { EndCard } from "./scenes/EndCard";

// Scene i always STARTS at the sum of the previous durations, so voice lines timed to scene starts stay in sync:
// each sequence is lengthened by its outgoing transition, which overlaps the next scene's first frames.

/** The signature transition: the next scene feeds up from below like a printed ledger slip, its top edge perforated,
 *  while the current one is pushed up and dimmed, as a new entry pushes the last one up the roll. */
type FeedP = Record<string, never>;
const Feed: React.FC<TransitionPresentationComponentProps<FeedP>> = ({ children, presentationProgress: p, presentationDirection }) => {
  const entering = presentationDirection === "entering";
  if (!entering) {
    return <AbsoluteFill style={{ translate: `0 ${-p * 22}%`, filter: `brightness(${1 - 0.45 * p})` }}>{children}</AbsoluteFill>;
  }
  const y = (1 - p) * 100;
  return (
    <AbsoluteFill style={{ translate: `0 ${y}%`, boxShadow: "0 -30px 80px rgba(0,0,0,.5)" }}>
      {children}
      <div style={{ position: "absolute", left: 0, right: 0, top: -14, height: 14, opacity: p < 1 ? 1 : 0,
        backgroundImage: `radial-gradient(circle at 10px 14px, transparent 7px, ${P.paper} 7.5px)`, backgroundSize: "20px 14px" }} />
    </AbsoluteFill>
  );
};
const feed = (): TransitionPresentation<FeedP> => ({ component: Feed, props: {} });

type ZP = { kind: "zoom" | "blur" };
const Through: React.FC<TransitionPresentationComponentProps<ZP>> = ({ children, presentationProgress: p, presentationDirection, passedProps }) => {
  const entering = presentationDirection === "entering";
  const s = entering ? 0.88 + 0.12 * p : 1 + 0.2 * p;
  const o = entering ? p : 1 - p;
  const b = (entering ? 1 - p : p) * (passedProps.kind === "blur" ? 16 : 6);
  return <AbsoluteFill style={{ opacity: o, scale: `${passedProps.kind === "zoom" ? s : 1}`, filter: `blur(${b}px)` }}>{children}</AbsoluteFill>;
};
const through = (kind: ZP["kind"]): TransitionPresentation<ZP> => ({ component: Through, props: { kind } });

const tFrames = (t: Transition | undefined, fps: number) => (!t || t.type === "cut" ? 0 : Math.round((t.dur ?? 0.5) * fps));

const present = (t: Transition): TransitionPresentation<any> => {
  switch (t.type) {
    case "feed": return feed();
    case "slide": return slide({ direction: t.dir ?? "from-right" });
    case "wipe": return wipe({ direction: t.dir ?? "from-left" });
    case "zoom": return through("zoom");
    case "blur": return through("blur");
    default: return fade();
  }
};

/** Nothing static: every scene breathes with a slow push unless it sets "drift": false. */
const Drift: React.FC<{ on: boolean; dur: number; amount?: number; children: React.ReactNode }> = ({ on, dur, amount = 0.03, children }) => {
  const f = useCurrentFrame();
  if (!on) return <AbsoluteFill>{children}</AbsoluteFill>;
  const k = Math.min(1, f / Math.max(1, dur));
  return <AbsoluteFill style={{ scale: `${1 + amount * k}`, translate: `${-amount * 200 * k}px ${-amount * 100 * k}px` }}>{children}</AbsoluteFill>;
};

const SceneBody: React.FC<{ s: Scene; dur: number }> = ({ s, dur }) => {
  switch (s.type) {
    case "kinetic": return <Kinetic lines={s.lines} emphasis={s.emphasis} kicker={s.kicker} align={s.align} sub={s.sub} dur={dur} />;
    case "screen": return <Screen {...s} dur={dur} />;
    case "decision": return <Decision {...s} dur={dur} />;
    case "dots": return <DotField {...s} dur={dur} />;
    case "quote": return <Quote {...s} dur={dur} />;
    case "engines": return <Engines {...s} dur={dur} />;
    case "ledger": return <Ledger {...s} dur={dur} />;
    case "checklist": return <Checklist {...s} dur={dur} />;
    case "pipeline": return <Pipeline {...s} dur={dur} />;
    case "proof": return <Proof {...s} dur={dur} />;
    case "endcard": return <EndCard {...s} dur={dur} />;
  }
};

const STILL = ["dots", "screen", "engines", "pipeline", "decision"];

export const Film: React.FC = () => {
  const { fps } = useVideoConfig();
  const items: React.ReactNode[] = [];
  film.scenes.forEach((s, i) => {
    const out = i < film.scenes.length - 1 ? tFrames(s.transition, fps) : 0;
    const dur = Math.round(s.duration * fps);
    items.push(
      <TransitionSeries.Sequence key={s.id} durationInFrames={dur + out} name={`${s.id} · ${s.type}`}>
        <AbsoluteFill>
          {s.backdrop !== false && <Backdrop ground={s.ground ?? "night"} />}
          <Drift on={s.drift ?? !STILL.includes(s.type)} dur={dur} amount={0.03}>
            <SceneBody s={s} dur={dur} />
          </Drift>
          {(s.chips ?? []).map((c, k) => <Chip key={k} {...c} />)}
          {s.label && <Label {...s.label} />}
          {s.ledger && <LedgerTick {...s.ledger} />}
        </AbsoluteFill>
      </TransitionSeries.Sequence>,
    );
    if (out > 0) {
      items.push(<TransitionSeries.Transition key={`${s.id}-t`} presentation={present(s.transition!)} timing={linearTiming({ durationInFrames: out, easing: INOUT })} />);
    }
  });
  return (
    <AbsoluteFill style={{ backgroundColor: P.ink }}>
      <TransitionSeries>{items}</TransitionSeries>
      {film.previewAudio && <Audio src={staticFile(film.previewAudio)} />}
    </AbsoluteFill>
  );
};

export const totalFrames = (fps: number) => film.scenes.reduce((a, s) => a + Math.round(s.duration * fps), 0);
