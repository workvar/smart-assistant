// Every GraphQL operation the UI sends, in one place.

const DEVICE = `id state turnId rttMs levelDb noiseFloorDb droppedFrames wakeModel wakeScores stats historyTurns`;
const EVENT = `id ts topic kind deviceId turnId data`;
const DOC = `id title kind filename status error enabled pinned chunkCount embedded chars updatedAt`;
const SAMPLE = `id kind source accepted durationS createdAt reasons warnings transcript url`;
const JOB = `id name status stage progress message modelId metrics warnings error`;
const MODEL = `id name source phrases createdAt metrics available active`;

export const Q_STATUS = `query { status { version asrReady ttsReady llmReady embeddingsReady asrError ttsError assistantName wakePhrases activeWakeModel } }`;
export const Q_DEVICES = `query { devices { ${DEVICE} } }`;
export const Q_EVENTS = `query($limit: Int!) { events(limit: $limit) { ${EVENT} } }`;
export const S_EVENTS = `subscription { events { ${EVENT} } }`;
export const S_TELEMETRY = `subscription($ms: Int!) { telemetry(intervalMs: $ms) { ${DEVICE} } }`;

export const Q_DOCUMENTS = `query { documents { ${DOC} } }`;
export const Q_CHUNKS = `query($id: Int!) { documentChunks(id: $id) { ord text } }`;
export const M_UPLOAD_DOCS = `mutation($files: [Upload!]!) { uploadDocuments(files: $files) { filename documentId error } }`;
export const M_NOTE = `mutation($title: String!, $text: String!, $pinned: Boolean!) { createNote(title: $title, text: $text, pinned: $pinned) { ${DOC} } }`;
export const M_UPDATE_DOC = `mutation($id: Int!, $enabled: Boolean, $pinned: Boolean, $title: String) { updateDocument(id: $id, enabled: $enabled, pinned: $pinned, title: $title) { ${DOC} } }`;
export const M_DELETE_DOC = `mutation($id: Int!) { deleteDocument(id: $id) }`;
export const M_REINDEX = `mutation { reindexKnowledge }`;
export const M_ASK = `mutation($q: String!) { askText(question: $q) { answer latencyMs pinned hits { title text score } } }`;

export const Q_TRAINING = `query { training { phrases syntheticVoices busy counts { kind total accepted target } } samples { ${SAMPLE} } trainingJobs { ${JOB} } wakeModels { ${MODEL} } }`;
export const M_RECORD = `mutation($kind: String!, $device: String) { recordSample(kind: $kind, deviceId: $device) { ${SAMPLE} } }`;
export const M_UPLOAD_SAMPLES = `mutation($kind: String!, $files: [Upload!]!, $source: String!) { uploadSamples(kind: $kind, files: $files, source: $source) { ${SAMPLE} } }`;
export const M_DELETE_SAMPLE = `mutation($id: String!) { deleteSample(id: $id) }`;
export const M_ACCEPT_SAMPLE = `mutation($id: String!, $accepted: Boolean!) { setSampleAccepted(id: $id, accepted: $accepted) { ${SAMPLE} } }`;
export const M_TRAIN = `mutation($name: String!, $phrases: [String!]) { startTraining(name: $name, phrases: $phrases) { ${JOB} } }`;
export const M_ACTIVATE = `mutation($id: String!) { activateWakeModel(id: $id) }`;
export const M_DELETE_MODEL = `mutation($id: String!) { deleteWakeModel(id: $id) }`;

export const Q_SETTINGS = `query { settings { values schema } }`;
export const M_SETTINGS = `mutation($patch: JSON!) { updateSettings(patch: $patch) { values schema } }`;
export const M_SAY = `mutation($text: String!) { deviceSay(text: $text) }`;
export const M_RESET = `mutation { resetConversation }`;
