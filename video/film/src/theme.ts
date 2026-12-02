import { loadFont as serif } from "@remotion/google-fonts/SourceSerif4";
import { loadFont as plexSans } from "@remotion/google-fonts/IBMPlexSans";
import { loadFont as plexMono } from "@remotion/google-fonts/IBMPlexMono";
import { film } from "./film";

// Recount's own look (web/src/styles.css): court paper, ink, a deep green accent, amber and red for warnings.
// The site sets its headings in a book serif and its figures in a monospace; the film does the same.
const display = serif("normal", { weights: ["400", "600", "700", "800"], subsets: ["latin"] });
const sans = plexSans("normal", { weights: ["400", "500", "600", "700"], subsets: ["latin"] });
const code = plexMono("normal", { weights: ["400", "500", "600"], subsets: ["latin"] });

/** The record room: paper and ink from the site, gold for money going back to a household, Qodo's violet. */
export const P = {
  paper: "#f7f5ef", paper2: "#efeadf", rule: "#d9d4c7",
  ink: "#14181f", ink2: "#2a313c", muted: "#4a5260",
  green: "#0d5c43", greenBright: "#1f9a72", greenSoft: "#cfe6dc",
  amber: "#7a4b00", amberBg: "#fff4dc", red: "#8a1c1c", redBright: "#d23b3b", redBg: "#fbe9e7",
  gold: "#e0a526", goldSoft: "#f6dc9c", qodo: "#634fd1", qodoSoft: "#b9aef5",
  night: "#10141b", nightLine: "#262d38",
};

export const T = {
  ...film.theme,
  font: display.fontFamily,
  sansFont: sans.fontFamily,
  monoFont: code.fontFamily,
  h1: 112, h2: 76, h3: 52, body: 40, small: 30, label: 26,
  safeX: 96, safeY: 84,
};
