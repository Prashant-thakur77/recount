// The whole film is data: film.json, written by video/make_film.py. Scenes are typed below.
// Times are seconds in film.json; components convert with fps.
import filmJson from "../film.json";

export type Transition =
  | { type: "cut" }
  | { type: "fade" | "zoom" | "blur" | "feed"; dur?: number }
  | { type: "slide" | "wipe"; dur?: number; dir?: "from-left" | "from-right" | "from-top" | "from-bottom" };

export type Overlay =
  | { kind: "label"; text: string; at: number; dur: number; x: number; y: number; tone?: "accent" | "good" | "bad" | "plain" }
  | { kind: "arrow"; at: number; dur: number; from: [number, number]; to: [number, number] };

export type Chip = { text: string; at: number; dur: number; tone?: "qodo" | "green" | "red" | "gold" | "ink"; corner?: "tl" | "tr" };

type Base = { id: string; duration: number; transition?: Transition; overlays?: Overlay[]; backdrop?: boolean; drift?: boolean;
  riserInto?: boolean; sfx?: { at: number; sfx: string; db?: number }[]; min?: number; ground?: "night" | "paper";
  chips?: Chip[]; label?: { text: string; at?: number }; ledger?: { seq: number; hash: string } };

export type Scene = Base &
  (
    | { type: "kinetic"; lines: string[]; emphasis?: string[]; kicker?: string; align?: "center" | "left"; sub?: string }
    | { type: "screen"; src: string; events?: string; trimBefore?: number; playbackRate?: number;
        zooms?: { at: number; dur?: number; box: { x: number; y: number; w: number; h: number }; scale?: number }[];
        callouts?: { at: number; dur?: number; text: string; x: number; y: number }[];
        title?: string; chrome?: boolean; url?: string; full?: boolean }
    | ({ type: "decision" } & Omit<import("./scenes/Decision").DecisionProps, "dur">)
    | ({ type: "dots" } & Omit<import("./scenes/DotField").DotFieldProps, "dur">)
    | ({ type: "quote" } & Omit<import("./scenes/Quote").QuoteProps, "dur">)
    | ({ type: "engines" } & Omit<import("./scenes/Engines").EnginesProps, "dur">)
    | ({ type: "ledger" } & Omit<import("./scenes/Ledger").LedgerProps, "dur">)
    | ({ type: "checklist" } & Omit<import("./scenes/Checklist").ChecklistProps, "dur">)
    | ({ type: "pipeline" } & Omit<import("./scenes/Pipeline").PipelineProps, "dur">)
    | { type: "proof"; title: string; metric: string; unit?: string; better: "higher" | "lower";
        rows: { label: string; value: number; shown?: string; ours?: boolean; note?: string }[]; footnote?: string; badge?: string }
    | { type: "endcard"; name: string; tagline: string; live: string; links: string[] }
  );

export type Film = {
  title: string;
  fps: number;
  width: number;
  height: number;
  theme: { bg: string; surface: string; fg: string; muted: string; accent: string; accent2: string; good: string; bad: string };
  previewAudio?: string;
  scenes: Scene[];
};

export const film = filmJson as unknown as Film;
export const sec = (s: number) => Math.round(s * film.fps);
