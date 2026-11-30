# Device Protocol

One persistent WebSocket per device at **`/ws/device`**. Text frames are JSON control messages; binary frames carry audio. The Pi connects, sends `hello`, then streams its microphone for as long as the socket is open.

## Binary frames

Little-endian. PCM is signed 16-bit mono.

| Byte 0 | Direction | Layout | Notes |
|--------|-----------|--------|-------|
| `0x01` | Pi to server | `u8 kind, u32 seq, PCM` | Microphone, 16 kHz, 512 samples (32 ms) per frame |
| `0x02` | Server to Pi | `u8 kind, u32 stream_id, PCM` | Playback at the rate announced in `play_start` (22050 Hz) |

`seq` increases by one per frame; gaps are counted as dropped frames and shown in the admin console. `stream_id` lets the Pi drop audio from a stream it was told to stop.

Bandwidth: about 33 KB/s up (256 kbit/s) and, while speaking, about 44 KB/s down.

## Pi to server

| `type` | Fields | When |
|--------|--------|------|
| `hello` | `device_id`, `version`, `mic_rate` (must be 16000), `frame_samples`, `capabilities` | First message, within 10 s of connecting |
| `playback` | `stream_id`, `event` (`started`, `drained`, `stopped`), `played_ms` | The speaker started, finished after `play_end`, or was stopped |
| `pong` | `t` | Reply to `ping`, echoing its `t` |
| `stats` | `cpu_temp`, `xruns`, `dropped_frames`, `volume` | Every 30 s |

## Server to Pi

| `type` | Fields | Meaning |
|--------|--------|---------|
| `welcome` | `session_id`, `server_version`, `heartbeat_s` | Handshake accepted |
| `error` | `message` | Handshake rejected (then the socket closes) |
| `state` | `state`, `turn_id`, `detail` | Authoritative state; drives LEDs |
| `play_start` | `stream_id`, `sample_rate`, `kind` | Audio for this stream follows; replaces any current stream |
| `play_end` | `stream_id` | No more audio; report `drained` when the buffer empties |
| `stop_audio` | `stream_id` or null, `fade_ms` | Stop now with a short fade; null stops whatever is playing |
| `duck` | `level`, `ms` | Lower the volume (possible interruption) |
| `unduck` | `ms` | Restore the volume |
| `cue` | `name` | Play an earcon: `wake`, `listen_end`, `stop_ack`, `error`, `record_start`, `sample_ok`, `sample_bad` |
| `led` | `pattern`, `color`, `ms` | Temporary LED override (`green` or `red` after a training sample) |
| `volume` | `level` | Master volume 0 to 1 |
| `ping` | `t` | Heartbeat every 5 s |

States: `idle`, `waking`, `listening`, `thinking`, `speaking`, `follow_up`, `training`, `error`. The Pi adds `offline` locally.

The reference client always sends `played_ms: 0` in `playback` reports; the server keeps its own playback clock.

## Liveness

| Side | Rule |
|------|------|
| Server | Pings every 5 s. Closes the socket after 15 s without any message or audio from the device |
| Pi | Treats 15 s without anything from the server as a dead link. Reconnects with backoff 0.5, 1, 2, 4, 8, 10 s |
| Both | On reconnect the device starts in `idle`; a device connecting with an id already in use replaces the old session |

## Pacing

The server sends speech no more than 1.2 s ahead of real time. The Pi's buffer therefore stays short, a stop takes effect within one audio block, and the server can tell which sentences the visitor actually heard when interrupted.

## Example

```
Pi   {"type":"hello","device_id":"front-desk","version":"2.0.0","mic_rate":16000,"frame_samples":512}
Srv  {"type":"welcome","session_id":"9f2c...","server_version":"2.0.0","heartbeat_s":5}
Srv  {"type":"volume","level":0.8}
Srv  {"type":"state","state":"idle","turn_id":"","detail":""}
Pi   0x01 frames, continuously
Srv  {"type":"state","state":"waking","turn_id":"t7","detail":"wake"}
Srv  {"type":"state","state":"listening","turn_id":"t7","detail":""}
Srv  {"type":"cue","name":"wake"}
Srv  {"type":"state","state":"thinking","turn_id":"t7","detail":""}
Srv  {"type":"play_start","stream_id":12,"sample_rate":22050,"kind":"speech"}
Srv  {"type":"state","state":"speaking","turn_id":"t7","detail":""}
Srv  0x02 frames for stream 12
Srv  {"type":"play_end","stream_id":12}
Pi   {"type":"playback","stream_id":12,"event":"drained","played_ms":0}
Srv  {"type":"state","state":"follow_up","turn_id":"t7","detail":""}
Srv  {"type":"state","state":"idle","turn_id":"t7","detail":""}
```

## Writing another device

Any device that speaks this protocol works: an ESP32 with an I2S microphone, a browser page, or a desktop app. Send 16 kHz mono frames continuously after `hello`, play `0x02` frames for the current `stream_id`, honour `stop_audio`, report `drained` after `play_end`, and answer `ping`.

---
*This page is a copy of [Device Protocol](https://github.com/workvar/mayaai-server/wiki/Device-Protocol) from the system wiki in mayaai-server, which is the source of truth.*
