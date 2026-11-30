import type { DeviceState } from "../api/types";
import { PIPELINE, STATE_TEXT } from "../lib/describe";

/** Where the current request is in the idle-to-answer sequence. */
export function Pipeline({ state }: { state: DeviceState }) {
  return (
    <div className="pipeline" aria-label="Request progress">
      {PIPELINE.map((s) => (
        <span key={s} data-on={s === state} aria-current={s === state ? "step" : undefined}>
          {STATE_TEXT[s].title}
        </span>
      ))}
    </div>
  );
}
