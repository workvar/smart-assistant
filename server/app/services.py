"""Long-lived singletons shared by device sessions and the GraphQL API."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from .config import SERVER_DIR, Config
from .dialog.llm import OllamaClient
from .events import EventBus
from .knowledge.service import KnowledgeService
from .settings import SettingsStore
from .speech.asr import AsrService
from .speech.tts import TtsService
from .wake.registry import WakeModelRegistry
from .wake.verifier import WakeVerifier

if TYPE_CHECKING:
    from .device.hub import DeviceHub
    from .training.jobs import TrainingManager
    from .training.samples import SampleStore

_SRC = SERVER_DIR / "personalization" / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import personalization  # noqa: E402

_EXTRA_PHRASES = {
    "llm_down": "Sorry, I can't reach my knowledge right now. Please try again in a moment.",
    "unclear": "Sorry, I didn't catch that.",
    "trouble": "Sorry, something went wrong. Please try again.",
}


@dataclass
class Services:
    config: Config
    settings: SettingsStore
    bus: EventBus
    profile: object
    asr: AsrService
    tts: TtsService
    llm: OllamaClient
    knowledge: KnowledgeService
    wake_models: WakeModelRegistry
    verifier: WakeVerifier
    hub: Optional["DeviceHub"] = None
    samples: Optional["SampleStore"] = None
    trainer: Optional["TrainingManager"] = None
    vad_factory: Optional[object] = None   # test hook: per-device VAD constructor
    wake_loader: Optional[object] = None   # test hook: openWakeWord model loader
    _quick: list = field(default_factory=list)

    def __post_init__(self) -> None:
        self._quick = personalization.quick_reply_patterns(self.profile)

    # ---- profile-derived helpers -----------------------------------------
    @property
    def assistant_name(self) -> str:
        return self.profile.identity.assistant_name  # type: ignore[attr-defined]

    @property
    def system_rules(self) -> str:
        return personalization.system_rules(self.profile)

    def context_block(self, text: str) -> str:
        return personalization.context_block(self.profile, text)

    def phrase(self, key: str) -> str:
        value = self.profile.phrases.get(key) if hasattr(self.profile, "phrases") else None  # type: ignore[attr-defined]
        if isinstance(value, list):
            value = value[0] if value else None
        return value or _EXTRA_PHRASES.get(key, "")

    def quick_reply(self, text: str) -> Optional[str]:
        """Canned answer for short greetings and small talk, else None."""
        if len(text.split()) > 6:
            return None
        key = personalization.match_quick_reply(self._quick, text)
        return self.profile.quick_replies.get(key) if key else None  # type: ignore[attr-defined]

    @property
    def wake_phrases(self) -> list[str]:
        return list(self.profile.wake.phrases)  # type: ignore[attr-defined]


def build_services(config: Config, profile=None) -> Services:
    profile = profile or personalization.get_profile()
    bus = EventBus()
    settings = SettingsStore(config.data_dir / "settings.json")
    asr = AsrService(config.asr, profile.asr.initial_prompt)
    tts = TtsService(config.tts, config.resolve)
    llm = OllamaClient(config.ollama)

    from .knowledge.db import Database
    from .knowledge.store import DocumentStore

    knowledge = KnowledgeService(DocumentStore(Database(config.data_dir / "knowledge.db")), llm, bus)
    model_file = profile.wake.model_file
    registry = WakeModelRegistry(
        config.data_dir / "wake_models",
        [SERVER_DIR / "data" / model_file, SERVER_DIR.parent / "client" / model_file, Path(model_file)],
        list(profile.wake.phrases),
    )
    verifier = WakeVerifier(asr, profile.wake.phrases, profile.wake.confusables)
    return Services(config, settings, bus, profile, asr, tts, llm, knowledge, registry, verifier)
