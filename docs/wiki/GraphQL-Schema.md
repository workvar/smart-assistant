# GraphQL Schema

The complete schema served at `/graphql`, generated from `server/app/api/` (Strawberry). Field names are camelCase; the Python resolvers use snake_case. The source copy is [`docs/schema.graphql`](https://github.com/workvar/smart-assistant/blob/main/docs/schema.graphql). Operation-by-operation notes are on [GraphQL API](GraphQL-API); transport details on [API Overview](API-Overview).

## Custom scalars

| Scalar | Meaning |
|--------|---------|
| `JSON` | Any JSON value. Used for settings, metrics, event data, wake scores and device stats |
| `Upload` | A file in a multipart request |

## Full SDL

```graphql
type AskResult {
  question: String!
  answer: String!
  latencyMs: Int!
  pinned: Int!
  hits: [KnowledgeHit!]!
}

type Chunk {
  ord: Int!
  text: String!
}

type Device {
  id: String!
  state: String!
  turnId: String!
  connectedAt: Float!
  lastSeen: Float!
  rttMs: Float
  levelDb: Float!
  noiseFloorDb: Float!
  droppedFrames: Int!
  wakeModel: String
  wakeScores: JSON!
  stats: JSON!
  historyTurns: Int!
}

type Document {
  id: Int!
  title: String!
  kind: String!
  filename: String!
  status: String!
  error: String!
  enabled: Boolean!
  pinned: Boolean!
  chunkCount: Int!
  embedded: Boolean!
  chars: Int!
  createdAt: Float!
  updatedAt: Float!
}

type Event {
  id: Int!
  ts: Float!
  topic: String!
  kind: String!
  deviceId: String!
  turnId: String!
  data: JSON!
}

"""
The `JSON` scalar type represents JSON values as specified by [ECMA-404](https://ecma-international.org/wp-content/uploads/ECMA-404_2nd_edition_december_2017.pdf).
"""
scalar JSON @specifiedBy(url: "https://ecma-international.org/wp-content/uploads/ECMA-404_2nd_edition_december_2017.pdf")

type KnowledgeHit {
  title: String!
  text: String!
  score: Float!
}

type Mutation {
  uploadDocuments(files: [Upload!]!): [UploadResult!]!
  createNote(title: String!, text: String!, pinned: Boolean! = false): Document!
  updateDocument(id: Int!, title: String = null, enabled: Boolean = null, pinned: Boolean = null, content: String = null): Document!
  deleteDocument(id: Int!): Boolean!
  reindexKnowledge: Int!
  askText(question: String!): AskResult!

  """Record one sample from the device mic, with beeps and LED feedback."""
  recordSample(kind: String!, deviceId: String = null, seconds: Float = null): Sample!

  """Add samples recorded in the browser or uploaded as files."""
  uploadSamples(kind: String!, files: [Upload!]!, source: String! = "upload"): [Sample!]!
  deleteSample(id: String!): Boolean!

  """Override the automatic quality check."""
  setSampleAccepted(id: String!, accepted: Boolean!): Sample!
  startTraining(name: String! = "", phrases: [String!] = null, activate: Boolean! = true): TrainingJob!
  activateWakeModel(id: String!): Boolean!
  deleteWakeModel(id: String!): Boolean!

  """Partial update, e.g. {wake: {threshold: 0.6}}."""
  updateSettings(patch: JSON!): SettingsPayload!

  """Make the device say something (speaker test)."""
  deviceSay(text: String!, deviceId: String = null): Boolean!
  resetConversation(deviceId: String = null): Boolean!
}

type Query {
  status: SystemStatus!
  devices: [Device!]!
  events(limit: Int! = 200, topics: [String!] = null): [Event!]!
  documents: [Document!]!
  documentContent(id: Int!): String!
  documentChunks(id: Int!): [Chunk!]!
  wakeModels: [WakeModel!]!
  samples(kind: String = null): [Sample!]!
  training: TrainingOverview!
  trainingJobs: [TrainingJob!]!
  settings: SettingsPayload!
}

type Sample {
  id: String!
  kind: String!
  source: String!
  accepted: Boolean!
  durationS: Float!
  createdAt: Float!
  reasons: [String!]!
  warnings: [String!]!
  metrics: JSON!
  transcript: String!
  label: String!
  url: String!
}

type SampleCount {
  kind: String!
  total: Int!
  accepted: Int!
  target: Int!
}

type SettingsPayload {
  values: JSON!
  schema: JSON!
}

type Subscription {
  """Activity events as they happen."""
  events(topics: [String!] = null): Event!

  """Device snapshots (state, mic level) several times a second."""
  telemetry(intervalMs: Int! = 200): [Device!]!
}

type SystemStatus {
  version: String!
  asrReady: Boolean!
  ttsReady: Boolean!
  llmReady: Boolean!
  embeddingsReady: Boolean
  asrError: String
  ttsError: String
  assistantName: String!
  wakePhrases: [String!]!
  activeWakeModel: String
}

type TrainingJob {
  id: String!
  name: String!
  phrases: [String!]!
  status: String!
  stage: String!
  progress: Float!
  message: String!
  startedAt: Float!
  finishedAt: Float
  modelId: String
  metrics: JSON!
  warnings: [String!]!
  error: String!
}

type TrainingOverview {
  phrases: [String!]!
  counts: [SampleCount!]!
  syntheticVoices: Int!
  busy: Boolean!
}

"""Represents a file upload."""
scalar Upload

type UploadResult {
  filename: String!
  documentId: Int
  error: String
}

type WakeModel {
  id: String!
  name: String!
  source: String!
  phrases: [String!]!
  createdAt: Float!
  metrics: JSON!
  available: Boolean!
  active: Boolean!
}
```
