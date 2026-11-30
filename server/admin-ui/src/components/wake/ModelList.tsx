import { gql } from "../../api/client";
import { M_ACTIVATE, M_DELETE_MODEL } from "../../api/operations";
import type { WakeModel } from "../../api/types";

const SOURCE: Record<string, string> = { trained: "Trained here", profile: "From profile", builtin: "Built-in" };

export function ModelList({ models, onChange }: { models: WakeModel[]; onChange: () => void }) {
  const act = (q: string, id: string) => void gql(q, { id }).finally(onChange);
  return (
    <ul className="list">
      {models.map((m) => (
        <li key={m.id} className="row" style={{ justifyContent: "space-between" }}>
          <div className="stack" style={{ gap: 2 }}>
            <div className="row">
              <strong>{m.name}</strong>
              {m.active && <span className="tag ok">Active</span>}
              {!m.available && <span className="tag bad">File missing</span>}
            </div>
            <span className="small muted">
              {SOURCE[m.source] ?? m.source}
              {m.createdAt ? `, ${new Date(m.createdAt * 1000).toLocaleString()}` : ""}
              {m.metrics.recall !== undefined && `, caught ${Math.round(m.metrics.recall * 100)}%, ${m.metrics.false_accepts} false wakes in test`}
            </span>
          </div>
          <div className="row">
            {!m.active && m.available && <button className="btn" onClick={() => act(M_ACTIVATE, m.id)}>Use this model</button>}
            {m.source === "trained" && (
              <button className="btn quiet danger" onClick={() => window.confirm(`Delete ${m.name}?`) && act(M_DELETE_MODEL, m.id)}>
                Delete
              </button>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
