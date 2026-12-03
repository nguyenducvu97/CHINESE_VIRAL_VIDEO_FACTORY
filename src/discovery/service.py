"""Discovery Service coordinating adapters, SQLite catalog, and deduplication."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.core.models import StandardVideoItem
from src.discovery.base_adapter import BaseDiscoveryAdapter
from src.discovery.db import VideoCatalogDB
from src.discovery.dedup import DeduplicationStore

logger = logging.getLogger(__name__)


@dataclass
class DiscoveryRunResult:
    """Audit summary for a discovery execution run."""
    run_timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    platform: str = "all"
    total_fetched: int = 0
    new_unique_added: int = 0
    duplicates_filtered: int = 0
    errors: List[str] = field(default_factory=list)
    items: List[StandardVideoItem] = field(default_factory=list)


class DiscoveryService:
    """High-level service managing video discovery across multiple adapters."""

    def __init__(
        self,
        storage_path: Optional[Path] = None,
        db_path: Optional[Path] = None,
    ):
        self.store = DeduplicationStore(storage_path=storage_path)
        self.catalog_db = VideoCatalogDB(db_path=db_path)
        self.adapters: Dict[str, BaseDiscoveryAdapter] = {}

    def register_adapter(self, adapter: BaseDiscoveryAdapter) -> None:
        """Register a new source adapter."""
        self.adapters[adapter.platform_name] = adapter
        logger.info(f"Registered discovery adapter: {adapter.platform_name}")

    def discover_trending(
        self,
        platform_name: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
        dry_run: bool = False,
    ) -> DiscoveryRunResult:
        """Run video discovery across registered adapters with automatic deduplication.
        
        Args:
            platform_name: Specific platform to query, or None for all registered adapters.
            page: 1-indexed pagination.
            page_size: Maximum videos per page per adapter.
            dry_run: When True, uses verified fixtures without external API calls.
        """
        result = DiscoveryRunResult(platform=platform_name or "all")
        targets = (
            {platform_name: self.adapters[platform_name]}
            if platform_name and platform_name in self.adapters
            else self.adapters
        )

        all_fetched: List[StandardVideoItem] = []

        for name, adapter in targets.items():
            try:
                items = adapter.fetch_trending(page=page, page_size=page_size, dry_run=dry_run)
                all_fetched.extend(items)
                logger.info(f"Adapter '{name}' returned {len(items)} items")
            except Exception as e:
                err_msg = f"Adapter '{name}' failed: {e}"
                logger.error(err_msg)
                result.errors.append(err_msg)

        result.total_fetched = len(all_fetched)

        # Filter out downloaded items from SQLite catalog
        visible, excluded_downloaded = self.catalog_db.filter_search_results(all_fetched)

        # Deduplicate against existing session store
        unique, duplicates = self.store.filter_duplicates(visible)
        result.new_unique_added = len(unique)
        result.duplicates_filtered = len(excluded_downloaded) + len(duplicates)
        result.items = unique

        logger.info(
            f"Discovery complete. Fetched: {result.total_fetched}, "
            f"Visible Unique: {result.new_unique_added}, "
            f"Filtered: {result.duplicates_filtered}"
        )
        return result

    def search_videos(
        self,
        keyword: str,
        category: Optional[str] = None,
        order: str = "totalrank",
        platform_name: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
        dry_run: bool = False,
        max_duration_minutes: Optional[int] = None,
    ) -> DiscoveryRunResult:
        """Search videos across registered adapters with persistent deduplication.
        Excludes any video already marked as DOWNLOADED with verified file on disk.
        
        Args:
            keyword: Search query text.
            category: Optional category filter.
            order: Sort order ('totalrank', 'click', 'pubdate', 'scores').
            platform_name: Specific platform or None for all.
            page: 1-based page index.
            page_size: Max items per page.
            dry_run: When True, uses fixtures.
        """
        result = DiscoveryRunResult(platform=platform_name or "all")
        targets = (
            {platform_name: self.adapters[platform_name]}
            if platform_name and platform_name in self.adapters
            else self.adapters
        )

        all_fetched: List[StandardVideoItem] = []

        for name, adapter in targets.items():
            try:
                try:
                    items = adapter.search(
                        keyword=keyword,
                        category=category,
                        order=order,
                        page=page,
                        page_size=page_size,
                        dry_run=dry_run,
                        max_duration_minutes=max_duration_minutes,
                    )
                except TypeError:
                    items = adapter.search(
                        keyword=keyword,
                        category=category,
                        order=order,
                        page=page,
                        page_size=page_size,
                        dry_run=dry_run,
                    )
                if max_duration_minutes is not None and max_duration_minutes > 0:
                    max_sec = max_duration_minutes * 60
                    items = [
                        it for it in items
                        if it.duration_seconds is None or it.duration_seconds <= max_sec
                    ]
                all_fetched.extend(items)
                logger.info(f"Adapter '{name}' search returned {len(items)} items")
            except Exception as e:
                err_msg = f"Adapter '{name}' search failed: {e}"
                logger.error(err_msg)
                result.errors.append(err_msg)

        result.total_fetched = len(all_fetched)

        # Persistent exclusion of DOWNLOADED videos with file on disk
        visible, excluded_downloaded = self.catalog_db.filter_search_results(all_fetched)

        # Intra-query deduplication across sources
        seen: Set[str] = set()
        unique: List[StandardVideoItem] = []
        batch_dupes = 0
        for it in visible:
            if it.dedup_key in seen:
                batch_dupes += 1
            else:
                seen.add(it.dedup_key)
                unique.append(it)

        result.new_unique_added = len(unique)
        result.duplicates_filtered = len(excluded_downloaded) + batch_dupes
        result.items = unique
        return result

    def get_stream_url(
        self,
        platform_name: str,
        item_id: str,
        dry_run: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Resolve direct video stream URL from appropriate adapter."""
        adapter = self.adapters.get(platform_name.lower())
        if not adapter:
            raise ValueError(f"No adapter registered for platform: {platform_name}")
        return adapter.get_stream_url(item_id=item_id, dry_run=dry_run)

    def get_by_dedup_key(self, dedup_key: str) -> Optional[StandardVideoItem]:
        """Retrieve stored video by canonical dedup key."""
        return self.store.get(dedup_key)

    def list_all_stored(self) -> List[StandardVideoItem]:
        """List all unique videos currently in the store."""
        return self.store.get_all()
