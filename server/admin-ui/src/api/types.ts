// Shapes returned by the GraphQL API (see server/app/api/types.py).

export type DeviceState =
  | "offline" | "idle" | "waking" | "listening" | "thinking"
  | "speaking" | "follow_up" | "training" | "error";

export interface Device {
  id: string;
  state: DeviceState;
  turnId: string;
  rttMs: number | null;
  levelDb: number;
  noiseFloorDb: number;
  droppedFrames: number;
  wakeModel: string | null;
  wakeScores: Record<string, number>;
  stats: Record<string, unknown>;
  historyTurns: number;
}

export interface AssistantEvent {
  id: number;
  ts: number;
  topic: string;
  kind: string;
  deviceId: string;
  turnId: string;
  data: Record<string, unknown>;
}

export interface SystemStatus {
  version: string;
  asrReady: boolean;
  ttsReady: boolean;
  llmReady: boolean;
  embeddingsReady: boolean | null;
  asrError: string | null;
  ttsError: string | null;
  assistantName: string;
  wakePhrases: string[];
  activeWakeModel: string | null;
}

export interface DocumentInfo {
  id: number;
  title: string;
  kind: string;
  filename: string;
  status: "processing" | "ready" | "failed";
  error: string;
  enabled: boolean;
  pinned: boolean;
  chunkCount: number;
  embedded: boolean;
  chars: number;
  updatedAt: number;
}

export interface AskResult {
  answer: string;
  latencyMs: number;
  pinned: number;
  hits: { title: string; text: string; score: number }[];
}

export type SampleKind = "positive" | "negative" | "background";

export interface Sample {
  id: string;
  kind: SampleKind;
  source: string;
  accepted: boolean;
  durationS: number;
  createdAt: number;
  reasons: string[];
  warnings: string[];
  transcript: string;
  url: string;
}

export interface SampleCount {
  kind: SampleKind;
  total: number;
  accepted: number;
  target: number;
}

export interface TrainingOverview {
  phrases: string[];
  counts: SampleCount[];
  syntheticVoices: number;
  busy: boolean;
}

export interface TrainingJob {
  id: string;
  name: string;
  status: "running" | "done" | "failed";
  stage: string;
  progress: number;
  message: string;
  modelId: string | null;
  metrics: Record<string, number>;
  warnings: string[];
  error: string;
}

export interface WakeModel {
  id: string;
  name: string;
  source: string;
  phrases: string[];
  createdAt: number;
  metrics: Record<string, number>;
  available: boolean;
  active: boolean;
}

export interface SettingField {
  key: string;
  type: "float" | "int" | "bool" | "str";
  label: string;
  help: string;
  min: number | null;
  max: number | null;
  options: string[] | null;
}

export interface SettingsPayload {
  values: Record<string, Record<string, unknown>>;
  schema: { group: string; fields: SettingField[] }[];
}
