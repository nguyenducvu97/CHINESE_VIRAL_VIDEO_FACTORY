"""Tests for Downloader Queue Manager, Streaming, and File Validation (Phase 3)."""

from pathlib import Path
import time
import pytest

from src.core.models import AuthorInfo, InteractionMetrics, StandardVideoItem
from src.discovery.db import DownloadStatus, VideoCatalogDB
from src.downloader.queue_manager import (
    DownloadQueueManager,
    VideoFileValidator,
    sanitize_filename,
)


def test_sanitize_filename():
    """Verify filename sanitization across special characters."""
    raw = '【短剧】穿越古代当代码御医: "Bug治病"? /\\:*?|<>'
    clean = sanitize_filename(raw)
    assert "/" not in clean
    assert "\\" not in clean
    assert ":" not in clean
    assert "*" not in clean
    assert "?" not in clean
    assert '"' not in clean
    assert "<" not in clean
    assert ">" not in clean
    assert "|" not in clean
    assert "短剧" in clean


def test_video_file_validator_valid_mp4(tmp_path):
    """Test validator accepts valid MP4 file."""
    mp4_file = tmp_path / "valid.mp4"
    mp4_file.write_bytes(b"\x00\x00\x00 ftypisom" + b"0" * 2000)

    is_valid, msg = VideoFileValidator.inspect_file(mp4_file)
    assert is_valid is True
    assert "passed" in msg.lower()


def test_video_file_validator_rejects_html_error_page(tmp_path):
    """Test validator rejects HTML error page saved as video file."""
    fake_video = tmp_path / "error.mp4"
    fake_video.write_text("<!DOCTYPE html><html><body>403 Forbidden Access Denied</body></html>")

    is_valid, msg = VideoFileValidator.inspect_file(fake_video)
    assert is_valid is False
    assert "HTML/JSON error page" in msg


def test_video_file_validator_rejects_zero_or_small_bytes(tmp_path):
    """Test validator rejects empty file."""
    empty_file = tmp_path / "empty.mp4"
    empty_file.write_bytes(b"")

    is_valid, msg = VideoFileValidator.inspect_file(empty_file)
    assert is_valid is False
    assert "too small" in msg.lower()


def test_download_queue_manager_execution(tmp_path):
    """Test end-to-end enqueue, download execution, and catalog status transition."""
    catalog_db = VideoCatalogDB(db_path=tmp_path / "catalog.db")
    queue_mgr = DownloadQueueManager(
        catalog_db=catalog_db,
        default_output_dir=tmp_path / "downloads",
        max_concurrent=2,
    )

    # Mock server stream using local file URL or mock function
    sample_mp4 = tmp_path / "server_stream.mp4"
    sample_content = b"\x00\x00\x00 ftypisom" + b"payload" * 500
    sample_mp4.write_bytes(sample_content)

    def mock_resolver():
        return {
            "download_url": sample_mp4.as_uri(),
            "size_bytes": len(sample_content),
            "format": "mp4",
            "headers": {},
        }

    # Pre-register video in catalog
    video_item = StandardVideoItem(
        dedup_key="bilibili:BVTEST01",
        source_platform="bilibili",
        source_item_id="BVTEST01",
        canonical_url="https://www.bilibili.com/video/BVTEST01",
        title="测试视频下载",
        author=AuthorInfo(id="1", name="Tester"),
        metrics=InteractionMetrics(views=5000, likes=200),
    )
    catalog_db.upsert_discovered_item(video_item)

    # Enqueue task
    task = queue_mgr.enqueue(
        dedup_key="bilibili:BVTEST01",
        title="测试视频下载",
        platform="bilibili",
        item_id="BVTEST01",
        stream_resolver=mock_resolver,
    )

    # Wait for completion (up to 5s)
    deadline = time.time() + 5.0
    while time.time() < deadline and task.status != DownloadStatus.DOWNLOADED:
        time.sleep(0.1)

    assert task.status == DownloadStatus.DOWNLOADED
    assert task.final_file_path is not None
    assert Path(task.final_file_path).exists()
    assert Path(task.final_file_path).stat().st_size == len(sample_content)

    # Verify catalog DB record
    record = catalog_db.get_by_dedup_key("bilibili:BVTEST01")
    assert record["download_status"] == DownloadStatus.DOWNLOADED
    assert record["downloaded_file_path"] == task.final_file_path

    queue_mgr.shutdown(wait=True)


def test_download_duplicate_enqueue_idempotency(tmp_path):
    """Verify requirement AT-10: two enqueue calls for same video do not spawn two concurrent downloads."""
    catalog_db = VideoCatalogDB(db_path=tmp_path / "catalog.db")
    queue_mgr = DownloadQueueManager(
        catalog_db=catalog_db,
        default_output_dir=tmp_path / "downloads",
        max_concurrent=1,
    )

    sample_mp4 = tmp_path / "stream.mp4"
    sample_content = b"\x00\x00\x00 ftypisom" + b"X" * 1024
    sample_mp4.write_bytes(sample_content)

    def slow_resolver():
        time.sleep(0.5)
        return {
            "download_url": sample_mp4.as_uri(),
            "size_bytes": len(sample_content),
            "format": "mp4",
        }

    task1 = queue_mgr.enqueue("bilibili:BVDUPE01", "Dupe Test", "bilibili", "BVDUPE01", slow_resolver)
    task2 = queue_mgr.enqueue("bilibili:BVDUPE01", "Dupe Test", "bilibili", "BVDUPE01", slow_resolver)

    assert task1 is task2, "Enqueuing same video must return identical active task instance"
    queue_mgr.shutdown(wait=True)


def test_download_failure_and_retry(tmp_path):
    """Verify requirement AT-08: failed download is recorded and can be retried."""
    catalog_db = VideoCatalogDB(db_path=tmp_path / "catalog.db")
    queue_mgr = DownloadQueueManager(
        catalog_db=catalog_db,
        default_output_dir=tmp_path / "downloads",
        max_concurrent=1,
    )

    should_fail = True
    sample_mp4 = tmp_path / "stream_fixed.mp4"
    sample_content = b"\x00\x00\x00 ftypisom" + b"FIXED" * 500
    sample_mp4.write_bytes(sample_content)

    def flaky_resolver():
        if should_fail:
            raise ConnectionResetError("Simulated network drop")
        return {
            "download_url": sample_mp4.as_uri(),
            "size_bytes": len(sample_content),
            "format": "mp4",
        }

    task = queue_mgr.enqueue("bilibili:BVFAIL01", "Flaky Video", "bilibili", "BVFAIL01", flaky_resolver)

    # Wait for failure
    deadline = time.time() + 5.0
    while time.time() < deadline and task.status != DownloadStatus.FAILED:
        time.sleep(0.1)

    assert task.status == DownloadStatus.FAILED
    assert "Simulated network drop" in task.error_message
    rec = catalog_db.get_by_dedup_key("bilibili:BVFAIL01")
    assert rec["download_status"] == DownloadStatus.FAILED

    # Now fix condition and retry
    should_fail = False
    retried = queue_mgr.retry("bilibili:BVFAIL01")
    assert retried is True

    # Wait for completion
    deadline = time.time() + 5.0
    while time.time() < deadline and task.status != DownloadStatus.DOWNLOADED:
        time.sleep(0.1)

    assert task.status == DownloadStatus.DOWNLOADED
    assert Path(task.final_file_path).exists()
    rec2 = catalog_db.get_by_dedup_key("bilibili:BVFAIL01")
    assert rec2["download_status"] == DownloadStatus.DOWNLOADED

    queue_mgr.shutdown(wait=True)

