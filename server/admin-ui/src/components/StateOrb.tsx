import type { CSSProperties } from "react";
import type { DeviceState } from "../api/types";

/** Map a dBFS level (about -70 quiet room to -10 shouting) to 0..1. */
export function levelToUnit(db: number): number {
  return Math.max(0, Math.min(1, (db + 70) / 60));
}

export function StateOrb({ state, levelDb }: { state: DeviceState; levelDb: number }) {
  const style = { "--c": `var(--st-${state})`, "--level": levelToUnit(levelDb) } as CSSProperties;
  return (
    <div className="orb" data-state={state} style={style} role="img" aria-label={`Device is ${state.replace("_", " ")}`}>
      <div className="core" />
    </div>
  );
}
