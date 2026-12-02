import React from "react";
import { Composition } from "remotion";
import { Film, totalFrames } from "./Film";
import { film } from "./film";

export const Root: React.FC = () => (
  <Composition id="Film" component={Film} fps={film.fps} width={film.width} height={film.height}
    durationInFrames={Math.max(1, totalFrames(film.fps))} />
);
