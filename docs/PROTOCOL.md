# Device protocol (`/ws/device`)

One persistent WebSocket per device. Text frames are JSON control messages,
binary frames carry audio. The Pi connects, sends `hello`, then streams its mic
continuously for as long as the socket is open.

## Binary frames

All integers are little-endian. PCM is signed 16-bit mono.

| Byte 0 | Direction | Layout | Notes |
|--------|-----------|--------|-------|
| `0x01` | Pi to server | `u8 kind, u32 seq, PCM` | Mic audio, 16 kHz, 512 samples (32 ms) per frame |
| `0x02` | server to Pi | `u8 kind, u32 stream_id, PCM` | Playback audio at the rate announced in `play_start` |

`seq` lets the server detect dropped frames. `stream_id` lets the Pi drop audio
that belongs to a stream it was told to stop, so a cancelled answer can never
leak out of the speaker after an interruption.

## Pi to server (JSON)

| type | Fields | When |
|------|--------|------|
| `hello` | `device_id`, `version`, `mic_rate`, `frame_samples`, `capabilities` (`leds`, `volume`) | First message after connect |
| `playback` | `stream_id`, `event` (`started`, `drained`, `stopped`), `played_ms` | The speaker actually started, finished, or was stopped |
| `pong` | `t` | Reply to `ping` |
| `stats` | `cpu_temp`, `xruns`, `dropped_frames`, `volume` | Every 30 s |

## Server to Pi (JSON)

| type | Fields | Meaning |
|------|--------|---------|
| `welcome` | `session_id`, `server_version`, `heartbeat_s` | Accepted |
| `state` | `state`, `turn_id`, `detail` | Authoritative state; the Pi maps it to LEDs and earcons |
| `play_start` | `stream_id`, `sample_rate`, `kind` (`speech`, `cue`) | Audio for `stream_id` follows |
| `play_end` | `stream_id` | No more audio for this stream; Pi reports `drained` when the buffer empties |
| `stop_audio` | `stream_id` or null, `fade_ms` | Stop now (null stops everything) |
| `duck` | `level` (0 to 1), `ms` | Lower playback volume (barge-in candidate) |
| `unduck` | `ms` | Restore volume |
| `cue` | `name` | Play a local earcon: `wake`, `listen_end`, `error`, `stop_ack`, `record_start`, `sample_ok`, `sample_bad` |
| `led` | `pattern`, `color`, `ms` | Temporary LED override (training feedback) |
| `volume` | `level` (0 to 1) | Set master volume |
| `ping` | `t` | Heartbeat every 5 s |

## Liveness

* Server sends `ping` every 5 s. The Pi answers `pong`. The server shows the
  round-trip time in the admin UI and marks the device offline after 15 s
  without traffic.
* The Pi reconnects with exponential backoff (0.5 s up to 10 s) if it hears
  nothing for 15 s or the socket closes, and shows the `offline` LED meanwhile.
* After a reconnect the server resets the device to `idle`.

## Example turn

```
Pi   0x01 frames ...................................................
Srv  {"type":"state","state":"waking","turn_id":"t7"}
Srv  {"type":"state","state":"listening","turn_id":"t7"}     (Pi chirps)
Srv  {"type":"state","state":"thinking","turn_id":"t7"}
Srv  {"type":"play_start","stream_id":12,"sample_rate":22050,"kind":"speech"}
Srv  {"type":"state","state":"speaking","turn_id":"t7"}
Srv  0x02 frames for stream 12 ...
Srv  {"type":"play_end","stream_id":12}
Pi   {"type":"playback","stream_id":12,"event":"drained","played_ms":4100}
Srv  {"type":"state","state":"follow_up","turn_id":"t7"}
Srv  {"type":"state","state":"idle"}                          (after 6 s)
```
