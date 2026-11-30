import { useRef, useState } from "react";
import { gqlUpload } from "../../api/client";
import { M_UPLOAD_DOCS } from "../../api/operations";

interface Result { filename: string; documentId: number | null; error: string | null }

const ACCEPT = ".pdf,.txt,.md,.markdown,.csv,.docx,.html";

export function UploadBox({ onDone }: { onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<Result[]>([]);

  async function upload(files: File[]) {
    if (!files.length) return;
    setBusy(true);
    try {
      const data = await gqlUpload<{ uploadDocuments: Result[] }>(M_UPLOAD_DOCS, {}, "files", files);
      setResults(data.uploadDocuments);
    } catch (e) {
      setResults([{ filename: files.map((f) => f.name).join(", "), documentId: null, error: (e as Error).message }]);
    } finally {
      setBusy(false);
      onDone();
    }
  }

  return (
    <div className="stack">
      <div
        className="panel"
        role="button"
        tabIndex={0}
        aria-label="Upload documents"
        style={{ borderStyle: "dashed", borderColor: over ? "var(--focus)" : undefined, textAlign: "center", padding: 28 }}
        onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          void upload([...e.dataTransfer.files]);
        }}
      >
        <p><strong>{busy ? "Uploading…" : "Drop files here or click to choose"}</strong></p>
        <p className="small muted">PDF, Word, text, Markdown or CSV, up to 25 MB each</p>
        <input
          ref={input}
          type="file"
          multiple
          accept={ACCEPT}
          hidden
          onChange={(e) => {
            void upload([...(e.target.files ?? [])]);
            e.target.value = "";
          }}
        />
      </div>
      {results.length > 0 && (
        <ul className="list small">
          {results.map((r) => (
            <li key={r.filename}>
              {r.error ? <span className="error">{r.filename}: {r.error}</span> : <span>{r.filename} added, indexing now</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
