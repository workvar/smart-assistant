# Interruptions

Real conversations are messy. Visitors talk over the assistant, add to their question before it answers, or change their mind. The assistant handles three situations.

## 1. Talking while the assistant speaks (barge-in)

The microphone always hears the speaker, so the problem is telling a person from the assistant's own voice.

```mermaid
sequenceDiagram
    participant V as Visitor
    participant P as Pi
    participant S as Server
    S-->>P: speech audio
    Note over S: learns the echo level<br/>while nobody else talks
    V->>P: "and what about the library?"
    P->>S: mic frames
    S->>S: voiced, loud enough, 350 ms
    S-->>P: duck volume to 30%
    S->>S: transcribe the candidate
    alt empty or matches what the assistant just said
        S-->>P: unduck
    else a real interruption
        S-->>P: stop_audio, unduck
        S-->>P: state listening
        Note over S: keeps recording from where<br/>the visitor started
    end
```

**Detection.** While the assistant speaks, the server learns the echo level: how loud its voice is at the microphone when nobody else talks (the first 250 ms of playback, then continuously during quiet moments). A candidate interruption needs:

- speech probability above `barge_in.vad_threshold` (0.7, stricter than normal listening),
- a level at least `barge_in.echo_margin_db` (6 dB) above the echo level,
- sustained for `barge_in.min_speech_ms` (350 ms), allowing one short dip.

**Confirmation.** On a candidate, the Pi immediately ducks the volume to `barge_in.duck_level`, which feels instant to the visitor. The server waits about half a second for more words, transcribes from the start of the candidate, and checks it against the **echo guard**: the list of sentences the assistant sent to the speaker with the times each was audible. If most of the heard words are words the assistant just said, it is echo. Empty transcripts are rejected too. Otherwise:

- playback stops with a short fade, and queued audio is dropped on both sides,
- the answer being generated is cancelled,
- what the visitor actually heard of the answer is saved in the conversation, marked as interrupted,
- recording continues from where the visitor started speaking (with pre-roll), so no words are lost.

**Wake word.** Saying "Hello Smart Assistant" mid-answer interrupts too, after the same verification, unless the assistant just said the phrase itself.

## 2. Talking while the assistant thinks

If the visitor speaks during **Thinking** (after the request ended, before the answer starts) for `barge_in.min_speech_ms`, the pending answer is cancelled and the assistant listens again. When the new words end:

| The new words | Result |
|---------------|--------|
| Start with "no", "actually", "I mean", "sorry", "wait", "instead", "not that" | **Correction:** the new words replace the request |
| Anything else | **Continuation:** appended to the first request ("what are the fees" + "for the hostel") |

If the first request had not been transcribed yet when the visitor spoke again, it is transcribed from the saved audio first.

## 3. What the interruption means

Every utterance after an interruption is classified before answering.

| Kind | Examples | What the assistant does |
|------|----------|----------------|
| Stop | "stop", "cancel", "never mind", "that's enough", "thank you", "bas", "ruko", "chup" | Short acknowledgement tone, no answer, follow-up window |
| Repeat | "say that again", "repeat", "pardon", "what did you say" | Repeats its last answer |
| Correction | "no, I meant the library timings" | Answers the corrected request |
| Related | "and what about the mess?", "is it cheaper for girls?", "how much are hostel rooms per month?" | Answers with the interrupted question and what it had said in the prompt |
| New topic | "who is the principal?" | Answers only the new question |

Stop and repeat are recognised only in short utterances (up to six or seven words), so "can you stop by the office and tell me the fee" is a question, not a command.

Related versus new topic uses, in order: follow-up cue words at the start ("and", "also", "what about", "how about", "then", "which", "how much"), pronouns early in the sentence ("it", "that", "there", "they"), the embedding similarity of the two questions (0.62 or more), and shared content words (a third or more).

For a related interruption the language model receives a note like:

> (The visitor interrupted your answer to "what are the hostel fees". You had said: "The hostel fee is fifty thousand rupees per year." They are following up on it, so answer in that light.)

## Follow-ups without the wake word

After an answer finishes playing, the assistant stays in **Ready for a follow-up** for `listen.follow_up_s` (6 s). Sustained speech (200 ms) in that window starts a new request without the wake word. To avoid answering room chatter, a single stray word in that window is ignored unless it is a command or small talk.

## Tuning

| Symptom | Change |
|---------|--------|
| The assistant stops itself mid-sentence | Raise `barge_in.echo_margin_db`, lower the volume, move the speaker away from the mic, or use an echo-cancelling speakerphone |
| Hard to interrupt | Lower `barge_in.min_speech_ms` and `barge_in.echo_margin_db` |
| Visitors' second thoughts are ignored | Lower `barge_in.min_speech_ms` |
| Follow-ups pick up other people | Lower `listen.follow_up_s` |
