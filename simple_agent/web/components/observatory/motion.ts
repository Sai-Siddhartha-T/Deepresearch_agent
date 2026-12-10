import { createContext, useContext } from "react";

export type ObservatoryStatus = "idle" | "typing" | "researching";

export interface CosmicFrame {
  time: number;
  focus: number;
  typing: number;
  pulse: number;
  scroll: number;
  width: number;
  height: number;
  inputX: number;
  inputY: number;
  pointerX: number;
  pointerY: number;
  coreX: number;
  coreY: number;
  objectScale: number;
}

export const CosmicMotionContext = createContext<CosmicFrame>({
  time: 0,
  focus: 0,
  typing: 0,
  pulse: 0,
  scroll: 0,
  width: 10,
  height: 6,
  inputX: -2,
  inputY: -1,
  pointerX: 0,
  pointerY: 0,
  coreX: 1.8,
  coreY: 0,
  objectScale: 1,
});

export const useCosmicFrame = () => useContext(CosmicMotionContext);

export function sceneFov(width: number): number {
  return Math.max(
    38,
    Math.min(56, 53 - Math.log2(Math.max(320, width) / 390) * 5),
  );
}
