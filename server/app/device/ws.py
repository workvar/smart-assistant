"""The /ws/device endpoint: handshake, heartbeat and the receive loop."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .. import __version__
from .link import DeviceLink
from .protocol import MIC, ProtocolError, msg, parse_mic
from .session import DeviceSession

log = logging.getLogger("smart_assistant.device")
router = APIRouter()
HEARTBEAT_S = 5.0
HELLO_TIMEOUT_S = 10.0


async def _heartbeat(ws: WebSocket, link: DeviceLink, session: DeviceSession) -> None:
    """Ping the Pi; close the socket if it goes silent (half-open connection)."""
    while not link.closed:
        await asyncio.sleep(HEARTBEAT_S)
        link.send(msg("ping", t=time.time()))
        if time.time() - session.last_seen > 3 * HEARTBEAT_S:
            log.warning("device %s silent for %.0fs; closing", session.id, time.time() - session.last_seen)
            await ws.close(code=1001)
            return


async def _hello(ws: WebSocket) -> dict:
    raw = await asyncio.wait_for(ws.receive_text(), timeout=HELLO_TIMEOUT_S)
    data = json.loads(raw)
    if data.get("type") != "hello":
        raise ProtocolError("first message must be hello")
    if int(data.get("mic_rate", 16000)) != 16000:
        raise ProtocolError("mic_rate must be 16000")
    return data


@router.websocket("/ws/device")
async def device_socket(ws: WebSocket) -> None:
    services = ws.app.state.services
    await ws.accept()
    try:
        hello = await _hello(ws)
    except Exception as exc:  # noqa: BLE001
        await ws.send_text(json.dumps(msg("error", message=f"handshake failed: {exc}")))
        await ws.close(code=1002)
        return

    device_id = str(hello.get("device_id") or "pi")[:64]
    link = DeviceLink(ws)
    link.start()
    session = DeviceSession(device_id, services, link)
    previous = services.hub.add(session)
    if previous is not None:
        await previous.link.close()
    link.send(msg("welcome", session_id=uuid.uuid4().hex, server_version=__version__,
                  heartbeat_s=HEARTBEAT_S))
    session.start()
    services.bus.publish("device", "connected", {"version": hello.get("version", "")}, device_id=device_id)
    log.info("device %s connected (%s)", device_id, hello.get("version", "?"))
    beat = asyncio.create_task(_heartbeat(ws, link, session))

    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            data = message.get("bytes")
            if data:
                if data[0] == MIC:
                    seq, pcm = parse_mic(data)
                    session.on_audio(seq, pcm)
                continue
            text = message.get("text")
            if text:
                try:
                    session.on_message(json.loads(text))
                except json.JSONDecodeError:
                    log.debug("bad json from %s", device_id)
    except (WebSocketDisconnect, RuntimeError, ProtocolError) as exc:
        log.info("device %s disconnected: %s", device_id, exc)
    finally:
        beat.cancel()
        await session.close()
        await link.close()
        services.hub.remove(session, time.time())
        services.bus.publish("device", "disconnected", {}, device_id=device_id)
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass
