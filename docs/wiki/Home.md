# Smart Assistant

Smart Assistant is a voice receptionist. A Raspberry Pi with a microphone, a speaker and an LED strip sits at the front desk; a server in the back office does all of the listening, thinking and talking. Visitors say "Hello Smart Assistant", ask a question, and get a short spoken answer drawn from documents you upload.

This wiki covers installing, running, tuning and developing Smart Assistant.

## Start here

| If you want to | Read |
|----------------|------|
| See Smart Assistant working in 15 minutes on one Mac | [Getting Started](Getting-Started) |
| Set up the production server on Windows | [Server Installation: Windows](Server-Installation-Windows) |
| Set up the server on a Mac | [Server Installation: macOS](Server-Installation-macOS) |
| Set up the desk device | [Device Installation: Raspberry Pi](Device-Installation-Raspberry-Pi) |
| Choose a microphone, speaker and LEDs | [Hardware Guide](Hardware-Guide) |
| Teach the assistant what to say | [Knowledge Base](Knowledge-Base) |
| Make "Hello Smart Assistant" reliable | [Wake Word Training](Wake-Word-Training) |
| Check what hardware and software you need | [System Requirements](System-Requirements) |
| Call the API from a script | [API Overview](API-Overview) |
| Find your way around the code | [Server Code Reference](Server-Code-Reference), [Client Code Reference](Client-Code-Reference) |
| Fix something | [Troubleshooting](Troubleshooting) |

## How it works in one picture

```mermaid
flowchart LR
    subgraph Desk["Front desk: Raspberry Pi 4"]
        MIC[Microphone] --> PI[smart_assistant_client]
        PI --> SPK[Speaker]
        PI --> LED[LED strip]
    end
    subgraph Office["Server: Mac or Windows PC"]
        WS["/ws/device"] --> PIPE[Audio pipeline<br/>denoise, VAD, wake word]
        PIPE --> SESS[Device session<br/>state machine]
        SESS --> ASR[Whisper]
        SESS --> LLM[Ollama LLM]
        SESS --> TTS[Kokoro / Piper]
        SESS --> KB[(Knowledge base)]
        UI[Admin console] --> GQL[GraphQL API]
        GQL --> SESS
    end
    PI <-->|"mic audio up, speech and commands down"| WS
```

The Pi only moves audio and shows state. Everything else, including wake word detection, noise reduction and deciding when you have stopped talking, happens on the server. See [Architecture](Architecture).

## What Smart Assistant can do

- Wakes on "Hello Smart Assistant" with a two-stage check that keeps false wakes rare.
- Shows exactly what it is doing: waiting, checking the wake word, listening, thinking, speaking, or ready for a follow-up, on the LEDs, with short chirps, and live in the admin console.
- Lets visitors interrupt: talk over the assistant and it stops and listens; add words while it is thinking and it folds them into the question; say "stop" or "say that again" at any time.
- Accepts a follow-up question for a few seconds after answering, without the wake word.
- Answers from PDFs, Word files, text and typed notes, with search that works even without an embedding model.
- Learns a custom wake word from samples recorded on the device, in the browser, or uploaded.
- Speaks English (Kokoro) and Hindi (Piper).

## All pages

**Using Smart Assistant:** [Getting Started](Getting-Started), [Admin Console](Admin-Console), [Knowledge Base](Knowledge-Base), [Wake Word Training](Wake-Word-Training), [Settings Reference](Settings-Reference)

**Installing:** [System Requirements](System-Requirements), [Server Installation: macOS](Server-Installation-macOS), [Server Installation: Windows](Server-Installation-Windows), [Device Installation: Raspberry Pi](Device-Installation-Raspberry-Pi), [Hardware Guide](Hardware-Guide), [Configuration Files](Configuration-Files), [Deployment and Operations](Deployment-and-Operations)

**How it works:** [Architecture](Architecture), [Audio Pipeline](Audio-Pipeline), [Wake Word Detection](Wake-Word-Detection), [Interruptions](Interruptions), [Conversation and Answers](Conversation-and-Answers), [Data and Storage](Data-and-Storage)

**API:** [API Overview](API-Overview), [GraphQL API](GraphQL-API), [GraphQL Schema](GraphQL-Schema), [Device Protocol](Device-Protocol), [Events Reference](Events-Reference)

**Developing:** [Development Guide](Development-Guide), [Server Code Reference](Server-Code-Reference), [Client Code Reference](Client-Code-Reference), [Admin UI Development](Admin-UI-Development), [Personalization Profiles](Personalization-Profiles), [Testing](Testing), [Contributing](Contributing)

**Help:** [Troubleshooting](Troubleshooting), [FAQ](FAQ), [Glossary](Glossary), [Changelog](Changelog)
