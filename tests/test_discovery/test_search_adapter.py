"""Unit and Integration Tests for Search and Stream URL Adapter capabilities."""

import pytest
from src.core.exceptions import DiscoveryError, SourceBlockedError
from src.core.models import StandardVideoItem
from src.discovery.adapters.bilibili_adapter import (
    BilibiliDiscoveryAdapter,
    _clean_html,
    _normalize_url,
    _parse_duration,
)
from src.discovery.service import DiscoveryService


def test_helper_functions():
    """Verify HTML cleaning, duration parsing, and URL normalization."""
    # HTML stripping
    assert _clean_html('<em class="keyword">短剧</em>爆笑') == "短剧爆笑"
    assert _clean_html("Normal Title") == "Normal Title"
    assert _clean_html(None) == ""

    # URL normalization
    assert _normalize_url("//i0.hdslb.com/bfs/sample.jpg") == "https://i0.hdslb.com/bfs/sample.jpg"
    assert _normalize_url("https://i0.hdslb.com/bfs/sample.jpg") == "https://i0.hdslb.com/bfs/sample.jpg"
    assert _normalize_url(None) is None

    # Duration parsing
    assert _parse_duration("1:15") == 75.0
    assert _parse_duration("10:00") == 600.0
    assert _parse_duration("1:01:05") == 3665.0
    assert _parse_duration(120) == 120.0
    assert _parse_duration(None) is None


def test_bilibili_search_dry_run():
    """Test search functionality in offline dry-run mode."""
    adapter = BilibiliDiscoveryAdapter()
    items = adapter.search(keyword="滑板", page=1, page_size=10, dry_run=True)
    assert len(items) >= 1
    assert any("滑板" in item.title for item in items)
    sample = items[0]
    assert isinstance(sample, StandardVideoItem)
    assert sample.source_platform == "bilibili"
    assert sample.source_item_id.startswith("BV")
    adapter.close()


def test_bilibili_search_pagination_dry_run():
    """Test pagination behavior in search."""
    adapter = BilibiliDiscoveryAdapter()
    page1 = adapter.search(keyword="短剧", page=1, page_size=1, dry_run=True)
    page2 = adapter.search(keyword="短剧", page=2, page_size=1, dry_run=True)
    assert len(page1) == 1
    assert len(page2) == 1
    assert page1[0].source_item_id != page2[0].source_item_id
    adapter.close()


def test_bilibili_get_stream_url_dry_run():
    """Test stream URL resolution in dry-run mode."""
    adapter = BilibiliDiscoveryAdapter()
    stream_info = adapter.get_stream_url("BV1KiJk67EQ9", dry_run=True)
    assert stream_info is not None
    assert "download_url" in stream_info
    assert stream_info["format"] == "mp4"
    assert stream_info["size_bytes"] > 0
    assert "Referer" in stream_info["headers"]
    adapter.close()


def test_discovery_service_search_delegation():
    """Test DiscoveryService coordinating search across adapters."""
    service = DiscoveryService()
    adapter = BilibiliDiscoveryAdapter()
    service.register_adapter(adapter)

    res = service.search_videos(keyword="代码", category="comedy", dry_run=True)
    assert res.total_fetched > 0
    assert res.new_unique_added > 0
    assert len(res.items) > 0

    # Test stream resolution via service
    stream_info = service.get_stream_url("bilibili", "BV1KiJk67EQ9", dry_run=True)
    assert stream_info is not None
    assert stream_info["format"] == "mp4"
    adapter.close()


@pytest.mark.integration
def test_bilibili_search_live():
    """Integration test against live Bilibili public search endpoint."""
    adapter = BilibiliDiscoveryAdapter(rate_limit=0.5, burst_capacity=1.0, timeout_seconds=15.0)
    try:
        results = adapter.search(keyword="短剧", category="short_film", order="click", page=1, page_size=5, dry_run=False)
        assert len(results) > 0, "Expected at least 1 search result from live Bilibili endpoint"

        first = results[0]
        assert isinstance(first, StandardVideoItem)
        assert first.source_platform == "bilibili"
        assert first.source_item_id.startswith("BV")
        assert len(first.title) > 0
        assert "<em" not in first.title, "HTML tags must be stripped from title"
        assert first.metrics.views is not None and first.metrics.views > 0
        print(f"\n[LIVE SEARCH VERIFIED] Found: {first.title.encode('ascii', 'replace').decode('ascii')} with {first.metrics.views} views")
    except SourceBlockedError as e:
        print(f"\n[LIVE TEST NOTICE] Anti-bot safeguard encountered: {e}")
        assert "-352" in str(e) or "412" in str(e)
    finally:
        adapter.close()


@pytest.mark.integration
def test_bilibili_stream_url_live():
    """Integration test resolving real stream URL for a known public video."""
    adapter = BilibiliDiscoveryAdapter(rate_limit=0.5, burst_capacity=1.0, timeout_seconds=15.0)
    try:
        # First discover a trending video to get an active bvid
        trending = adapter.fetch_trending(page=1, page_size=1, dry_run=False)
        if trending:
            target_bvid = trending[0].source_item_id
            stream_info = adapter.get_stream_url(target_bvid, dry_run=False)
            assert stream_info is not None
            assert stream_info["format"] == "mp4"
            assert stream_info["download_url"].startswith("http")
            assert stream_info["size_bytes"] is not None and stream_info["size_bytes"] > 0
            print(f"\n[LIVE STREAM URL VERIFIED] Resolved stream for {target_bvid}: format={stream_info['format']}, size={stream_info['size_bytes']} bytes")
    except SourceBlockedError as e:
        print(f"\n[LIVE TEST NOTICE] Anti-bot safeguard encountered: {e}")
        assert "-352" in str(e) or "412" in str(e)
    finally:
        adapter.close()
