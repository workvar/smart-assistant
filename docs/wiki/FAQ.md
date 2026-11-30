# FAQ

**Does the assistant need the internet?**
No. Whisper, the voices, the language model (Ollama) and the wake word all run on your server. The internet is only needed to install and to download models.

**Is audio recorded?**
The device streams its microphone to the server continuously, because that is where the wake word is detected. The server keeps only the last 12 seconds in memory and discards it. Audio is saved to disk only when you record training samples. Transcripts and answers appear in the in-memory activity log (the last 500 events) and are lost on restart.

**Why not detect the wake word on the Pi like commercial speakers do?**
The server can afford a second check with full speech recognition, can record training samples from the device microphone, and can switch models instantly. The cost is that the device needs the server to wake. See [Wake Word Detection](Wake-Word-Detection#why-on-the-server).

**Can one server run several desks?**
Yes. Each device has its own session, state and conversation. Give each Pi a different hostname (or `[DEVICE] id`). Simultaneous questions share Whisper and the language model, so use a GPU for more than a couple of desks.

**Can it speak Hindi?**
Yes, with `[WHISPER] language` blank (auto-detect) and a multilingual model (`small` or `medium`). Answers containing Devanagari are spoken with the Piper Hindi voice. Wake word training targets the phrases you give it.

**Which language model should I use?**
`gemma3:4b` is a good balance on a CPU. With a GPU, larger models such as `gemma3:12b` or `qwen2.5:7b` answer better. Set `[OLLAMA] model` and pull it with `ollama pull`.

**Can I change the voice?**
Set `[TTS] kokoro_voice` (for example `af_bella`, `am_michael`, `bf_emma`, `bm_lewis`) and restart.

**Can I use a different wake phrase?**
Yes. Put it in the profile's `[wake] phrases` (see [Personalization Profiles](Personalization-Profiles)), or type it into the phrases box before training. Record samples of the new phrase.

**Can I reuse recordings from v1?**
They were made for the old wake phrase, so they are no longer examples of the wake word. They make good "other speech" samples, because they sound close to it: `python -m app.tools.import_samples <old samples folder> --kind negative`. The old v1 wake model does not match the new phrase; train a new one.

**Why GraphQL?**
One typed endpoint for queries, mutations, uploads and live subscriptions, which suits a console that is mostly live data. See [GraphQL API](GraphQL-API).

**Can visitors interrupt with any words, not just the wake word?**
Yes, as long as they are clearly louder than the assistant's own voice at the microphone. See [Interruptions](Interruptions).
