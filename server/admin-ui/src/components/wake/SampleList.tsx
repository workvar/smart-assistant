import { gql } from "../../api/client";
import { M_ACCEPT_SAMPLE, M_DELETE_SAMPLE } from "../../api/operations";
import type { Sample } from "../../api/types";

const SOURCE: Record<string, string> = { device: "device mic", browser: "browser", upload: "uploaded" };

export function SampleList({ samples, onChange }: { samples: Sample[]; onChange: () => void }) {
  if (!samples.length) return <p className="muted">No samples of this type yet.</p>;
  const act = (q: string, v: Record<string, unknown>) => void gql(q, v).finally(onChange);
  return (
    <ul className="list">
      {samples.slice(0, 60).map((s) => (
        <li key={s.id} className="sample-row">
          <div className="stack" style={{ gap: 2 }}>
            <div className="row">
              <span className={`tag ${s.accepted ? "ok" : "bad"}`}>{s.accepted ? "Used" : "Not used"}</span>
              <span className="small muted">
                {s.durationS}s from {SOURCE[s.source] ?? s.source}
                {s.transcript ? `, heard "${s.transcript}"` : ""}
              </span>
            </div>
            {!s.accepted && s.reasons.length > 0 && <span className="small error">{s.reasons.join("; ")}</span>}
          </div>
          <div className="row">
            <audio controls preload="none" src={s.url} />
            <button className="btn quiet" onClick={() => act(M_ACCEPT_SAMPLE, { id: s.id, accepted: !s.accepted })}>
              {s.accepted ? "Exclude" : "Use anyway"}
            </button>
            <button className="btn quiet danger" onClick={() => act(M_DELETE_SAMPLE, { id: s.id })}>Delete</button>
          </div>
        </li>
      ))}
    </ul>
  );
}
