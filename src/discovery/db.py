"""Persistent SQLite Video Catalog and Deduplication Database.

Implements Requirements D1, D2, D3:
- Schema with UNIQUE constraints on (source_platform, source_item_id) and dedup_key.
- Exclusion of DOWNLOADED videos from default search results.
- Disk verification for missing/deleted files.
- Thread-safe persistent SQLite storage.
"""

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

from src.core.models import StandardVideoItem

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "cvvf_catalog.db"


class DownloadStatus:
    DISCOVERED = "DISCOVERED"
    QUEUED = "QUEUED"
    DOWNLOADING = "DOWNLOADING"
    DOWNLOADED = "DOWNLOADED"
    FAILED = "FAILED"
    FILE_MISSING = "FILE_MISSING"


class ProcessStatus:
    NOT_PROCESSED = "NOT_PROCESSED"
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class VideoCatalogDB:
    """Persistent SQLite database manager for video discovery, deduplication, and download history."""

    def __init__(self, db_path: Optional[Path] = None):
        if db_path is not None:
            self.db_path = str(db_path)
            if self.db_path != ":memory:":
                Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        else:
            self.db_path = str(DEFAULT_DB_PATH)
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.Lock()
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        """Initialize tables, indexes, and constraints."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS videos (
                        id TEXT PRIMARY KEY,
                        source_platform TEXT NOT NULL,
                        source_item_id TEXT NOT NULL,
                        dedup_key TEXT UNIQUE NOT NULL,
                        canonical_url TEXT,
                        original_title TEXT NOT NULL,
                        author_name TEXT,
                        thumbnail_url TEXT,
                        duration_seconds REAL,
                        views INTEGER,
                        likes INTEGER,
                        comments INTEGER,
                        published_at TEXT,
                        first_discovered_time TEXT NOT NULL,
                        download_status TEXT NOT NULL DEFAULT 'DISCOVERED',
                        downloaded_file_path TEXT,
                        download_completed_time TEXT,
                        file_size INTEGER,
                        error_details TEXT,
                        raw_metadata TEXT,
                        CONSTRAINT uq_platform_item UNIQUE (source_platform, source_item_id)
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_videos_dedup_key ON videos(dedup_key)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_videos_status ON videos(download_status)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_videos_platform_item ON videos(source_platform, source_item_id)"
                )
                
                # Migrations for subtitle & dubbing fields
                new_columns = [
                    ("vietsub_srt_path", "TEXT"),
                    ("dubbed_video_path", "TEXT"),
                    ("process_status", "TEXT DEFAULT 'NOT_PROCESSED'"),
                    ("process_step", "TEXT DEFAULT 'idle'"),
                    ("process_progress", "INTEGER DEFAULT 0"),
                    ("process_error", "TEXT"),
                    ("process_completed_time", "TEXT"),
                    ("translated_title", "TEXT"),
                ]
                for col_name, col_type in new_columns:
                    try:
                        conn.execute(f"ALTER TABLE videos ADD COLUMN {col_name} {col_type}")
                    except sqlite3.OperationalError:
                        pass  # column already exists
                        
                conn.commit()

    def upsert_discovered_item(
        self, item: StandardVideoItem, initial_status: str = DownloadStatus.DISCOVERED
    ) -> bool:
        """Insert a newly discovered video or update its metrics if already present.
        Preserves existing download_status and file path if already downloaded!
        
        Returns:
            True if newly inserted, False if record already existed.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        author_name = item.author.name if item.author else None
        thumb_url = item.media_urls.get("cover_url") if item.media_urls else None
        views = item.metrics.views if item.metrics else None
        likes = item.metrics.likes if item.metrics else None
        comments = item.metrics.comments if item.metrics else None
        raw_meta = json.dumps(item.raw_metadata, ensure_ascii=False) if item.raw_metadata else None

        with self._lock:
            with self._get_connection() as conn:
                # Check existing status
                cur = conn.execute(
                    "SELECT id, download_status FROM videos WHERE dedup_key = ?",
                    (item.dedup_key,),
                )
                existing = cur.fetchone()
                if existing:
                    # Update metrics and title without overwriting download status
                    conn.execute(
                        """
                        UPDATE videos SET
                            original_title = ?,
                            translated_title = COALESCE(?, translated_title),
                            author_name = ?,
                            thumbnail_url = COALESCE(?, thumbnail_url),
                            views = COALESCE(?, views),
                            likes = COALESCE(?, likes),
                            comments = COALESCE(?, comments)
                        WHERE dedup_key = ?
                        """,
                        (item.title, item.translated_title, author_name, thumb_url, views, likes, comments, item.dedup_key),
                    )
                    conn.commit()
                    return False

                # Insert new item
                conn.execute(
                    """
                    INSERT INTO videos (
                        id, source_platform, source_item_id, dedup_key,
                        canonical_url, original_title, translated_title, author_name, thumbnail_url,
                        duration_seconds, views, likes, comments, published_at,
                        first_discovered_time, download_status, raw_metadata
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.id or str(uuid.uuid4()),
                        item.source_platform.lower(),
                        item.source_item_id,
                        item.dedup_key,
                        item.canonical_url,
                        item.title,
                        item.translated_title,
                        author_name,
                        thumb_url,
                        item.duration_seconds,
                        views,
                        likes,
                        comments,
                        item.published_at,
                        now_iso,
                        initial_status,
                        raw_meta,
                    ),
                )
                conn.commit()
                return True

    def update_translated_title(self, dedup_key: str, translated_title: str) -> bool:
        """Update Vietnamese translated title for a video."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    "UPDATE videos SET translated_title = ? WHERE dedup_key = ?",
                    (translated_title, dedup_key),
                )
                conn.commit()
                return True

    def get_by_dedup_key(self, dedup_key: str) -> Optional[Dict[str, Any]]:
        """Retrieve video record by dedup key."""
        with self._lock:
            with self._get_connection() as conn:
                cur = conn.execute("SELECT * FROM videos WHERE dedup_key = ?", (dedup_key,))
                row = cur.fetchone()
                return dict(row) if row else None

    def record_download_queued(self, dedup_key: str) -> bool:
        """Mark video status as QUEUED."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    "UPDATE videos SET download_status = ? WHERE dedup_key = ?",
                    (DownloadStatus.QUEUED, dedup_key),
                )
                conn.commit()
                return True

    def record_download_start(self, dedup_key: str) -> bool:
        """Mark video status as DOWNLOADING."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    "UPDATE videos SET download_status = ? WHERE dedup_key = ?",
                    (DownloadStatus.DOWNLOADING, dedup_key),
                )
                conn.commit()
                return True

    def record_download_success(
        self, dedup_key: str, file_path: str, file_size: int
    ) -> bool:
        """Mark video status as DOWNLOADED with verified file path and size."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    UPDATE videos SET
                        download_status = ?,
                        downloaded_file_path = ?,
                        file_size = ?,
                        download_completed_time = ?,
                        error_details = NULL
                    WHERE dedup_key = ?
                    """,
                    (DownloadStatus.DOWNLOADED, file_path, file_size, now_iso, dedup_key),
                )
                conn.commit()
                return True

    def record_download_failure(self, dedup_key: str, error_details: str) -> bool:
        """Mark video status as FAILED with error message."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    UPDATE videos SET
                        download_status = ?,
                        error_details = ?
                    WHERE dedup_key = ?
                    """,
                    (DownloadStatus.FAILED, error_details, dedup_key),
                )
                conn.commit()
                return True

    def filter_search_results(
        self, items: List[StandardVideoItem]
    ) -> Tuple[List[StandardVideoItem], List[StandardVideoItem]]:
        """Filter out already DOWNLOADED or already VIETSUBBED/DUBBED videos.
        
        Implements Requirement D2 & D3 + Zero-repeat Vietsub rule:
        1. Check database download_status and dub_status.
        2. If dub_status is COMPLETED (or vietsub_srt_path / dubbed_video_path was completed):
           - Exclude item from search results permanently so subbed videos never reappear.
        3. If status is DOWNLOADED:
           - Check physical file existence on disk (path exists and size > 0).
           - If physical file exists: exclude item from search results.
           - If file is missing on disk: update status to FILE_MISSING, allowing re-download.
        4. Persist new items into database with DISCOVERED status.
        
        Returns:
            Tuple of (visible_search_items, excluded_items)
        """
        visible: List[StandardVideoItem] = []
        excluded: List[StandardVideoItem] = []

        with self._lock:
            with self._get_connection() as conn:
                for item in items:
                    cur = conn.execute(
                        """
                        SELECT download_status, downloaded_file_path,
                               process_status, dubbed_video_path, vietsub_srt_path
                        FROM videos WHERE dedup_key = ?
                        """,
                        (item.dedup_key,),
                    )
                    row = cur.fetchone()

                    if row:
                        status = row["download_status"]
                        fpath = row["downloaded_file_path"]
                        process_status = row["process_status"]
                        dubbed_path = row["dubbed_video_path"]
                        srt_path = row["vietsub_srt_path"]

                        # Exclude any video that has already been Vietsubbed / Dubbed
                        if (
                            process_status == ProcessStatus.COMPLETED
                            or (srt_path and os.path.exists(srt_path) and os.path.getsize(srt_path) > 0)
                            or (dubbed_path and os.path.exists(dubbed_path) and os.path.getsize(dubbed_path) > 0)
                        ):
                            excluded.append(item)
                            continue

                        if status == DownloadStatus.DOWNLOADED:
                            # Verify physical existence on disk
                            if fpath and os.path.exists(fpath) and os.path.getsize(fpath) > 0:
                                excluded.append(item)
                                continue
                            else:
                                # Physical file was deleted or lost! Update status to FILE_MISSING
                                conn.execute(
                                    "UPDATE videos SET download_status = ? WHERE dedup_key = ?",
                                    (DownloadStatus.FILE_MISSING, item.dedup_key),
                                )
                                conn.commit()
                                visible.append(item)
                                continue
                        elif status in (DownloadStatus.QUEUED, DownloadStatus.DOWNLOADING):
                            # Currently processing, allow display or track state
                            visible.append(item)
                            continue
                        else:
                            visible.append(item)
                    else:
                        # First time discovered
                        visible.append(item)

        # Upsert visible items into catalog
        for item in items:
            self.upsert_discovered_item(item)

        return visible, excluded

    def list_download_history(
        self, status: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Return history of downloaded, queued, or failed videos."""
        with self._lock:
            with self._get_connection() as conn:
                if status:
                    cur = conn.execute(
                        "SELECT * FROM videos WHERE download_status = ? ORDER BY download_completed_time DESC",
                        (status,),
                    )
                else:
                    cur = conn.execute(
                        """
                        SELECT * FROM videos
                        WHERE download_status IN ('DOWNLOADED', 'DOWNLOADING', 'QUEUED', 'FAILED', 'FILE_MISSING')
                        ORDER BY COALESCE(download_completed_time, first_discovered_time) DESC
                        """
                    )
                rows = cur.fetchall()
                results = []
                for row in rows:
                    d = dict(row)
                    # Add live file check
                    fpath = d.get("downloaded_file_path")
                    d["file_exists_on_disk"] = bool(fpath and os.path.exists(fpath) and os.path.getsize(fpath) > 0)
                    results.append(d)
                return results

    def verify_and_sync_disk_files(self) -> Dict[str, int]:
        """Scan all DOWNLOADED records and verify physical presence on disk.
        Updates missing records to FILE_MISSING.
        """
        synced_count = 0
        missing_count = 0

        with self._lock:
            with self._get_connection() as conn:
                cur = conn.execute(
                    "SELECT dedup_key, downloaded_file_path FROM videos WHERE download_status = ?",
                    (DownloadStatus.DOWNLOADED,),
                )
                rows = cur.fetchall()
                for row in rows:
                    fpath = row["downloaded_file_path"]
                    if not fpath or not os.path.exists(fpath) or os.path.getsize(fpath) == 0:
                        conn.execute(
                            "UPDATE videos SET download_status = ? WHERE dedup_key = ?",
                            (DownloadStatus.FILE_MISSING, row["dedup_key"]),
                        )
                        missing_count += 1
                    else:
                        synced_count += 1
                conn.commit()

        return {"verified_present": synced_count, "marked_missing": missing_count}

    def get_catalog_statistics(self) -> Dict[str, int]:
        """Return aggregated summary counts by status."""
        stats = {
            "total_discovered": 0,
            "downloaded": 0,
            "queued": 0,
            "downloading": 0,
            "failed": 0,
            "file_missing": 0,
        }
        with self._lock:
            with self._get_connection() as conn:
                cur = conn.execute(
                    "SELECT download_status, COUNT(*) as cnt FROM videos GROUP BY download_status"
                )
                rows = cur.fetchall()
                for row in rows:
                    st = row["download_status"]
                    cnt = row["cnt"]
                    stats["total_discovered"] += cnt
                    if st == DownloadStatus.DOWNLOADED:
                        stats["downloaded"] = cnt
                    elif st == DownloadStatus.QUEUED:
                        stats["queued"] = cnt
                    elif st == DownloadStatus.DOWNLOADING:
                        stats["downloading"] = cnt
                    elif st == DownloadStatus.FAILED:
                        stats["failed"] = cnt
                    elif st == DownloadStatus.FILE_MISSING:
                        stats["file_missing"] = cnt
        return stats

    def update_processing_status(
        self,
        dedup_key: str,
        status: str,
        step: str = "idle",
        progress: int = 0,
        error: Optional[str] = None,
    ) -> bool:
        """Update processing status, current pipeline step, progress percentage, and error."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    UPDATE videos SET
                        process_status = ?,
                        process_step = ?,
                        process_progress = ?,
                        process_error = ?
                    WHERE dedup_key = ?
                    """,
                    (status, step, progress, error, dedup_key),
                )
                conn.commit()
                return True

    def record_processing_completed(
        self,
        dedup_key: str,
        srt_path: str,
        dubbed_video_path: str,
    ) -> bool:
        """Mark video Vietsub + Dubbing processing as completed."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    UPDATE videos SET
                        process_status = ?,
                        process_step = 'done',
                        process_progress = 100,
                        vietsub_srt_path = ?,
                        dubbed_video_path = ?,
                        process_completed_time = ?,
                        process_error = NULL
                    WHERE dedup_key = ?
                    """,
                    (ProcessStatus.COMPLETED, srt_path, dubbed_video_path, now_iso, dedup_key),
                )
                conn.commit()
                return True

    def update_file_paths(
        self,
        dedup_key: str,
        downloaded_file_path: Optional[str] = None,
        dubbed_video_path: Optional[str] = None,
        vietsub_srt_path: Optional[str] = None,
    ) -> bool:
        """Update physical file paths for a video item."""
        with self._lock:
            with self._get_connection() as conn:
                updates = []
                params = []
                if downloaded_file_path is not None:
                    updates.append("downloaded_file_path = ?")
                    params.append(downloaded_file_path)
                if dubbed_video_path is not None:
                    updates.append("dubbed_video_path = ?")
                    params.append(dubbed_video_path)
                if vietsub_srt_path is not None:
                    updates.append("vietsub_srt_path = ?")
                    params.append(vietsub_srt_path)
                if not updates:
                    return False
                params.append(dedup_key)
                conn.execute(
                    f"UPDATE videos SET {', '.join(updates)} WHERE dedup_key = ?",
                    tuple(params),
                )
                conn.commit()
                return True

    def delete_video(self, dedup_key: str, delete_files: bool = True) -> Dict[str, Any]:
        """Delete a single video record from catalog DB and optionally delete its files on disk."""
        deleted_files: List[str] = []
        with self._lock:
            with self._get_connection() as conn:
                cur = conn.execute("SELECT * FROM videos WHERE dedup_key = ?", (dedup_key,))
                row = cur.fetchone()
                if not row:
                    return {"deleted": False, "dedup_key": dedup_key, "message": "Record not found"}

                rec = dict(row)
                if delete_files:
                    for field in ("downloaded_file_path", "dubbed_video_path", "vietsub_srt_path"):
                        fpath = rec.get(field)
                        if fpath and os.path.exists(fpath):
                            try:
                                os.remove(fpath)
                                deleted_files.append(fpath)
                                logger.info(f"Deleted file on disk: {fpath}")
                            except Exception as e:
                                logger.warning(f"Could not delete file {fpath}: {e}")

                conn.execute("DELETE FROM videos WHERE dedup_key = ?", (dedup_key,))
                conn.commit()

        return {
            "deleted": True,
            "dedup_key": dedup_key,
            "files_deleted": deleted_files,
        }

    def delete_videos_batch(self, dedup_keys: List[str], delete_files: bool = True) -> Dict[str, Any]:
        """Batch delete multiple video records and optionally remove files from disk."""
        total_deleted = 0
        all_deleted_files: List[str] = []

        for key in dedup_keys:
            res = self.delete_video(key, delete_files=delete_files)
            if res.get("deleted"):
                total_deleted += 1
                all_deleted_files.extend(res.get("files_deleted", []))

        return {
            "deleted_count": total_deleted,
            "total_requested": len(dedup_keys),
            "files_deleted": all_deleted_files,
        }

    def clear_all_history(self, delete_files: bool = False) -> Dict[str, Any]:
        """Clear all video history records from SQLite and optionally delete all files from disk."""
        all_deleted_files: List[str] = []
        with self._lock:
            with self._get_connection() as conn:
                cur = conn.execute("SELECT downloaded_file_path, dubbed_video_path, vietsub_srt_path FROM videos")
                rows = cur.fetchall()
                if delete_files:
                    for row in rows:
                        for field in ("downloaded_file_path", "dubbed_video_path", "vietsub_srt_path"):
                            fpath = row[field]
                            if fpath and os.path.exists(fpath):
                                try:
                                    os.remove(fpath)
                                    all_deleted_files.append(fpath)
                                except Exception as e:
                                    logger.warning(f"Could not delete file {fpath}: {e}")

                cur_count = conn.execute("SELECT COUNT(*) as cnt FROM videos").fetchone()["cnt"]
                conn.execute("DELETE FROM videos")
                conn.commit()

        return {
            "cleared_count": cur_count,
            "files_deleted": all_deleted_files,
        }

