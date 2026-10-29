"""Unit tests for WhisperASRAdapter."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest

from src.subtitle.adapters.whisper_asr import WhisperASRAdapter


def test_whisper_transcribe_mocked(tmp_path):
    fake_audio = tmp_path / "test_audio.wav"
    fake_audio.write_bytes(b"RIFF....WAVEfmt ....data....")

    adapter = WhisperASRAdapter(model_name="tiny")

    mock_model = MagicMock()
    mock_seg1 = SimpleNamespace(start=0.0, end=1.5, text=" 大家好 ", avg_logprob=-0.2)
    mock_seg2 = SimpleNamespace(start=1.6, end=3.2, text=" 今天我们测试 ", avg_logprob=-0.1)
    mock_info = SimpleNamespace(language="zh", language_probability=0.99)

    mock_model.transcribe.return_value = ([mock_seg1, mock_seg2], mock_info)

    with patch.object(adapter, "_get_model", return_value=mock_model):
        results = adapter.transcribe(fake_audio)
        assert len(results) == 2
        assert results[0].index == 1
        assert results[0].start_ms == 0
        assert results[0].end_ms == 1500
        assert results[0].text_zh == "大家好"
        assert results[1].index == 2
        assert results[1].start_ms == 1600
        assert results[1].end_ms == 3200
        assert results[1].text_zh == "今天我们测试"


def test_whisper_file_not_found():
    adapter = WhisperASRAdapter(model_name="tiny")
    with pytest.raises(FileNotFoundError):
        adapter.transcribe(Path("non_existent_audio.wav"))

