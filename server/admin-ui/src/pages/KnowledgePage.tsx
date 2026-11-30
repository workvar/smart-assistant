import { useCallback, useEffect } from "react";
import { gql } from "../api/client";
import { M_REINDEX, Q_DOCUMENTS } from "../api/operations";
import type { DocumentInfo } from "../api/types";
import { AskBox } from "../components/knowledge/AskBox";
import { DocumentList } from "../components/knowledge/DocumentList";
import { NoteForm } from "../components/knowledge/NoteForm";
import { UploadBox } from "../components/knowledge/UploadBox";
import { useEvents } from "../hooks/useLive";
import { useQuery } from "../hooks/useQuery";

export function KnowledgePage() {
  const docs = useQuery<{ documents: DocumentInfo[] }>(Q_DOCUMENTS);
  const reload = docs.reload;
  const onEvent = useCallback((e: { topic: string }) => e.topic === "knowledge" && void reload(), [reload]);
  useEvents(50, onEvent);
  const processing = docs.data?.documents.some((d) => d.status === "processing");

  useEffect(() => {
    if (!processing) return;
    const timer = window.setInterval(() => void reload(), 2000);
    return () => window.clearInterval(timer);
  }, [processing, reload]);

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Knowledge</h1>
          <p>Everything the assistant answers from. Upload documents or write notes; each is split into passages and the most relevant ones are used for every question.</p>
        </div>
        <button className="btn" onClick={() => void gql(M_REINDEX).then(() => reload())}>Re-index everything</button>
      </header>
      <div className="stack">
        <section className="panel stack" aria-labelledby="ask">
          <h2 id="ask">Try a question</h2>
          <AskBox />
        </section>
        <div className="split">
          <section className="panel stack" aria-labelledby="upload">
            <h2 id="upload">Upload documents</h2>
            <UploadBox onDone={() => void reload()} />
          </section>
          <section className="panel stack" aria-labelledby="note">
            <h2 id="note">Write a note</h2>
            <NoteForm onDone={() => void reload()} />
          </section>
        </div>
        <section className="panel stack" aria-labelledby="docs">
          <h2 id="docs">Documents</h2>
          {docs.error && <p className="error">{docs.error}</p>}
          <DocumentList docs={docs.data?.documents ?? []} onChange={() => void reload()} />
        </section>
      </div>
    </>
  );
}
