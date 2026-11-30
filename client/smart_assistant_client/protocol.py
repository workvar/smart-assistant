"""Binary framing shared with the server (see docs/PROTOCOL.md)."""
from __future__ import annotations

import struct

MIC = 0x01
AUDIO = 0x02
MIC_RATE = 16000
FRAME_SAMPLES = 512  # 32 ms
_HEADER = struct.Struct("<BI")


def pack_mic(seq: int, pcm: bytes) -> bytes:
    return _HEADER.pack(MIC, seq & 0xFFFFFFFF) + pcm


def unpack_audio(data: bytes) -> tuple[int, bytes]:
    if len(data) < _HEADER.size or data[0] != AUDIO:
        raise ValueError("not an audio frame")
    _, stream_id = _HEADER.unpack_from(data)
    return stream_id, data[_HEADER.size:]
