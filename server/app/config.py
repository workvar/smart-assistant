"""Static configuration read once from config.ini.

Values that should change at runtime (thresholds, timings, denoiser) live in
`settings.py` instead, so the admin UI can edit them without a restart.
"""
from __future__ import annotations

import configparser
from dataclasses import dataclass, field
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class OllamaConfig:
    base_url: str = "http://localhost:11434"
    chat_model: str = "gemma3:4b"
    embed_model: str = "nomic-embed-text"
    keep_alive: str = "30m"


@dataclass(frozen=True)
class AsrConfig:
    model_size: str = "base.en"
    language: str = "en"
    device: str = "auto"
    compute_type: str = "int8"


@dataclass(frozen=True)
class TtsConfig:
    kokoro_model: str = "voices/kokoro-v1.0.onnx"
    kokoro_voices: str = "voices/voices-v1.0.bin"
    kokoro_voice: str = "af_heart"
    piper_voice_en: str = "voices/en_US-amy-medium.onnx"
    piper_voice_hi: str = "voices/hi_IN-priyamvada-medium.onnx"


@dataclass(frozen=True)
class Config:
    host: str = "0.0.0.0"
    port: int = 8000
    data_dir: Path = SERVER_DIR / "data"
    admin_dist: Path = SERVER_DIR / "admin-ui" / "dist"
    log_level: str = "INFO"
    log_file: str = ""
    max_history_turns: int = 6
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    asr: AsrConfig = field(default_factory=AsrConfig)
    tts: TtsConfig = field(default_factory=TtsConfig)

    def resolve(self, relative: str) -> Path:
        """Resolve a path from config.ini relative to the server folder."""
        path = Path(relative)
        return path if path.is_absolute() else SERVER_DIR / path


def _get(cp: configparser.ConfigParser, section: str, key: str, default: str) -> str:
    if cp.has_section(section):
        value = cp[section].get(key, "").strip()
        if value:
            return value
    return default


def load_config(path: str | Path | None = None) -> Config:
    """Load config.ini; every key is optional and falls back to a default."""
    cp = configparser.ConfigParser()
    ini = Path(path) if path else SERVER_DIR / "config.ini"
    if ini.exists():
        cp.read(ini, encoding="utf-8")

    d = Config()
    ollama_host = _get(cp, "OLLAMA", "host", "localhost")
    ollama_port = _get(cp, "OLLAMA", "port", "11434")
    data_dir = Path(_get(cp, "SERVER", "data_dir", str(d.data_dir)))
    return Config(
        host=_get(cp, "SERVER", "host", d.host),
        port=int(_get(cp, "SERVER", "port", str(d.port))),
        data_dir=data_dir if data_dir.is_absolute() else SERVER_DIR / data_dir,
        log_level=_get(cp, "LOGGING", "level", d.log_level).upper(),
        log_file=_get(cp, "LOGGING", "log_file", ""),
        max_history_turns=int(_get(cp, "CONVERSATION", "max_history", "6")),
        ollama=OllamaConfig(
            base_url=f"http://{ollama_host}:{ollama_port}",
            chat_model=_get(cp, "OLLAMA", "model", d.ollama.chat_model),
            embed_model=_get(cp, "RAG", "embed_model", d.ollama.embed_model),
        ),
        asr=AsrConfig(
            model_size=_get(cp, "WHISPER", "model_size", d.asr.model_size),
            language=_get(cp, "WHISPER", "language", d.asr.language),
            device=_get(cp, "WHISPER", "device", d.asr.device),
            compute_type=_get(cp, "WHISPER", "compute_type", d.asr.compute_type),
        ),
        tts=TtsConfig(
            kokoro_model=_get(cp, "TTS", "kokoro_model", d.tts.kokoro_model),
            kokoro_voices=_get(cp, "TTS", "kokoro_voices", d.tts.kokoro_voices),
            kokoro_voice=_get(cp, "TTS", "kokoro_voice", d.tts.kokoro_voice),
            piper_voice_en=_get(cp, "TTS", "voice_path", d.tts.piper_voice_en),
            piper_voice_hi=_get(cp, "TTS", "voice_path_hi", d.tts.piper_voice_hi),
        ),
    )
