import logging

import pytest


@pytest.fixture
def resolve(fake_profile):
    from wake_model import resolve_wake_models
    return resolve_wake_models


def test_auto_uses_profile_model_file(resolve, tmp_path):
    (tmp_path / "hello_maya.onnx").write_bytes(b"x")
    assert resolve("auto", tmp_path) == [str(tmp_path / "hello_maya.onnx")]


@pytest.mark.parametrize("value", ["", "   ", None])
def test_empty_value_means_auto(resolve, tmp_path, value):
    assert resolve(value, tmp_path) == [str(tmp_path / "hello_maya.onnx")]


def test_auto_is_case_insensitive(resolve, tmp_path):
    assert resolve("AUTO", tmp_path) == [str(tmp_path / "hello_maya.onnx")]


def test_auto_can_be_combined_with_explicit_models(resolve, tmp_path):
    result = resolve("auto, ./hello_john.onnx", tmp_path)
    assert result == [str(tmp_path / "hello_maya.onnx"), "./hello_john.onnx"]


def test_explicit_models_are_left_untouched(resolve, tmp_path):
    value = "./hello_maya.onnx, ./hello_john.onnx"
    assert resolve(value, tmp_path) == ["./hello_maya.onnx", "./hello_john.onnx"]


def test_missing_profile_model_logs_training_hint(resolve, tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="maya.wake_model"):
        resolve("auto", tmp_path)
    assert "hello_maya.onnx" in caplog.text
    assert "train_wake_word" in caplog.text
    assert "Hello Maya" in caplog.text


def test_present_profile_model_does_not_warn(resolve, tmp_path, caplog):
    (tmp_path / "hello_maya.onnx").write_bytes(b"x")
    with caplog.at_level(logging.WARNING, logger="maya.wake_model"):
        resolve("auto", tmp_path)
    assert caplog.text == ""
