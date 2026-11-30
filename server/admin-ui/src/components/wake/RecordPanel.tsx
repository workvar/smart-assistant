import { useEffect, useRef, useState } from "react";
import { gql, gqlUpload } from "../../api/client";
import { M_RECORD, M_UPLOAD_SAMPLES } from "../../api/operations";
import type { Device, Sample, SampleKind } from "../../api/types";
import { browserMicAvailable, type Recording, startRecording } from "../../lib/recorder";
import { KIND_COPY } from "./kinds";
import { LevelMeter } from "./LevelMeter";
import { Verdict } from "./Verdict";

type Source = "device" | "browser" | "upload";

export function RecordPanel({ kind, phrase, device, onSample }: {
  kind: SampleKind;
  phrase: string;
  device: Device | undefined;
  onSample: () => void;
}) {
  const [source, setSource] = useState<Source>(device ? "device" : "browser");
  const [recording, setRecording] = useState(false);
  const [level, setLevel] = useState(-100);
  const [last, setLast] = useState<Sample | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [repeat, setRepeat] = useState(false);
  const repeatRef = useRef(repeat);
  repeatRef.current = repeat;
  const browserTake = useRef<Recording | null>(null);
  const copy = KIND_COPY[kind];
  const seconds = kind === "background" ? 10 : kind === "negative" ? 5 : 3;

  useEffect(() => setLast(null), [kind]);
  const touched = useRef(false);
  useEffect(() => {
    if (device && !touched.current) setSource("device");
  }, [device]);

  async function finish(samples: Sample[]) {
    setLast(samples[samples.length - 1] ?? null);
    setError(null);
    onSample();
  }

  async function recordOnDevice() {
    setRecording(true);
    try {
      const data = await gql<{ recordSample: Sample }>(M_RECORD, { kind, device: device?.id ?? null });
      await finish([data.recordSample]);
    } catch (e) {
      setError((e as Error).message);
      setRecording(false);
      return;
    }
    setRecording(false);
    if (repeatRef.current && kind !== "background") {
      window.setTimeout(() => repeatRef.current && void recordOnDevice(), 1200);
    }
  }

  async function toggleBrowser() {
    if (recording && browserTake.current) {
      const take = browserTake.current;
      browserTake.current = null;
      setRecording(false);
      const wav = await take.stop();
      await upload([new File([wav], `browser-${Date.now()}.wav`, { type: "audio/wav" })], "browser");
      return;
    }
    try {
      browserTake.current = await startRecording(setLevel, seconds);
      setRecording(true);
      window.setTimeout(() => browserTake.current && void toggleBrowser(), seconds * 1000);
    } catch (e) {
      setError(`Microphone unavailable: ${(e as Error).message}`);
    }
  }

  async function upload(files: File[], from: "browser" | "upload") {
    if (!files.length) return;
    try {
      const data = await gqlUpload<{ uploadSamples: Sample[] }>(M_UPLOAD_SAMPLES, { kind, source: from }, "files", files);
      await finish(data.uploadSamples);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const deviceLevel = device?.levelDb ?? -100;
  const canBrowser = browserMicAvailable();

  return (
    <section className="panel stack" aria-labelledby="record">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 id="record">Record: {copy.title.toLowerCase()}</h2>
        <div className="row" role="radiogroup" aria-label="Record with">
          {(["device", "browser", "upload"] as Source[]).map((s) => (
            <label key={s} className="row small">
              <input type="radio" name="source" checked={source === s} onChange={() => {
                touched.current = true;
                setSource(s);
              }} disabled={recording} />
              {s === "device" ? "Device mic" : s === "browser" ? "This computer's mic" : "Upload files"}
            </label>
          ))}
        </div>
      </div>
      <p className="muted">{copy.help}</p>

      {source === "upload" ? (
        <input type="file" multiple accept="audio/*,.wav,.mp3,.m4a,.webm" onChange={(e) => {
          void upload([...(e.target.files ?? [])], "upload");
          e.target.value = "";
        }} />
      ) : (
        <div className="recorder">
          <button
            className="rec-button"
            data-live={recording}
            disabled={(source === "device" && (!device || recording)) || (source === "browser" && !canBrowser)}
            onClick={() => void (source === "device" ? recordOnDevice() : toggleBrowser())}
          >
            {recording ? (source === "browser" ? "Stop" : "Rec") : "Record"}
          </button>
          <div className="stack">
            <p style={{ fontSize: "var(--step-1)" }}>
              {recording ? copy.prompt(phrase) : source === "device" && !device ? "No device connected" : "Press record, wait for the beep, then speak"}
            </p>
            <LevelMeter db={source === "device" ? deviceLevel : recording ? level : -100}
              label={source === "device" ? "Device mic" : "Computer mic"} />
            {source === "device" && kind !== "background" && (
              <label className="row small">
                <input type="checkbox" checked={repeat} onChange={(e) => setRepeat(e.target.checked)} />
                Keep going: start the next take automatically (untick to stop)
              </label>
            )}
            {source === "browser" && !canBrowser && (
              <p className="small error">
                Browsers only allow the microphone on https or localhost. Open this page on the server machine
                itself, record on the device instead, or upload files.
              </p>
            )}
          </div>
        </div>
      )}
      {error && <p className="error">{error}</p>}
      {last && <Verdict sample={last} />}
    </section>
  );
}
