import type { SampleCount, SampleKind } from "../../api/types";
import { KIND_COPY, KINDS } from "./kinds";

export function Buckets({ counts, active, onSelect }: {
  counts: SampleCount[];
  active: SampleKind;
  onSelect: (k: SampleKind) => void;
}) {
  return (
    <div className="buckets" role="group" aria-label="Sample type">
      {KINDS.map((kind) => {
        const c = counts.find((x) => x.kind === kind) ?? { accepted: 0, total: 0, target: 0 };
        const pct = c.target ? Math.min(100, (c.accepted / c.target) * 100) : 0;
        return (
          <button key={kind} className="panel bucket" aria-pressed={active === kind} onClick={() => onSelect(kind)}>
            <span>{KIND_COPY[kind].title}</span>
            <strong>
              {c.accepted}
              <span className="muted small"> of {c.target} suggested</span>
            </strong>
            <div className={`bar ${pct >= 100 ? "ok" : ""}`}><i style={{ width: `${pct}%` }} /></div>
            {c.total > c.accepted && <span className="small muted">{c.total - c.accepted} rejected</span>}
          </button>
        );
      })}
    </div>
  );
}
