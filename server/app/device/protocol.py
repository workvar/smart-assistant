"""Wire format for /ws/device. See docs/PROTOCOL.md."""
from __future__ import annotations

import struct
from typing import Any

import numpy as np

MIC = 0x01
AUDIO = 0x02
_HEADER = struct.Struct("<BI")


class ProtocolError(ValueError):
    pass


def parse_mic(data: bytes) -> tuple[int, np.ndarray]:
    if len(data) < _HEADER.size or data[0] != MIC:
        raise ProtocolError("not a mic frame")
    _, seq = _HEADER.unpack_from(data)
    payload = data[_HEADER.size:]
    if len(payload) % 2:
        payload = payload[:-1]
    return seq, np.frombuffer(payload, dtype=np.int16)


def pack_audio(stream_id: int, pcm: bytes) -> bytes:
    return _HEADER.pack(AUDIO, stream_id & 0xFFFFFFFF) + pcm


def pack_mic(seq: int, pcm: bytes) -> bytes:
    """Used by tests and the simulator; the Pi has its own copy."""
    return _HEADER.pack(MIC, seq & 0xFFFFFFFF) + pcm


def msg(message_type: str, /, **fields: Any) -> dict[str, Any]:
    return {"type": message_type, **fields}
