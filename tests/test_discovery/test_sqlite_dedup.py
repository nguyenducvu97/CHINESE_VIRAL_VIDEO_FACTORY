"""Tests for Persistent SQLite Catalog and Deduplication Logic (Phase 2, Requirement D)."""

import os
from pathlib import Path
import tempfile
import pytest

from src.core.models import AuthorInfo, InteractionMetrics, StandardVideoItem
from src.discovery.adapters.bilibili_adapter import BilibiliDiscoveryAdapter
from src.discovery.db import DownloadStatus, VideoCatalogDB
from src.discovery.service import DiscoveryService


def _create_sample_item(bvid: str, title: str = "Sample Video") -> StandardVideoItem:
    return StandardVideoItem(
        dedup_key=f"bilibili:{bvid}",
        source_platform="bilibili",
        source_item_id=bvid,
        canonical_url=f"https://www.bilibili.com/video/{bvid}",
        title=title,
        author=AuthorInfo(id="123", name="Creator"),
        metrics=InteractionMetrics(views=100000, likes=5000),
    )


def test_sqlite_catalog_upsert_and_unique_constraint(tmp_path):
    """Verify unique constraint on (source_platform, source_item_id) and dedup_key."""
    db_file = tmp_path / "test_catalog.db"
    db = VideoCatalogDB(db_path=db_file)

    item1 = _create_sample_item("BV1001", "Video 1")
    is_new = db.upsert_discovered_item(item1)
    assert is_new is True

    # Re-inserting the same item should update without duplicating
    item1_updated = _create_sample_item("BV1001", "Video 1 (Updated Title)")
    is_new2 = db.upsert_discovered_item(item1_updated)
    assert is_new2 is False

    row = db.get_by_dedup_key("bilibili:BV1001")
    assert row is not None
    assert row["original_title"] == "Video 1 (Updated Title)"


def test_two_different_videos_same_title_handled_separately(tmp_path):
    """Verify requirement AT-09: two different videos with the same title are handled separately."""
    db_file = tmp_path / "test_catalog.db"
    db = VideoCatalogDB(db_path=db_file)

    item1 = _create_sample_item("BV1001", "Same Title")
    item2 = _create_sample_item("BV1002", "Same Title")

    assert db.upsert_discovered_item(item1) is True
    assert db.upsert_discovered_item(item2) is True

    row1 = db.get_by_dedup_key("bilibili:BV1001")
    row2 = db.get_by_dedup_key("bilibili:BV1002")

    assert row1 is not None and row2 is not None
    assert row1["source_item_id"] == "BV1001"
    assert row2["source_item_id"] == "BV1002"
    assert row1["id"] != row2["id"]


def test_exclusion_of_downloaded_videos_with_disk_verification(tmp_path):
    """Verify requirements D2, D3, AT-06: downloaded videos are excluded from search results."""
    db_file = tmp_path / "test_catalog.db"
    db = VideoCatalogDB(db_path=db_file)

    item = _create_sample_item("BV1003", "Downloaded Viral Video")
    db.upsert_discovered_item(item)

    # Create dummy video file on disk
    fake_video = tmp_path / "BV1003.mp4"
    fake_video.write_bytes(b"\x00\x00\x00 ftypisom" + b"1" * 1000)

    # Record download success
    db.record_download_success("bilibili:BV1003", str(fake_video), fake_video.stat().st_size)

    # When searched, item MUST be excluded from visible results!
    visible, excluded = db.filter_search_results([item])
    assert len(visible) == 0, "Downloaded video with valid file on disk must be excluded from search"
    assert len(excluded) == 1
    assert excluded[0].dedup_key == "bilibili:BV1003"


def test_missing_disk_file_detection_allows_redownload(tmp_path):
    """Verify requirement D3: if downloaded file is deleted on disk, status becomes FILE_MISSING and allows re-download."""
    db_file = tmp_path / "test_catalog.db"
    db = VideoCatalogDB(db_path=db_file)

    item = _create_sample_item("BV1004", "Lost File Video")
    db.upsert_discovered_item(item)

    # Record download pointing to non-existent file path
    non_existent_file = tmp_path / "deleted_video.mp4"
    db.record_download_success("bilibili:BV1004", str(non_existent_file), 1024)

    # Filter search results should detect file missing, update status to FILE_MISSING, and return as visible!
    visible, excluded = db.filter_search_results([item])
    assert len(visible) == 1, "Missing file on disk must allow video to appear for re-download"
    assert len(excluded) == 0

    record = db.get_by_dedup_key("bilibili:BV1004")
    assert record["download_status"] == DownloadStatus.FILE_MISSING


