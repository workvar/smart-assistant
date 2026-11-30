# Conversation and Answers

## The prompt

Each answer is built so Ollama can reuse its cache across turns:

```
[system]    profile rules + "LENGTH: at most N words and two sentences" + optional tone
[history]   previous exchanges with this visitor (append-only)
[user]      knowledge block + interruption note (if any) + "Visitor asks: ..."
```

The system message changes only when the profile or the Answers settings change. Retrieved knowledge rides in the final user message because it differs per question; keeping it out of the system message lets Ollama skip re-reading the rules every turn, which is most of the latency on a CPU.

The profile's rules (see [Personalization Profiles](Personalization-Profiles)) tell the model to answer only from the given information, speak in plain sentences with no markdown, keep it short, match the visitor's language, and use a fixed fallback reply when the answer is not in the knowledge.

Model options: temperature `reply.temperature` (0.3), top-p 0.9, `num_predict` `reply.num_predict` (120), context 4096 tokens, and `keep_alive` 30 minutes so the model stays loaded.

## Speaking while generating

Tokens stream from Ollama into a sentence splitter:

- The first chunk is released as soon as there is a clause of about 48 characters ending at a comma, so the assistant starts talking quickly.
- After that, whole sentences, which sound more natural.
- Decimals ("3.5 lakh") and abbreviations ("Dr.", "B.Tech", "e.g.") do not end a sentence.

A producer task synthesises up to three sentences ahead of playback, so there are no gaps. Markdown is stripped before synthesis so the assistant never says "asterisk". English uses Kokoro (resampled to 22.05 kHz); text containing Devanagari uses the Piper Hindi voice.

## Short cuts

Before calling the language model, short utterances (six words or fewer) are checked against the profile's **quick replies**: greetings, "how are you", "who are you", "what can you do", "thanks", "bye", "are you there". These answer instantly from the profile's fixed text.

## Memory

Each device keeps the last `[CONVERSATION] max_history` (6) exchanges. A receptionist usually talks to a new person each time, so the history is cleared when someone wakes the assistant after `device.session_reset_s` (120 s) of quiet. Interrupted answers are stored as what the visitor actually heard, marked "[the visitor interrupted here]". "Forget the conversation" on the Live page clears it by hand.

## When things fail

| Failure | Behaviour |
|---------|-----------|
| Ollama unreachable or timed out | The assistant says "Sorry, I can't reach my knowledge right now. Please try again in a moment." and the Live page shows the error |
| Nothing understood after a deliberate wake | The assistant says the profile's "unclear" phrase |
| Nothing understood in a follow-up or interruption | Silently returns to listening for the wake word |
| Any other error in a turn | Error chirp, playback stops, back to Waiting |

## Testing answers without speaking

"Try a question" on the Knowledge page (GraphQL `askText`) runs the same retrieval, rules and model as a spoken turn, without history, and shows the passages used.
