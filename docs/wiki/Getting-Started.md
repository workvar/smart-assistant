# Getting Started

This runs the whole system on one Mac: the server, and the device client using the Mac's own microphone and speaker. It is the quickest way to hear the assistant before setting up a Raspberry Pi.

## You need

- macOS 12 or newer, with [Homebrew](https://brew.sh)
- Python 3.10 or newer (`brew install python@3.12`; 3.14 is also tested)
- Node.js 18 or newer (`brew install node`), for the admin console
- [Ollama](https://ollama.com) installed and running
- About 6 GB of free disk space (voices, speech model, language model)

## 1. Get the code

The server and the device client are separate repositories. Clone them side by side as `server/` and `client/`; every path in this wiki assumes that layout, and the server's end-to-end test finds the client there.

```bash
mkdir smart-assistant && cd smart-assistant
git clone https://github.com/workvar/mayaai-server.git server
git clone https://github.com/workvar/mayaai-client.git client
```

## 2. Install and start the server

```bash
cd server
bash scripts/setup.sh
./scripts/run.sh
```

`setup.sh` creates a virtual environment, installs the Python packages and openWakeWord, downloads the Piper binary and the voices (about 400 MB), pulls the Ollama models (`gemma3:4b` and `nomic-embed-text`), builds the admin console and creates `config.ini`. It is safe to run again.

The server starts listening on port 8000 straight away and loads Whisper and the voices in the background. The first start downloads the Whisper model, which takes a minute.

Open **http://localhost:8000/admin/**. The panel at the bottom left shows Transcription, Voice, Language model and Embeddings turning to "ready".

## 3. Start a device

In a second terminal:

```bash
cd smart-assistant/client
./scripts/install.sh
./scripts/run.sh --server ws://localhost:8000/ws/device
```

macOS asks for microphone permission for your terminal the first time. The Live page of the admin console now shows the device as **Waiting**, and the mic level moves when you talk.

## 4. Talk to it

Say **"Hello Smart Assistant"**, pause briefly, then ask something like "What courses do you offer?". Watch the Live page: you will see the wake word heard and confirmed, your words transcribed, the passages found, and the answer spoken.

> **No wake model ships with the repository.** The server looks for the profile's model file (`hello_smart_assistant.onnx` for the default profile) in `server/data/`, `client/` and the working directory; if none is found the Live page shows "No wake model available" and nothing wakes. Train one (see [Wake Word Training](Wake-Word-Training)), or as a stopgap activate the built-in `hey_jarvis` model on the Wake word page and say "Hey Jarvis". You can always test answers by typing in **Knowledge, Try a question**.

## 5. Make it yours

1. **Knowledge:** on the Knowledge page, upload your prospectus or fee sheet, or write a note. Use "Try a question" to check answers without speaking. See [Knowledge Base](Knowledge-Base).
2. **Wake word:** record 30 to 50 takes of "Hello Smart Assistant" from several people and train. See [Wake Word Training](Wake-Word-Training).
3. **Behaviour:** adjust answer length, follow-up time and sensitivity on the Settings page. See [Settings Reference](Settings-Reference).

## Next

- Move the device to a Raspberry Pi: [Device Installation: Raspberry Pi](Device-Installation-Raspberry-Pi)
- Move the server to the production Windows machine: [Server Installation: Windows](Server-Installation-Windows)
