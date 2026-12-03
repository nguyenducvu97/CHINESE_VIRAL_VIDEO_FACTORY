"""Tests for hot/series search filtering and excluding Vietsubbed videos."""

from pathlib import Path

from src.core.models import AuthorInfo, InteractionMetrics, StandardVideoItem
from src.discovery.adapters.bilibili_adapter import BilibiliDiscoveryAdapter
from src.discovery.db import DownloadStatus, ProcessStatus, VideoCatalogDB


def _make_item(bvid: str, title: str, views: int = 50000) -> StandardVideoItem:
    return StandardVideoItem(
        dedup_key=f"bilibili:{bvid}",
        source_platform="bilibili",
        source_item_id=bvid,
        canonical_url=f"https://www.bilibili.com/video/{bvid}",
        title=title,
        author=AuthorInfo(id="12345", name="Tester"),
        metrics=InteractionMetrics(views=views, likes=1200, comments=150),
    )


def test_filter_search_results_excludes_completed_vietsub_even_if_original_missing(tmp_path: Path):
    db = VideoCatalogDB(db_path=tmp_path / "catalog.db")
    item_subbed = _make_item("BV1SUBBED01", "两只狗 半斤八两 第1集")
    item_fresh = _make_item("BV1FRESH002", "搞笑短剧全集")

    # Save item_subbed as downloaded (missing file) BUT process_status COMPLETED
    db.upsert_discovered_item(item_subbed)
    db.record_download_success(item_subbed.dedup_key, str(tmp_path / "deleted_original.mp4"), 1024)
    srt_file = tmp_path / "subbed.srt"
    srt_file.write_text("1\n00:00:00,000 --> 00:00:02,000\nXin chao\n", encoding="utf-8")
    db.record_processing_completed(
        item_subbed.dedup_key,
        srt_path=str(srt_file),
        dubbed_video_path=str(tmp_path / "vietsub.mp4"),
    )

    visible, excluded = db.filter_search_results([item_subbed, item_fresh])
    assert [v.dedup_key for v in visible] == ["bilibili:BV1FRESH002"]
    assert [e.dedup_key for e in excluded] == ["bilibili:BV1SUBBED01"]


def test_bilibili_adapter_trending_and_series_dry_run():
    adapter = BilibiliDiscoveryAdapter()
    trending = adapter.search(keyword="热门", category="trending", order="scores", dry_run=True)
    assert len(trending) > 0

    series = adapter.search(keyword="两只狗", category="series", order="click", dry_run=True)
    assert isinstance(series, list)


def test_discovery_service_filters_videos_over_max_duration(tmp_path: Path):
    from src.discovery.service import DiscoveryService

    service = DiscoveryService(db_path=tmp_path / "dur.db")
    adapter = BilibiliDiscoveryAdapter()
    service.register_adapter(adapter)

    # Fixtures have durations: 482s (~8m), 185s (~3m), 320s (~5.3m)
    res_5m = service.search_videos(keyword="短剧", dry_run=True, max_duration_minutes=5)
    assert all((it.duration_seconds or 0) <= 300 for it in res_5m.items)
    assert len(res_5m.items) == 1  # only 185s fits <= 5 min

    res_30m = service.search_videos(keyword="短剧", dry_run=True, max_duration_minutes=30)
    assert len(res_30m.items) == 3
