import { useState } from "react";
import { gql } from "../../api/client";
import { M_TRAIN } from "../../api/operations";
import type { SampleCount, TrainingJob } from "../../api/types";
import { useAction } from "../../hooks/useAction";

const STAGES: Record<string, string> = {
  queued: "Starting",
  synth_positive: "Generating voices saying the phrase",
  synth_negative: "Generating near misses and other speech",
  augment: "Adding room echo and noise",
  features: "Extracting audio features",
  train: "Training",
  evaluate: "Testing on held-out recordings",
  done: "Finished",
};

function Result({ job }: { job: TrainingJob }) {
  const m = job.metrics;
  if (job.status === "failed") return <p className="error">Training failed: {job.error}</p>;
  if (job.status !== "done") return null;
  return (
    <div className="stack" style={{ gap: 6 }}>
      <p>
        <strong>Model ready and active.</strong> It caught {Math.round((m.recall ?? 0) * 100)}% of the held-out wake
        phrases and fired on {m.false_accepts ?? 0} of {m.negatives ?? 0} other clips at threshold {m.threshold}.
      </p>
      {job.warnings.map((w) => <p key={w} className="small" style={{ color: "var(--warn)" }}>{w}</p>)}
    </div>
  );
}

export function TrainPanel({ phrases, counts, voices, job, onStarted }: {
  phrases: string[];
  counts: SampleCount[];
  voices: number;
  job: TrainingJob | null;
  onStarted: () => void;
}) {
  const [text, setText] = useState(phrases.join(", "));
  const start = useAction(async () => {
    const list = text.split(",").map((p) => p.trim()).filter(Boolean);
    await gql(M_TRAIN, { name: list[0] ?? "wake word", phrases: list });
    onStarted();
  });
  const positives = counts.find((c) => c.kind === "positive")?.accepted ?? 0;
  const running = job?.status === "running";

  return (
    <section className="panel stack" aria-labelledby="train">
      <h2 id="train">Train</h2>
      <label className="field">
        <span>Wake phrases (comma separated, sound-alike spellings welcome)</span>
        <input type="text" value={text} onChange={(e) => setText(e.target.value)} disabled={running} />
      </label>
      <p className="small muted">
        Uses your {positives} accepted recordings
        {voices ? ` plus ${voices} synthetic voices` : " (no synthetic voices installed, so real recordings matter even more)"}.
        Takes a few minutes. The device keeps working with the current model meanwhile.
      </p>
      <div className="row">
        <button className="btn primary" disabled={running || start.busy || (!voices && positives < 10)} onClick={() => void start.run()}>
          {running ? "Training…" : "Train a new model"}
        </button>
        {!voices && positives < 10 && <span className="small muted">Record at least 10 wake phrases first.</span>}
        {start.error && <span className="error">{start.error}</span>}
      </div>
      {job && running && (
        <div className="stack" style={{ gap: 6 }}>
          <div className="bar"><i style={{ width: `${Math.round(job.progress * 100)}%` }} /></div>
          <span className="small muted">{STAGES[job.stage] ?? job.stage} {job.message && `(${job.message})`}</span>
        </div>
      )}
      {job && <Result job={job} />}
    </section>
  );
}