def test_restart_persistence(tmp_path):
    """Verify requirement AT-07: restarting the application preserves catalog and download state."""
    db_file = tmp_path / "persistent_catalog.db"

    # Instance 1: add video and record download
    db1 = VideoCatalogDB(db_path=db_file)
    item = _create_sample_item("BV9999", "Persistent Video")
    db1.upsert_discovered_item(item)

    sample_file = tmp_path / "sample.mp4"
    sample_file.write_bytes(b"\x00\x00\x00 ftypisom" + b"2" * 500)
    db1.record_download_success("bilibili:BV9999", str(sample_file), sample_file.stat().st_size)

    # Simulate application restart by creating brand new instance 2
    db2 = VideoCatalogDB(db_path=db_file)
    record = db2.get_by_dedup_key("bilibili:BV9999")
    assert record is not None
    assert record["download_status"] == DownloadStatus.DOWNLOADED
    assert record["file_size"] == sample_file.stat().st_size

    # Verify exclusion still works after restart
    visible, excluded = db2.filter_search_results([item])
    assert len(visible) == 0
    assert len(excluded) == 1


def test_service_search_excludes_downloaded_items(tmp_path):
    """Verify DiscoveryService integrates SQLite catalog and excludes downloaded videos."""
    db_file = tmp_path / "service_catalog.db"
    service = DiscoveryService(db_path=db_file)
    adapter = BilibiliDiscoveryAdapter()
    service.register_adapter(adapter)

    # Run initial dry run search
    res1 = service.search_videos(keyword="短剧", dry_run=True)
    assert len(res1.items) > 0
    first_item = res1.items[0]

    # Mark first item as downloaded with valid disk file
    fake_file = tmp_path / f"{first_item.source_item_id}.mp4"
    fake_file.write_bytes(b"\x00\x00\x00 ftypisom" + b"video content")
    service.catalog_db.record_download_success(
        first_item.dedup_key, str(fake_file), fake_file.stat().st_size
    )

    # Re-run search: first_item MUST NOT appear in res2.items!
    # Note: create a fresh service or clear in-memory session to simulate a new search query
    fresh_service = DiscoveryService(db_path=db_file)
    fresh_service.register_adapter(adapter)

    res2 = fresh_service.search_videos(keyword="短剧", dry_run=True)
    visible_keys = [it.dedup_key for it in res2.items]
    assert first_item.dedup_key not in visible_keys, "Downloaded video must not appear in search results"
    adapter.close()


def test_delete_video_with_and_without_disk_files(tmp_path):
    """Verify delete_video removes catalog records and handles file deletion appropriately."""
    db_file = tmp_path / "test_delete_catalog.db"
    db = VideoCatalogDB(db_path=db_file)

    # 1. Test delete with file removal
    item1 = _create_sample_item("BV_DEL_1", "Video to delete with file")
    db.upsert_discovered_item(item1)
    file1 = tmp_path / "video1.mp4"
    file1.write_bytes(b"content1")
    srt1 = tmp_path / "video1_vietsub.srt"
    srt1.write_text("1\n00:00:01,000 --> 00:00:02,000\nSub\n", encoding="utf-8")
    db.record_download_success(item1.dedup_key, str(file1), 8)
    db.update_file_paths(item1.dedup_key, vietsub_srt_path=str(srt1))

    del_res = db.delete_video(item1.dedup_key, delete_files=True)
    assert del_res["deleted"] is True
    assert db.get_by_dedup_key(item1.dedup_key) is None
    assert not file1.exists()
    assert not srt1.exists()

    # 2. Test delete without file removal (keep file on disk)
    item2 = _create_sample_item("BV_DEL_2", "Video to delete without file")
    db.upsert_discovered_item(item2)
    file2 = tmp_path / "video2.mp4"
    file2.write_bytes(b"content2")
    db.record_download_success(item2.dedup_key, str(file2), 8)

    del_res2 = db.delete_video(item2.dedup_key, delete_files=False)
    assert del_res2["deleted"] is True
    assert db.get_by_dedup_key(item2.dedup_key) is None
    assert file2.exists()  # Kept on disk


def test_delete_videos_batch_and_clear_history(tmp_path):
    """Verify batch deletion and clear_all_history."""
    db_file = tmp_path / "test_batch_delete.db"
    db = VideoCatalogDB(db_path=db_file)

    item1 = _create_sample_item("BV_BATCH_1", "Batch 1")
    item2 = _create_sample_item("BV_BATCH_2", "Batch 2")
    item3 = _create_sample_item("BV_BATCH_3", "Batch 3")

    db.upsert_discovered_item(item1)
    db.upsert_discovered_item(item2)
    db.upsert_discovered_item(item3)

    # Batch delete item1 and item2
    batch_res = db.delete_videos_batch([item1.dedup_key, item2.dedup_key], delete_files=False)
    assert batch_res["deleted_count"] == 2
    assert db.get_by_dedup_key(item1.dedup_key) is None
    assert db.get_by_dedup_key(item2.dedup_key) is None
    assert db.get_by_dedup_key(item3.dedup_key) is not None

    # Clear all history
    clear_res = db.clear_all_history(delete_files=False)
    assert clear_res["cleared_count"] == 1
    assert db.get_by_dedup_key(item3.dedup_key) is None


