import { useEffect, useState } from "react";
import { gql } from "../../api/client";
import { M_DELETE_DOC, M_UPDATE_DOC, Q_CHUNKS } from "../../api/operations";
import type { DocumentInfo } from "../../api/types";

const KIND: Record<string, string> = { pdf: "PDF", text: "File", note: "Note", profile: "Profile" };

function StatusTag({ doc }: { doc: DocumentInfo }) {
  if (doc.status === "processing") return <span className="tag warn">Indexing</span>;
  if (doc.status === "failed") return <span className="tag bad" title={doc.error}>Failed</span>;
  if (!doc.enabled) return <span className="tag">Off</span>;
  return <span className="tag ok">{doc.embedded ? "Ready" : "Ready, keyword search only"}</span>;
}

function Passages({ id }: { id: number }) {
  const [chunks, setChunks] = useState<{ ord: number; text: string }[] | null>(null);
  useEffect(() => {
    void gql<{ documentChunks: { ord: number; text: string }[] }>(Q_CHUNKS, { id }).then((d) => setChunks(d.documentChunks));
  }, [id]);
  if (chunks === null) return <p className="small muted">Loading passages…</p>;
  return (
    <ol className="small" style={{ paddingLeft: 20, display: "grid", gap: 8, marginTop: 10 }}>
      {chunks.map((c) => <li key={c.ord} style={{ whiteSpace: "pre-wrap" }}>{c.text}</li>)}
    </ol>
  );
}

export function DocumentList({ docs, onChange }: { docs: DocumentInfo[]; onChange: () => void }) {
  const [open, setOpen] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function act(query: string, vars: Record<string, unknown>) {
    try {
      await gql(query, vars);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
    onChange();
  }

  if (!docs.length) return <p className="muted">No documents yet. Upload a prospectus or fee sheet, or write a note.</p>;
  return (
    <>
      {error && <p className="error">{error}</p>}
      <ul className="list">
        {docs.map((d) => (
          <li key={d.id}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div>
                <strong>{d.title}</strong>{" "}
                <span className="small muted">
                  {KIND[d.kind] ?? d.kind}, {d.chunkCount} passage{d.chunkCount === 1 ? "" : "s"}, {(d.chars / 1000).toFixed(1)}k characters
                </span>
              </div>
              <div className="row">
                {d.pinned && <span className="tag">Pinned</span>}
                <StatusTag doc={d} />
              </div>
            </div>
            {d.status === "failed" && <p className="small error">{d.error}</p>}
            <div className="row" style={{ marginTop: 6 }}>
              <button className="btn quiet" onClick={() => setOpen(open === d.id ? null : d.id)}>
                {open === d.id ? "Hide passages" : "Show passages"}
              </button>
              <button className="btn quiet" onClick={() => void act(M_UPDATE_DOC, { id: d.id, enabled: !d.enabled })}>
                {d.enabled ? "Turn off" : "Turn on"}
              </button>
              <button className="btn quiet" onClick={() => void act(M_UPDATE_DOC, { id: d.id, pinned: !d.pinned })}>
                {d.pinned ? "Unpin" : "Pin"}
              </button>
              <button
                className="btn quiet danger"
                onClick={() => window.confirm(`Delete "${d.title}"?`) && void act(M_DELETE_DOC, { id: d.id })}
              >
                Delete
              </button>
            </div>
            {open === d.id && <Passages id={d.id} />}
          </li>
        ))}
      </ul>
    </>
  );
}
