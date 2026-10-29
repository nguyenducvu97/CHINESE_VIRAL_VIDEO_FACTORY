"""Unit tests for GoogleTranslateAdapter."""

from unittest.mock import MagicMock, patch
import pytest

from src.subtitle.adapters.google_translate_adapter import GoogleTranslateAdapter
from src.subtitle.models import TranscriptSegment


def test_google_translate_single_text_mocked():
    adapter = GoogleTranslateAdapter()
    fake_response = MagicMock()
    fake_response.status_code = 200
    fake_response.json.return_value = [[["Xin chào mọi người", "大家好", None, None]]]

    with patch("requests.get", return_value=fake_response):
        vi_text = adapter.translate_single_text("大家好")
        assert "Xin chào mọi người" in vi_text


def test_google_translate_fallback_on_network_error():
    adapter = GoogleTranslateAdapter()
    with patch("requests.get", side_effect=Exception("Connection refused")):
        # Should fallback to glossary
        vi_text = adapter.translate_single_text("今天终于做出来了")
        assert "Hôm nay" in vi_text or "cuối cùng" in vi_text or "chế tạo" in vi_text


def test_google_translate_segments():
    adapter = GoogleTranslateAdapter()
    fake_response = MagicMock()
    fake_response.status_code = 200
    fake_response.json.return_value = [[["Thử nghiệm thành công", "测试成功", None, None]]]

    segments = [
        TranscriptSegment(index=1, start_ms=0, end_ms=2000, text_zh="测试成功"),
    ]

    with patch("requests.get", return_value=fake_response):
        sub_segments = adapter.translate_segments(segments)
        assert len(sub_segments) == 1
        assert sub_segments[0].index == 1
        assert sub_segments[0].start_ms == 0
        assert sub_segments[0].end_ms == 2000
        assert sub_segments[0].text_zh == "测试成功"
        assert sub_segments[0].text_vi == "Thử nghiệm thành công"

