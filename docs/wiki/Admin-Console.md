# Admin Console

The admin console is served by the server at **`http://<server>:8000/admin/`**. It works in any modern browser on the LAN, on desktop or phone. There is no login: keep the server on a trusted network (see [Deployment and Operations](Deployment-and-Operations#security)).

The left rail has four pages and, at the bottom, the health of each server component: Transcription (Whisper), Voice (Kokoro/Piper), Language model (Ollama) and Embeddings (the knowledge search model).

## Live

The large circle shows the device state in the same colour as the Pi's LEDs, and its glow follows the microphone level. Below the title:

- **Request progress:** Waiting, Checking wake word, Listening, Thinking, Speaking, Ready for a follow-up. The current step is filled.
- **Device details:** device name, mic level and room noise floor in dB, network round trip, active wake model, and any lost audio frames.

**Activity** lists recent requests, newest first, titled with what the visitor said. Each step has a time: wake word heard, confirmed or ignored (with the reason), request started and finished, transcript, passages found, answer started, interruptions and how they were understood. This is the quickest way to see why the assistant did something. The full list of events is in [Events Reference](Events-Reference).

**Speaker test** makes the device say any text, and **Forget the conversation** clears the current visitor's history.

## Knowledge

- **Try a question:** type a question and see the exact answer the assistant would give, how long it took, and which passages it used with their match scores.
- **Upload documents:** drag in PDF, Word, text, Markdown, CSV or HTML files (up to 25 MB each).
- **Write a note:** a title and a few sentences. Tick "Always include" for facts that must be in every answer, such as opening hours.
- **Documents:** each document shows its status (Indexing, Ready, Ready with keyword search only, Failed, Off) and lets you show its passages, turn it off, pin or unpin it, or delete it. **Re-index everything** re-embeds all documents, for example after installing the embedding model.

Details: [Knowledge Base](Knowledge-Base).

## Wake word

- **Sample buckets:** the wake phrase, other speech and room sound, with accepted counts against a suggested target. Click one to record that type.
- **Record:** choose Device mic, This computer's mic, or Upload files. Press Record; the device beeps and turns amber, you speak, and the result appears as **Sample taken** or **Sample not taken** with the reason and a playback control. Tick "Keep going" to record take after take.
- **Samples:** every take with what was heard, the reasons it was not used, playback, "Use anyway" / "Exclude" overrides and Delete.
- **Train:** edit the phrases and start a run. Progress shows each stage; the result reports how many held-out wake phrases were caught and how many other clips fired.
- **Models:** every trained model, the profile's model and the built-in openWakeWord models. "Use this model" switches all devices instantly.

Details: [Wake Word Training](Wake-Word-Training).

## Settings

One panel per group (wake word, microphone processing, listening, interruptions, answers, device) with sliders, switches and fields. **Save settings** applies them immediately; **Discard changes** reverts to what is saved. Every setting is described in [Settings Reference](Settings-Reference).

## Browser microphone note

Browsers only allow microphone access on `https://` pages or on `localhost`. "This computer's mic" therefore works when you open the console on the server itself (`http://localhost:8000/admin/`). From another machine, record on the device or upload files, or put the server behind HTTPS (see [Deployment and Operations](Deployment-and-Operations#https)).
