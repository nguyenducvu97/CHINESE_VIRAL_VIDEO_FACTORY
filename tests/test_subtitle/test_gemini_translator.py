"""Unit tests for GeminiTranslationAdapter and settings persistence."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.subtitle.adapters.gemini_translator import (
    GeminiTranslationAdapter,
    load_gemini_settings,
    save_gemini_settings,
)
from src.subtitle.models import TranscriptSegment


def test_gemini_settings_save_and_load(tmp_path: Path):
    settings_file = tmp_path / "settings.json"
    saved = save_gemini_settings(
        api_key="AIzaTestKey1234567890",
        model="gemini-2.5-pro",
        optimize_for_tts=False,
        settings_path=settings_file,
    )
    assert saved["gemini_api_key"] == "AIzaTestKey1234567890"
    assert saved["gemini_model"] == "gemini-2.5-pro"
    assert saved["gemini_optimize_for_tts"] is False

    loaded = load_gemini_settings(settings_file)
    assert loaded == saved


def test_gemini_translator_fallback_when_no_key(tmp_path: Path):
    settings_file = tmp_path / "empty_settings.json"
    adapter = GeminiTranslationAdapter(api_key="", settings_path=settings_file)
    adapter._fallback = MagicMock()
    adapter._fallback.translate_segments.return_value = []

    segs = [TranscriptSegment(index=1, start_ms=0, end_ms=2000, text_zh="你好")]
    adapter.translate_segments(segs)
    adapter._fallback.translate_segments.assert_called_once_with(segs)


def test_gemini_translator_contextual_batch_and_zero_drop(tmp_path: Path):
    settings_file = tmp_path / "settings.json"
    adapter = GeminiTranslationAdapter(api_key="AIzaFakeKey", settings_path=settings_file)

    # Mock fallback for missing line #1
    adapter._fallback = MagicMock()
    from src.subtitle.models import SubtitleSegment

    adapter._fallback.translate_segments.return_value = [
        SubtitleSegment(
            index=2,
            start_ms=2000,
            end_ms=4000,
            text_zh="你这不科学",
            text_vi="Mẹ làm thế không khoa học chút nào",
        )
    ]

    mock_response = MagicMock()
    mock_response.status_code = 200
    # Deliberately omit id=1 to verify zero-drop fallback fills it
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                [
                                    {"id": 0, "vi": "Mẹ ơi, rốt cuộc mẹ muốn làm trò gì thế!"},
                                    {"id": 2, "vi": "Cái này là chuyên gia nói đấy nhé."},
                                ],
                                ensure_ascii=False,
                            )
                        }
                    ]
                }
            }
        ]
    }

    segs = [
        TranscriptSegment(index=1, start_ms=0, end_ms=2000, text_zh="老妈，你到底想闹哪样啊！"),
        TranscriptSegment(index=2, start_ms=2000, end_ms=4000, text_zh="你这不科学"),
        TranscriptSegment(index=3, start_ms=4000, end_ms=6000, text_zh="这可是专家说的"),
    ]

    with patch("src.subtitle.adapters.gemini_translator.requests.post", return_value=mock_response):
        result = adapter.translate_segments(segs)

    assert len(result) == 3
    assert result[0].text_vi == "Mẹ ơi, rốt cuộc mẹ muốn làm trò gì thế!"
    assert result[1].text_vi == "Mẹ làm thế không khoa học chút nào"
    assert result[2].text_vi == "Cái này là chuyên gia nói đấy nhé."
    adapter._fallback.translate_segments.assert_called_once()


def test_gemini_translate_titles_batch(tmp_path: Path):
    settings_file = tmp_path / "settings.json"
    adapter = GeminiTranslationAdapter(api_key="AIzaFakeKey", settings_path=settings_file)

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                [{"id": 0, "vi": "Cú lật kèo cực gắt của anh chàng shipper"}],
                                ensure_ascii=False,
                            )
                        }
                    ]
                }
            }
        ]
    }

    with patch("src.subtitle.adapters.gemini_translator.requests.post", return_value=mock_response):
        titles = adapter.translate_titles_batch(["外卖小哥的神反转"])

    assert titles == ["Cú lật kèo cực gắt của anh chàng shipper"]
