// Plain-language descriptions of server events and device states.
import type { DeviceState, AssistantEvent } from "../api/types";

export const STATE_TEXT: Record<DeviceState, { title: string; hint: string }> = {
  offline: { title: "Offline", hint: "The device is not connected to the server." },
  idle: { title: "Waiting", hint: "Listening only for the wake word." },
  waking: { title: "Checking wake word", hint: "Making sure it really heard its name." },
  listening: { title: "Listening", hint: "Recording the request." },
  thinking: { title: "Thinking", hint: "Transcribing, looking things up and writing an answer." },
  speaking: { title: "Speaking", hint: "Playing the answer. Talking now interrupts it." },
  follow_up: { title: "Ready for a follow-up", hint: "Speak now without the wake word." },
  training: { title: "Recording a sample", hint: "Say the phrase now." },
  error: { title: "Error", hint: "The last request failed." },
};

/** The stages a normal request passes through, in order. */
export const PIPELINE: DeviceState[] = ["idle", "waking", "listening", "thinking", "speaking", "follow_up"];

const str = (v: unknown) => (typeof v === "string" ? v : "");

export function describeEvent(e: AssistantEvent): string | null {
  const d = e.data;
  switch (e.kind) {
    case "wake_detected": return `Heard the wake word (score ${d.score})`;
    case "wake_verified": return `Wake word confirmed: "${str(d.heard)}"`;
    case "wake_rejected": return `Ignored a false wake (${str(d.reason)}${d.heard ? `: "${str(d.heard)}"` : ""})`;
    case "speech_started": return "Request started";
    case "listening": return d.via === "follow_up" ? "Follow-up speech, no wake word needed" : "Listening again";
    case "listening_done": return `Request finished (${d.seconds}s)`;
    case "transcript": return `Heard: "${str(d.text) || "nothing"}"`;
    case "intent": return d.kind === "quick_reply" ? "Small talk, answered without the model" : `Understood as ${str(d.kind)}`;
    case "knowledge": {
      const hits = (d.hits as { title: string }[] | undefined) ?? [];
      return hits.length ? `Found ${hits.length} relevant passage${hits.length > 1 ? "s" : ""}` : "No matching knowledge";
    }
    case "llm_first_token": return "Answer started";
    case "tts_first_audio": return "Speaking";
    case "llm_error": return `Language model failed: ${str(d.error)}`;
    case "barge_in_candidate": return "Someone may be talking over the assistant, lowering volume";
    case "barge_in_rejected": return `Not an interruption (${str(d.reason)})`;
    case "barge_in": return "Interrupted by the visitor";
    case "interrupted_while_thinking": return "Visitor added more before the answer";
    case "interrupt_classified": return `Interruption: ${str(d.kind).replace("_", " ")}`;
    case "no_speech": return "Nothing was said after the wake word";
    case "turn_done": return "Done";
    case "error": return `Error: ${str(d.error)}`;
    case "connected": return "Device connected";
    case "disconnected": return "Device disconnected";
    case "wake_model_loaded": return `Wake model loaded: ${str(d.model)}`;
    case "wake_model_missing": return "No wake model available; train one on the Wake word page";
    case "wake_model_error": return `Wake model failed to load: ${str(d.error)}`;
    case "ready": return e.topic === "knowledge" ? `Indexed "${str(d.title)}" (${d.chunks} passage${d.chunks === 1 ? "" : "s"})` : null;
    case "failed": return e.topic === "knowledge" ? `Could not index document: ${str(d.error)}` : null;
    default: return null;
  }
}

export function clock(ts: number): string {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
}
