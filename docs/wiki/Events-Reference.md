# Events Reference

Every component publishes events to an in-process bus. The admin console's Activity timeline is built from them, and you can watch them through the GraphQL `events` subscription (see [GraphQL API](GraphQL-API)). The server keeps the last 500 in memory.

Every event has:

| Field | Meaning |
|-------|---------|
| `id` | Increasing number |
| `ts` | Unix time in seconds |
| `topic` | `turn`, `device`, `knowledge`, `training` or `system` |
| `kind` | See below |
| `deviceId` | The device, when relevant |
| `turnId` | The request (`t1`, `t2`, ...), when relevant |
| `data` | Kind-specific fields |

## `turn`: one request

In the order a typical request produces them.

| Kind | Data | Meaning |
|------|------|---------|
| `wake_detected` | `model`, `score` | Stage-one detector fired |
| `wake_verified` | `heard`, `score`, `reason` | Whisper confirmed the phrase |
| `wake_rejected` | `heard`, `score`, `reason` | Ignored: `phrase not heard`, `no speech`, `echo of the assistant's own speech` |
| `listening` | `via` | Listening without the wake word: `follow_up`, `barge_in` or `add_to` |
| `speech_started` | | The request began |
| `no_speech` | | Nothing was said after the wake word |
| `listening_done` | `seconds` | End of speech |
| `asr` | `cached` | Transcription finished; `cached` means the speculative result was reused |
| `transcript` | `text`, `via` | What was heard |
| `intent` | `kind` | `stop`, `repeat` or `quick_reply` (not sent for an ordinary question) |
| `interrupt_classified` | `kind` | After an interruption: `stop`, `repeat`, `related`, `new_topic`, `correction`, `continuation` |
| `knowledge` | `hits` (title, score), `pinned` | Passages retrieved |
| `llm_first_token` | | The model started answering |
| `llm_error` | `error` | The model failed; a spoken apology follows |
| `tts_first_audio` | | Audio started going to the device |
| `barge_in_candidate` | | Someone may be talking over the assistant; volume ducked |
| `barge_in_rejected` | `heard`, `reason` | Not an interruption: `echo` or `no words` |
| `barge_in` | `heard_so_far` | Interrupted; what the visitor had heard of the answer |
| `interrupted_while_thinking` | | The visitor spoke again before the answer started |
| `turn_done` | `answer` | Finished; the full answer text |
| `error` | `error` | The turn failed |

## `device`

| Kind | Data | Meaning |
|------|------|---------|
| `connected` | `version` | A device connected |
| `disconnected` | | It left or went silent |
| `state` | `state`, `detail` | State change; `detail` says why listening started (`wake`, `follow_up`, `barge_in`, `add_to`) or what is being recorded |
| `wake_model_loaded` | `model` | The device's detector loaded a model |
| `wake_model_missing` | | No wake model available |
| `wake_model_error` | `error` | The model file failed to load |

## `knowledge`

| Kind | Data | Meaning |
|------|------|---------|
| `processing` | `id`, `title` | Indexing started |
| `ready` | `id`, `title`, `chunks`, `embedded` | Indexed |
| `failed` | `id`, `error` | Indexing failed |
| `updated` | `id` | Title, enabled or pinned changed |
| `deleted` | `id` | Removed |

## `training`

| Kind | Data | Meaning |
|------|------|---------|
| `sample` | `id`, `kind`, `source`, `accepted`, `reasons`, `transcript` | A sample was graded |
| `progress` | the job: `id`, `stage`, `progress` (0 to 1), `message` and so on | Training progress |
| `finished` | the job with `status`, `model_id`, `metrics`, `warnings`, `error` | Training ended |

Training stages: `synth_positive`, `synth_negative`, `augment`, `features`, `train`, `evaluate`, `done`.

## `system`

| Kind | Data | Meaning |
|------|------|---------|
| `models_loaded` | `asr`, `tts` | Background model loading finished |
