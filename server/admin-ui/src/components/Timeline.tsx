import type { AssistantEvent } from "../api/types";
import { clock, describeEvent } from "../lib/describe";

interface Group {
  key: string;
  title: string;
  items: { id: number; ts: number; text: string; tone: string }[];
}

const BAD = new Set(["error", "llm_error", "wake_model_error", "failed"]);
const QUIET = new Set(["wake_rejected", "barge_in_rejected", "no_speech"]);

/** Group events into requests (turns), newest first. */
export function groupEvents(events: AssistantEvent[]): Group[] {
  const groups: Group[] = [];
  const byKey = new Map<string, Group>();
  for (const e of events) {
    const text = describeEvent(e);
    if (!text) continue;
    const key = e.turnId ? `${e.deviceId}:${e.turnId}` : `${e.topic}:${e.id}`;
    let group = byKey.get(key);
    if (!group) {
      group = { key, title: e.turnId ? "Request" : e.topic === "knowledge" ? "Knowledge" : "Device", items: [] };
      byKey.set(key, group);
      groups.push(group);
    }
    if (e.kind === "transcript" && typeof e.data.text === "string" && e.data.text) {
      group.title = `"${e.data.text}"`;
    }
    const tone = BAD.has(e.kind) ? "bad" : QUIET.has(e.kind) ? "quiet" : "";
    group.items.push({ id: e.id, ts: e.ts, text, tone });
  }
  return groups.reverse();
}

export function Timeline({ events, currentTurn }: { events: AssistantEvent[]; currentTurn?: string }) {
  const groups = groupEvents(events).slice(0, 25);
  if (!groups.length) {
    return <p className="muted">Nothing yet. Say the wake word near the device and each step will show up here.</p>;
  }
  return (
    <div className="timeline">
      {groups.map((g) => (
        <section key={g.key} className="turn" data-current={!!currentTurn && g.key.endsWith(`:${currentTurn}`)}>
          <h3>{g.title}</h3>
          <ol>
            {g.items.map((i) => (
              <li key={i.id} data-tone={i.tone}>
                <time>{clock(i.ts)}</time>
                <span>{i.text}</span>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}
