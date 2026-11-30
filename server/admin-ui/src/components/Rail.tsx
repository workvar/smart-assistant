import type { SystemStatus } from "../api/types";

export type Page = "live" | "knowledge" | "wake" | "settings";

const LABELS: Record<Page, string> = {
  live: "Live",
  knowledge: "Knowledge",
  wake: "Wake word",
  settings: "Settings",
};

function Health({ label, ok }: { label: string; ok: boolean | null }) {
  const tone = ok === null ? "warn" : ok ? "ok" : "bad";
  const text = ok === null ? "unknown" : ok ? "ready" : "down";
  return (
    <div className="row" style={{ justifyContent: "space-between" }}>
      <span>{label}</span>
      <span className={`tag ${tone}`}>{text}</span>
    </div>
  );
}

export function Rail({ page, onNavigate, status }: {
  page: Page;
  onNavigate: (p: Page) => void;
  status: SystemStatus | null;
}) {
  return (
    <nav className="rail" aria-label="Sections">
      <div className="brand">
        {status?.assistantName ?? "Smart Assistant"}
        <small>Receptionist console</small>
      </div>
      {(Object.keys(LABELS) as Page[]).map((p) => (
        <button key={p} aria-current={page === p ? "page" : undefined} onClick={() => onNavigate(p)}>
          {LABELS[p]}
        </button>
      ))}
      <div className="health" aria-label="Server components">
        <Health label="Transcription" ok={status ? status.asrReady : null} />
        <Health label="Voice" ok={status ? status.ttsReady : null} />
        <Health label="Language model" ok={status ? status.llmReady : null} />
        <Health label="Embeddings" ok={status ? status.embeddingsReady : null} />
        {status && <span>Server {status.version}</span>}
      </div>
    </nav>
  );
}
