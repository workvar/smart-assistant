import { type CSSProperties, useState } from "react";
import { gql } from "../api/client";
import { M_RESET, M_SAY } from "../api/operations";
import type { DeviceState, SystemStatus } from "../api/types";
import { Pipeline } from "../components/Pipeline";
import { StateOrb } from "../components/StateOrb";
import { Timeline } from "../components/Timeline";
import { useAction } from "../hooks/useAction";
import { useEvents, useTelemetry } from "../hooks/useLive";
import { STATE_TEXT } from "../lib/describe";

export function LivePage({ status }: { status: SystemStatus | null }) {
  const { devices, live } = useTelemetry();
  const events = useEvents(400);
  const device = devices[0];
  const state: DeviceState = device?.state ?? "offline";
  const copy = STATE_TEXT[state];
  const [text, setText] = useState("");
  const say = useAction((t: string) => gql(M_SAY, { text: t }));
  const reset = useAction(() => gql(M_RESET));

  return (
    <>
      <div className="live-top" style={{ "--c": `var(--st-${state})` } as CSSProperties}>
        <StateOrb state={state} levelDb={device?.levelDb ?? -100} />
        <div className="state-copy">
          <h1>{copy.title}</h1>
          <p>{device ? copy.hint : live ? "Waiting for the device to connect. Start the client on the Pi." : "Connecting to the server…"}</p>
          <Pipeline state={state} />
          {device && (
            <div className="meta">
              <span>Device {device.id}</span>
              <span>Mic {device.levelDb.toFixed(0)} dB, room {device.noiseFloorDb.toFixed(0)} dB</span>
              <span>Latency {device.rttMs ?? "?"} ms</span>
              <span>Wake model {device.wakeModel ?? status?.activeWakeModel ?? "none"}</span>
              {device.droppedFrames > 0 && <span className="error">{device.droppedFrames} audio frames lost</span>}
            </div>
          )}
        </div>
      </div>

      <div className="split">
        <section className="panel stack" aria-labelledby="activity">
          <h2 id="activity">Activity</h2>
          <Timeline events={events} currentTurn={device?.turnId} />
        </section>
        <section className="panel stack" aria-labelledby="speaker">
          <h2 id="speaker">Speaker test</h2>
          <p className="muted">Type something for the device to say. Useful for checking volume and the voice.</p>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim()) void say.run(text.trim());
            }}
          >
            <input type="text" value={text} onChange={(e) => setText(e.target.value)} placeholder="Welcome to the front desk." aria-label="Text to speak" />
            <div className="row">
              <button className="btn primary" disabled={!device || say.busy || !text.trim()}>Say it</button>
              <button type="button" className="btn" disabled={!device || reset.busy} onClick={() => void reset.run()}>
                Forget the conversation
              </button>
            </div>
            {(say.error || reset.error) && <p className="error">{say.error || reset.error}</p>}
          </form>
          {device && <p className="small muted">{device.historyTurns} {device.historyTurns === 1 ? "exchange" : "exchanges"} remembered. Memory clears after a quiet spell.</p>}
        </section>
      </div>
    </>
  );
}
