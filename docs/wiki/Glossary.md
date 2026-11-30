# Glossary

| Term | Meaning |
|------|---------|
| **Barge-in** | Talking over the assistant while it speaks, to interrupt it |
| **Continuation** | Words added while the assistant is thinking that extend the request |
| **Correction** | Words added that replace the request ("no, I meant...") |
| **Ducking** | Lowering playback volume while checking a possible interruption |
| **Earcon** | A short tone that signals a state (listening, error, sample taken) |
| **Echo guard** | Server component that recognises the assistant's own words coming back through the mic |
| **Echo level** | How loud the assistant's voice is at the microphone, measured during playback |
| **Embedding** | A vector representing the meaning of text, used for knowledge search |
| **Endpointer** | Logic that decides when a request starts and ends |
| **Follow-up window** | Seconds after an answer when speech counts without the wake word |
| **Hybrid retrieval** | Knowledge search combining embeddings (meaning) and keywords |
| **N-of-M voting** | Requiring several recent frames to agree before a wake word counts |
| **Noise floor** | The level of the room when nobody is speaking |
| **openWakeWord** | The open-source wake word engine used for stage one |
| **Passage (chunk)** | A paragraph-sized piece of a document used for retrieval |
| **Pinned note** | Knowledge included in every answer |
| **Pre-roll** | Audio kept from just before speech was detected |
| **Profile** | A personalization package: name, phrases, rules, replies |
| **Quick reply** | A canned answer to small talk that skips the language model |
| **Refractory period** | Time after a wake hit during which another cannot fire |
| **Ring buffer** | Fixed-length audio history addressed by absolute sample index |
| **Session** | The server's state machine for one connected device |
| **Speculative transcription** | Starting Whisper during the pause before the request is known to have ended |
| **Stage one / stage two** | The neural wake detector / the Whisper verification of each hit |
| **Stream id** | Number identifying one piece of playback so stale audio can be dropped |
| **Turn** | One request and its answer (`t1`, `t2`, ...) |
| **VAD** | Voice activity detection: the probability a frame contains speech (Silero) |
| **VAD gate** | Frames below this speech probability cannot vote for the wake word |
