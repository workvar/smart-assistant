"""Test setup: put client/ on sys.path and stub the profile loader."""

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def fake_profile(monkeypatch):
    """Replace `persona` with a stub so tests need no TOML or profile files."""
    stub = ModuleType("persona")
    stub.get_profile = lambda: SimpleNamespace(
        wake=SimpleNamespace(model_file="hello_maya.onnx", phrases=["Hello Maya"])
    )
    monkeypatch.setitem(sys.modules, "persona", stub)
    monkeypatch.delitem(sys.modules, "wake_model", raising=False)
    return stub
