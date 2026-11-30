import type { Sample } from "../../api/types";

/** Big, unambiguous "taken / not taken" feedback for the last sample. */
export function Verdict({ sample }: { sample: Sample }) {
  return (
    <div className="verdict" data-ok={sample.accepted} role="status" aria-live="polite">
      <div className="stack" style={{ gap: 4 }}>
        <b style={{ color: sample.accepted ? "var(--ok)" : "var(--bad)" }}>
          {sample.accepted ? "Sample taken" : "Sample not taken"}
        </b>
        {sample.reasons.map((r) => <span key={r}>{r}</span>)}
        {sample.warnings.map((w) => <span key={w} className="muted">{w}</span>)}
        {sample.transcript && <span className="small muted">Heard "{sample.transcript}", {sample.durationS}s</span>}
      </div>
      <audio controls src={sample.url} preload="none" style={{ marginLeft: "auto", height: 32 }} />
    </div>
  );
}
