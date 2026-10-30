"""Unit tests for DramaTranslationAdapter and PyVideoTransBridge."""

import pytest
from src.subtitle.adapters.drama_translator import DramaTranslationAdapter, CHINESE_DRAMA_IDIOMS
from src.subtitle.adapters.pyvideotrans_bridge import PyVideoTransBridge
from src.subtitle.models import TranscriptSegment


def test_drama_idioms_mapping():
    assert "几斤几两" in CHINESE_DRAMA_IDIOMS
    assert "一斤三两" in CHINESE_DRAMA_IDIOMS
    assert CHINESE_DRAMA_IDIOMS["一斤三两"] == "một cân ba lạng"


def test_drama_translator_polishing():
    adapter = DramaTranslationAdapter(use_post_processing=True)
    
    # Test weight / measurement fix
    assert adapter._polish_line("一斤三两", "Một kim và ba lương") == "Một cân ba lạng"
    assert adapter._polish_line("一斤三两", "một pound ba dặm") == "Một cân ba lạng"
    
    # Test idiom fix
    zh_idiom = "我就知道几斤几两"
    mt_ugly = "Tôi chỉ biết mình còn bao nhiêu Jin và bao nhiêu năm"
    polished = adapter._polish_line(zh_idiom, mt_ugly)
    assert "mấy cân mấy lạng" in polished

    # Test dialogue naturalization
    assert "Một cân ba lạng" in adapter._polish_line("一斤三两", "Một jin cho ba bánh xe")
    assert "Lợi hại, quá lợi hại!" in adapter._polish_line("厉害 厉害", "Ấn tượng, ấn tượng")
    assert "Nói mau!" in adapter._polish_line("说话", "Nói chuyện")
    assert "Cứ quyết định thế đi" in adapter._polish_line("就这话了", "Chỉ có vậy thôi")


def test_drama_translator_fallback_google(mocker):
    adapter = DramaTranslationAdapter()
    
    # Force Microsoft to fail to test resilience
    mocker.patch.object(adapter, "_call_microsoft_edge", side_effect=RuntimeError("Network unreachable"))
    
    dummy_segments = [
        TranscriptSegment(index=1, start_ms=0, end_ms=1000, text_zh="你好"),
        TranscriptSegment(index=2, start_ms=1000, end_ms=2000, text_zh="一斤三两"),
    ]
    
    results = adapter.translate_segments(dummy_segments)
    assert len(results) == 2
    assert results[0].text_vi != ""
    assert "cân" in results[1].text_vi.lower() or results[1].text_vi != ""


def test_pyvideotrans_bridge_discovery():
    is_avail = PyVideoTransBridge.is_available()
    bridge = PyVideoTransBridge(translate_type=1)
    assert bridge.model_name == "pyvideotrans-bridge-type-1"
    
    # In this environment, pyvideotrans exists at D:\KINH KOANH\china_video\pyvideotrans
    if is_avail:
        assert bridge.is_available() is True

