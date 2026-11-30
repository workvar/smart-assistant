# Deployment and Operations

## Recommended production layout

| Machine | Role | Notes |
|---------|------|-------|
| Windows PC with NVIDIA GPU | Smart Assistant server and Ollama | Wired network, static IP or DHCP reservation, sleep disabled |
| Raspberry Pi 4 at each desk | Device client | Wired network if possible, starts at boot |
| Any browser on the LAN | Admin console | `http://<server>:8000/admin/` |

Give the server a fixed address (a DHCP reservation on the router is easiest) so devices always find it.

## Windows service

Run the server at boot without anyone logged in. With [NSSM](https://nssm.cc):

```powershell
nssm install SmartAssistantServer "C:\smart-assistant\server\venv\Scripts\python.exe" "-m app"
nssm set SmartAssistantServer AppDirectory "C:\smart-assistant\server"
nssm set SmartAssistantServer AppStdout "C:\smart-assistant\server\data\server.log"
nssm set SmartAssistantServer AppStderr "C:\smart-assistant\server\data\server.log"
nssm set SmartAssistantServer Start SERVICE_AUTO_START
nssm start SmartAssistantServer
```

Set `PERSONA_PROFILE` with `nssm set SmartAssistantServer AppEnvironmentExtra PERSONA_PROFILE=maya-devi-university` if you use a different profile. Make sure Ollama also starts at boot (its installer adds a startup entry for the logged-in user; for a headless machine run `ollama serve` as a service the same way).

Without NSSM, Task Scheduler works: a task triggered "At startup", running `C:\smart-assistant\server\scripts\run.bat`, "Run whether user is logged on or not".

Disable sleep: Settings, System, Power, Screen and sleep, "Never" when plugged in.

## Raspberry Pi service

`client/scripts/setup-pi.sh` installs `smart-assistant-client.service` (systemd), which starts after the network and sound, restarts three seconds after any crash, and runs at a slightly raised priority for smooth audio.

```bash
sudo systemctl status smart-assistant-client
journalctl -u smart-assistant-client -f
```

## Logs

| Where | What |
|-------|------|
| Server console or `[LOGGING] log_file` | Model loading, device connections, errors, wake candidates |
| Admin console, Live page | Per-request timeline with reasons |
| `journalctl -u smart-assistant-client` on the Pi | Connection state, audio device errors |

Set `[LOGGING] level = DEBUG` for detail while diagnosing.

## Backups

Everything taught to the assistant is in `server/data/`:

- `knowledge.db` (documents and passages)
- `wake_samples/` (recordings)
- `wake_models/` (trained models)
- `settings.json`

Copy the whole folder while the server is stopped, or at least copy `knowledge.db` when no upload is in progress. Restoring is copying it back. Recordings are the most valuable part: they take people's time to make.

## Updating

```bash
cd smart-assistant/server && git pull
bash scripts/setup.sh --skip-piper --skip-voices --skip-ollama    # packages and admin build
# restart the server
```

On each Pi:

```bash
cd ~/smart-assistant/client && git pull && ./scripts/install.sh && sudo systemctl restart smart-assistant-client
```

Devices reconnect on their own after a server restart.

## Security

- The admin console and API have **no authentication**. Run the assistant on a trusted LAN only, never expose port 8000 to the internet, and use the Windows firewall rule limited to the Private profile.
- Audio is streamed unencrypted on the LAN. On a shared network, put the server behind a reverse proxy with HTTPS (below) and set `[SERVER] tls = true` on the devices.
- The microphone streams to the server continuously. Tell visitors the desk has a voice assistant. Nothing is stored except during training recordings; the 12-second ring buffer lives only in memory.

## HTTPS

A reverse proxy such as Caddy adds HTTPS with almost no configuration, which also allows recording training samples in the browser from any machine:

```
assistant.lan {
    tls internal
    reverse_proxy localhost:8000
}
```

WebSocket upgrades for `/ws/device` and `/graphql` pass through automatically. Point devices at `wss://assistant.lan/ws/device` (`[SERVER] url`).

## Capacity

Per device, the server spends roughly 2 ms of CPU per 32 ms frame on wake detection, voice detection and noise reduction, so one server comfortably handles several devices. The shared resources are Whisper and the language model: requests from several devices at the same moment queue for them. A GPU is the best upgrade when running more than one or two desks.
