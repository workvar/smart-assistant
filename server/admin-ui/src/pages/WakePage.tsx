import { useCallback, useState } from "react";
import { Q_TRAINING } from "../api/operations";
import type { AssistantEvent, Sample, SampleKind, TrainingJob, TrainingOverview, WakeModel } from "../api/types";
import { Buckets } from "../components/wake/Buckets";
import { ModelList } from "../components/wake/ModelList";
import { RecordPanel } from "../components/wake/RecordPanel";
import { SampleList } from "../components/wake/SampleList";
import { TrainPanel } from "../components/wake/TrainPanel";
import { useEvents, useTelemetry } from "../hooks/useLive";
import { useQuery } from "../hooks/useQuery";

interface Data {
  training: TrainingOverview;
  samples: Sample[];
  trainingJobs: TrainingJob[];
  wakeModels: WakeModel[];
}

export function WakePage() {
  const { data, error, reload } = useQuery<Data>(Q_TRAINING);
  const { devices } = useTelemetry(120);
  const [kind, setKind] = useState<SampleKind>("positive");
  const [liveJob, setLiveJob] = useState<TrainingJob | null>(null);

  const onEvent = useCallback((e: AssistantEvent) => {
    if (e.topic !== "training") return;
    if (e.kind === "progress" || e.kind === "finished") setLiveJob(e.data as unknown as TrainingJob);
    if (e.kind === "finished") void reload();
  }, [reload]);
  useEvents(20, onEvent);

  if (!data) return <p className={error ? "error" : "muted"}>{error ?? "Loading…"}</p>;
  const job = liveJob ?? data.trainingJobs[0] ?? null;
  const phrase = data.training.phrases[0] ?? "the wake phrase";

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Wake word</h1>
          <p>
            Teach the assistant to recognise "{phrase}" in your room. Record real people saying it, add some other speech and room
            sound, then train. Every take is checked straight away and marked as taken or not.
          </p>
        </div>
      </header>
      <div className="stack">
        <Buckets counts={data.training.counts} active={kind} onSelect={setKind} />
        <RecordPanel kind={kind} phrase={phrase} device={devices[0]} onSample={() => void reload()} />
        <section className="panel stack" aria-labelledby="samples">
          <h2 id="samples">Samples</h2>
          <SampleList samples={data.samples.filter((s) => s.kind === kind)} onChange={() => void reload()} />
        </section>
        <div className="split">
          <TrainPanel
            phrases={data.training.phrases}
            counts={data.training.counts}
            voices={data.training.syntheticVoices}
            job={job}
            onStarted={() => void reload()}
          />
          <section className="panel stack" aria-labelledby="models">
            <h2 id="models">Models</h2>
            <ModelList models={data.wakeModels} onChange={() => void reload()} />
          </section>
        </div>
      </div>
    </>
  );
}
