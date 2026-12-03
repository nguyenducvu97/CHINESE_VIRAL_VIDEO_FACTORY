"""Unit tests for BatchDubbingManager."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest

from src.core.models import AuthorInfo, InteractionMetrics, StandardVideoItem
from src.discovery.db import DownloadStatus, ProcessStatus, VideoCatalogDB
from src.dubbing.batch_processor import BatchDubbingManager, SUPPORTED_VOICES
from src.subtitle.models import TranscriptSegment


@pytest.fixture
def test_db(tmp_path):
    db_file = tmp_path / "test_catalog.db"
    return VideoCatalogDB(db_path=db_file)


def test_supported_voices():
    assert len(SUPPORTED_VOICES) >= 2
    voice_ids = [v["id"] for v in SUPPORTED_VOICES]
    assert "vi-VN-HoaiMyNeural" in voice_ids
    assert "vi-VN-NamMinhNeural" in voice_ids


def test_enqueue_and_process_mocked(tmp_path, test_db):
    video_file = tmp_path / "sample_video.mp4"
    video_file.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00" + b"A" * 1024)

    # Insert video in DB as DOWNLOADED
    item = StandardVideoItem(
        id="item-1",
        source_platform="bilibili",
        source_item_id="BV123456",
        dedup_key="bilibili:BV123456",
        title="Test Video Title",
        canonical_url="https://www.bilibili.com/video/BV123456",
        author=AuthorInfo(id="author-1", name="Creator 1"),
        metrics=InteractionMetrics(views=1000),
    )
    test_db.upsert_discovered_item(item)
    test_db.record_download_success("bilibili:BV123456", str(video_file), video_file.stat().st_size)

    # Mock adapters
    mock_asr = MagicMock()
    mock_asr.model_name = "mock-whisper"
    mock_asr.transcribe.return_value = [
        TranscriptSegment(index=1, start_ms=0, end_ms=2000, text_zh="大家好"),
    ]

    mock_trans = MagicMock()
    mock_trans.model_name = "mock-trans"
    from src.subtitle.models import SubtitleSegment
    mock_trans.translate_segments.return_value = [
        SubtitleSegment(index=1, start_ms=0, end_ms=2000, text_zh="大家好", text_vi="Xin chào mọi người"),
    ]

    mock_tts = MagicMock()
    mock_tts.synthesize.return_value = tmp_path / "mock_tts.wav"

    manager = BatchDubbingManager(
        catalog_db=test_db,
        asr_adapter=mock_asr,
        translation_adapter=mock_trans,
        tts_adapter=mock_tts,
        output_dir=tmp_path / "dubbed_out",
        max_workers=1,
    )

    # Mock demuxer and render_worker
    manager.demuxer.extract_audio = MagicMock(return_value=tmp_path / "mock_audio.wav")
    (tmp_path / "mock_audio.wav").write_bytes(b"RIFF" + b"0" * 100)

    # Mock DubbingService
    with patch("src.dubbing.service.DubbingService.dub_video") as mock_dub:
        mock_dub.return_value = SimpleNamespace(
            mixed_audio_path=str(tmp_path / "mock_audio.wav")
        )
        with patch.object(manager.render_worker, "render_dubbed_vietsub") as mock_render:
            mock_render.return_value = SimpleNamespace(
                output_video_path=str(tmp_path / "dubbed_out" / "sample_video_dubbed_vietsub.mp4")
            )

            # Enqueue video
            process_item = manager.enqueue_video(
                dedup_key="bilibili:BV123456",
                voice_id="vi-VN-HoaiMyNeural",
                hardsub=True,
            )

            assert process_item.dedup_key == "bilibili:BV123456"

            # Wait for thread pool to finish
            manager._executor.shutdown(wait=True)

            status = manager.get_status("bilibili:BV123456")
            assert status.status == ProcessStatus.COMPLETED
            assert status.progress == 100
            assert status.step == "done"

            # Check DB was updated
            rec = test_db.get_by_dedup_key("bilibili:BV123456")
            assert rec["process_status"] == ProcessStatus.COMPLETED
            assert rec["process_progress"] == 100
            assert rec["vietsub_srt_path"] is not None
            assert rec["dubbed_video_path"] is not None


def test_enqueue_and_process_vietsub_only(tmp_path, test_db):
    video_file = tmp_path / "sample_vietsub_only.mp4"
    video_file.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00" + b"A" * 1024)

    item = StandardVideoItem(
        id="item-2",
        source_platform="bilibili",
        source_item_id="BV222222",
        dedup_key="bilibili:BV222222",
        title="Test Vietsub Only",
        canonical_url="https://www.bilibili.com/video/BV222222",
        author=AuthorInfo(id="author-2", name="Creator 2"),
        metrics=InteractionMetrics(views=500),
    )
    test_db.upsert_discovered_item(item)
    test_db.record_download_success("bilibili:BV222222", str(video_file), video_file.stat().st_size)

    mock_asr = MagicMock()
    mock_asr.model_name = "mock-whisper"
    mock_asr.transcribe.return_value = [
        TranscriptSegment(index=1, start_ms=0, end_ms=2000, text_zh="测试"),
    ]

    mock_trans = MagicMock()
    mock_trans.model_name = "mock-trans"
    from src.subtitle.models import SubtitleSegment
    mock_trans.translate_segments.return_value = [
        SubtitleSegment(index=1, start_ms=0, end_ms=2000, text_zh="测试", text_vi="Kiểm tra"),
    ]

    manager = BatchDubbingManager(
        catalog_db=test_db,
        asr_adapter=mock_asr,
        translation_adapter=mock_trans,
        output_dir=tmp_path / "dubbed_out",
        max_workers=1,
    )

    manager.demuxer.extract_audio = MagicMock(return_value=tmp_path / "mock_audio2.wav")
    (tmp_path / "mock_audio2.wav").write_bytes(b"RIFF" + b"0" * 100)

    with patch.object(manager.render_worker, "render_vietsub") as mock_render:
        mock_render.return_value = SimpleNamespace(
            output_video_path=str(tmp_path / "dubbed_out" / "VIETSUB_sample_vietsub_only.mp4")
        )

        with patch("src.dubbing.service.DubbingService.dub_video") as mock_dub:
            process_item = manager.enqueue_video(
                dedup_key="bilibili:BV222222",
                dub_mode="vietsub_only",
                hardsub=True,
            )

            assert process_item.dub_mode == "vietsub_only"
            manager._executor.shutdown(wait=True)

            # In vietsub_only mode, dub_video MUST NOT be called!
            mock_dub.assert_not_called()
            mock_render.assert_called_once()

            status = manager.get_status("bilibili:BV222222")
            assert status.status == ProcessStatus.COMPLETED
            assert status.progress == 100


def test_enqueue_and_process_dub_only(tmp_path, test_db):
    video_file = tmp_path / "sample_dub_only.mp4"
    video_file.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00" + b"A" * 1024)

    item = StandardVideoItem(
        id="item-3",
        source_platform="bilibili",
        source_item_id="BV333333",
        dedup_key="bilibili:BV333333",
        title="Test Dub Only",
        canonical_url="https://www.bilibili.com/video/BV333333",
        author=AuthorInfo(id="author-3", name="Creator 3"),
        metrics=InteractionMetrics(views=600),
    )
    test_db.upsert_discovered_item(item)
    test_db.record_download_success("bilibili:BV333333", str(video_file), video_file.stat().st_size)

    mock_asr = MagicMock()
    mock_asr.model_name = "mock-whisper"
    mock_asr.transcribe.return_value = [
        TranscriptSegment(index=1, start_ms=0, end_ms=2000, text_zh="配音"),
    ]

    mock_trans = MagicMock()
    mock_trans.model_name = "mock-trans"
    from src.subtitle.models import SubtitleSegment
    mock_trans.translate_segments.return_value = [
        SubtitleSegment(index=1, start_ms=0, end_ms=2000, text_zh="配音", text_vi="Lồng tiếng"),
    ]

    manager = BatchDubbingManager(
        catalog_db=test_db,
        asr_adapter=mock_asr,
        translation_adapter=mock_trans,
        output_dir=tmp_path / "dubbed_out",
        max_workers=1,
    )

    manager.demuxer.extract_audio = MagicMock(return_value=tmp_path / "mock_audio3.wav")
    (tmp_path / "mock_audio3.wav").write_bytes(b"RIFF" + b"0" * 100)

    with patch("src.dubbing.service.DubbingService.dub_video") as mock_dub:
        mock_dub.return_value = SimpleNamespace(
            mixed_audio_path=str(tmp_path / "mock_audio3.wav")
        )
        with patch.object(manager.render_worker, "render_dubbed_vietsub") as mock_render:
            mock_render.return_value = SimpleNamespace(
                output_video_path=str(tmp_path / "dubbed_out" / "DUBBED_sample_dub_only.mp4")
            )

            process_item = manager.enqueue_video(
                dedup_key="bilibili:BV333333",
                dub_mode="dub_only",
            )

            assert process_item.dub_mode == "dub_only"
            manager._executor.shutdown(wait=True)

            mock_dub.assert_called_once()
            # Must be called with srt_path=None and hardsub=False
            mock_render.assert_called_once()
            _, kwargs = mock_render.call_args
            assert kwargs.get("srt_path") is None
            assert kwargs.get("hardsub") is False

            status = manager.get_status("bilibili:BV333333")
            assert status.status == ProcessStatus.COMPLETED
            assert status.progress == 100
