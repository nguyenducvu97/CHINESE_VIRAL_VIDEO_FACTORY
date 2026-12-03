"""Multi-Video Download Queue, Streaming Downloader, and File Validator.

Implements Requirements C1, C2, C3:
- Bounded concurrency download queue (default 2 workers).
- Real-time progress tracking.
- Strict video file verification (magic bytes check, rejecting HTML/error bodies).
- Safe filename sanitization and atomic rename from .part to final destination.
- Automatic SQLite catalog state update.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.parse
import httpx
import requests

from src.core.models import AuthorInfo, InteractionMetrics, StandardVideoItem
from src.discovery.db import DownloadStatus, VideoCatalogDB

logger = logging.getLogger(__name__)

DEFAULT_DOWNLOAD_DIR = (
    Path(__file__).resolve().parent.parent.parent / "downloads"
)

# Known video container magic signatures
VALID_VIDEO_MAGICS = [
    b"ftyp",  # MP4 / M4V / MOV
    b"\x1a\x45\xdf\xa3",  # Matroska / WebM
    b"FLV\x01",  # Flash Video
]


def sanitize_filename(name: str, max_length: int = 120) -> str:
    """Sanitize title for safe filesystem use across Windows and Linux.
    Preserves Vietnamese unicode characters while stripping forbidden NTFS and shell characters.
    """
    clean = re.sub(r'[\\/*?:"<>|\[\]\'`「」『』【】“”]', "_", name)
    clean = re.sub(r"[\x00-\x1f\x7f]", "", clean).strip()
    clean = re.sub(r"_+", "_", clean).strip(" ._")
    if not clean:
        clean = "video"
    if len(clean) > max_length:
        clean = clean[:max_length].rstrip(" ._")
    return clean


class VideoFileValidator:
    """Validates downloaded file integrity and format."""

    @staticmethod
    def inspect_file(file_path: Path, min_bytes: int = 1024) -> Tuple[bool, str]:
        """Check if file exists, has size >= min_bytes, and contains valid video header magic."""
        if not file_path.exists():
            return False, f"File does not exist: {file_path}"

        size = file_path.stat().st_size
        if size == 0:
            return False, "File is empty or too small (0 bytes)"

        # Read first 512 bytes to inspect content headers
        try:
            with open(file_path, "rb") as f:
                header = f.read(512)
        except Exception as e:
            return False, f"Failed to read file header: {e}"

        # Rejection of HTML error pages (regardless of size)
        header_lower = header.lower()
        if (
            b"<!doctype" in header_lower
            or b"<html" in header_lower
            or b"<head" in header_lower
            or b'{"code":' in header_lower
        ):
            return False, "File is an HTML/JSON error page, not a valid video stream"

        if size < min_bytes:
            return False, f"File size too small ({size} bytes < {min_bytes} threshold)"

        # Check for known video magics
        has_magic = False
        for magic in VALID_VIDEO_MAGICS:
            if magic in header[:32]:
                has_magic = True
                break

        if not has_magic:
            return False, f"Unrecognized video container signature: {header[:16]!r}"

        return True, "File passed video integrity verification"


class DownloadTask:
    """State tracking for a single download item."""

    def __init__(
        self,
        dedup_key: str,
        title: str,
        platform: str,
        item_id: str,
        stream_resolver: Callable[[], Dict[str, Any]],
        output_dir: Path,
        translated_title: Optional[str] = None,
    ):
        self.dedup_key = dedup_key
        self.title = title
        self.translated_title = translated_title
        self.platform = platform
        self.item_id = item_id
        self.stream_resolver = stream_resolver
        self.output_dir = output_dir
        self.on_complete_callback: Optional[Callable[["DownloadTask"], None]] = None

        self.status: str = DownloadStatus.QUEUED
        self.progress_percent: float = 0.0
        self.downloaded_bytes: int = 0
        self.total_bytes: Optional[int] = None
        self.speed_bytes_sec: float = 0.0
        self.final_file_path: Optional[str] = None
        self.error_message: Optional[str] = None
        self.created_at: str = datetime.now(timezone.utc).isoformat()
        self.completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dedup_key": self.dedup_key,
            "title": self.title,
            "translated_title": self.translated_title,
            "platform": self.platform,
            "item_id": self.item_id,
            "status": self.status,
            "progress_percent": round(self.progress_percent, 1),
            "downloaded_bytes": self.downloaded_bytes,
            "total_bytes": self.total_bytes,
            "speed_kb_s": round(self.speed_bytes_sec / 1024, 1),
            "final_file_path": self.final_file_path,
            "error_message": self.error_message,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
        }


class DownloadQueueManager:
    """Coordinates video download tasks with concurrency throttling and progress monitoring."""

    def __init__(
        self,
        catalog_db: Optional[VideoCatalogDB] = None,
        default_output_dir: Optional[Path] = None,
        max_concurrent: int = 2,
    ):
        self.catalog_db = catalog_db or VideoCatalogDB()
        self.default_output_dir = default_output_dir or DEFAULT_DOWNLOAD_DIR
        self.max_concurrent = max_concurrent

        self._tasks: Dict[str, DownloadTask] = {}
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=self.max_concurrent)

    def enqueue(
        self,
        dedup_key: str,
        title: str,
        platform: str,
        item_id: str,
        stream_resolver: Callable[[], Dict[str, Any]],
        output_dir: Optional[Path] = None,
        on_complete_callback: Optional[Callable[["DownloadTask"], None]] = None,
        translated_title: Optional[str] = None,
    ) -> DownloadTask:
        """Add a video to the download queue."""
        out_dir = output_dir or self.default_output_dir
        out_dir.mkdir(parents=True, exist_ok=True)

        with self._lock:
            # Ensure catalog record exists before queueing
            existing_rec = self.catalog_db.get_by_dedup_key(dedup_key)
            if not translated_title and existing_rec and existing_rec.get("translated_title"):
                translated_title = existing_rec["translated_title"]

            if not existing_rec:
                self.catalog_db.upsert_discovered_item(
                    StandardVideoItem(
                        dedup_key=dedup_key,
                        source_platform=platform,
                        source_item_id=item_id,
                        canonical_url=f"https://www.{platform}.com/video/{item_id}",
                        title=title,
                        translated_title=translated_title,
                        author=AuthorInfo(id="0", name="Creator"),
                        metrics=InteractionMetrics(),
                    )
                )
            elif translated_title and not existing_rec.get("translated_title"):
                self.catalog_db.update_translated_title(dedup_key, translated_title)

            # Check if task already actively queued or downloading
            existing_task = self._tasks.get(dedup_key)
            if existing_task and existing_task.status in (DownloadStatus.QUEUED, DownloadStatus.DOWNLOADING):
                return existing_task

            task = DownloadTask(
                dedup_key=dedup_key,
                title=title,
                platform=platform,
                item_id=item_id,
                stream_resolver=stream_resolver,
                output_dir=out_dir,
                translated_title=translated_title,
            )
            task.on_complete_callback = on_complete_callback
            self._tasks[dedup_key] = task
            self.catalog_db.record_download_queued(dedup_key)

        # Submit task to worker pool
        self._executor.submit(self._execute_download, task)
        return task

    def _execute_download(self, task: DownloadTask) -> None:
        """Worker executing streaming download, progress updates, and file validation."""
        task.status = DownloadStatus.DOWNLOADING
        self.catalog_db.record_download_start(task.dedup_key)

        part_file: Optional[Path] = None

        try:
            # Auto-translate title if missing
            if not task.translated_title:
                rec = self.catalog_db.get_by_dedup_key(task.dedup_key)
                if rec and rec.get("translated_title"):
                    task.translated_title = rec["translated_title"]
                else:
                    try:
                        from src.subtitle.adapters.drama_translator import DramaTranslationAdapter
                        trans = DramaTranslationAdapter()
                        vi = trans.translate_text(task.title)
                        if vi:
                            task.translated_title = vi
                            self.catalog_db.update_translated_title(task.dedup_key, vi)
                    except Exception as te:
                        logger.warning(f"Failed to auto-translate title on download {task.dedup_key}: {te}")

            # Step 1: Resolve stream URL
            stream_info = task.stream_resolver()
            if not stream_info or not stream_info.get("download_url"):
                raise ValueError("Stream resolver returned no download URL")

            download_url = stream_info["download_url"]
            headers = stream_info.get("headers", {})

            # Step 2: Establish target file paths using Vietnamese title
            effective_title = task.translated_title or task.title
            clean_title = sanitize_filename(effective_title)
            filename_base = f"{clean_title}_{task.item_id}"
            part_file = task.output_dir / f"{filename_base}.part"
            final_file = task.output_dir / f"{filename_base}.mp4"

            # Step 3: Stream download (support HTTP/HTTPS or local file URI for test isolation)
            start_time = time.time()
            bytes_since_check = 0
            last_check_time = start_time

            if download_url.startswith("file://") or "://" not in download_url:
                raw_path = download_url
                if raw_path.startswith("file://"):
                    # Parse file URI
                    parsed = urllib.parse.urlparse(raw_path)
                    raw_path = urllib.parse.unquote(parsed.path)
                    # Handle Windows path like /D:/...
                    if raw_path.startswith("/") and len(raw_path) > 2 and raw_path[2] == ":":
                        raw_path = raw_path[1:]

                source_path = Path(raw_path)
                if not source_path.exists():
                    raise FileNotFoundError(f"Local source stream not found: {source_path}")

                task.total_bytes = source_path.stat().st_size
                with open(source_path, "rb") as src_f, open(part_file, "wb") as dst_f:
                    while True:
                        chunk = src_f.read(64 * 1024)
                        if not chunk:
                            break
                        dst_f.write(chunk)
                        task.downloaded_bytes += len(chunk)
            else:
                resp = requests.get(download_url, headers=headers, stream=True, timeout=30.0)
                if resp.status_code not in (200, 206):
                    raise RuntimeError(f"Download stream returned HTTP {resp.status_code}")

                content_len = resp.headers.get("content-length")
                task.total_bytes = int(content_len) if content_len and content_len.isdigit() else stream_info.get("size_bytes")

                with open(part_file, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=128 * 1024):
                        if not chunk:
                            continue
                        f.write(chunk)
                        task.downloaded_bytes += len(chunk)
                        bytes_since_check += len(chunk)

                        now = time.time()
                        time_delta = now - last_check_time
                        if time_delta >= 0.5:
                            task.speed_bytes_sec = bytes_since_check / time_delta
                            bytes_since_check = 0
                            last_check_time = now
                            if task.total_bytes and task.total_bytes > 0:
                                task.progress_percent = min(100.0, (task.downloaded_bytes / task.total_bytes) * 100)

            # Step 4: Verify downloaded file
            is_valid, reason = VideoFileValidator.inspect_file(part_file)
            if not is_valid:
                raise RuntimeError(f"Video validation failed: {reason}")

            # Step 5: Atomic rename
            if final_file.exists():
                final_file.unlink()
            part_file.rename(final_file)
            part_file = None

            # Step 6: Mark success
            task.final_file_path = str(final_file)
            task.status = DownloadStatus.DOWNLOADED
            task.progress_percent = 100.0
            task.completed_at = datetime.now(timezone.utc).isoformat()
            self.catalog_db.record_download_success(
                task.dedup_key,
                str(final_file),
                final_file.stat().st_size,
            )
            logger.info(f"Download completed successfully: {final_file} ({task.downloaded_bytes} bytes)")

            # Step 7: Trigger post-download callback if configured (e.g. Auto-Dubbing)
            if task.on_complete_callback:
                try:
                    task.on_complete_callback(task)
                except Exception as cb_err:
                    logger.error(f"Post-download callback failed for {task.dedup_key}: {cb_err}")

        except Exception as e:
            err_msg = str(e)
            logger.error(f"Download failed for {task.dedup_key}: {err_msg}")
            task.status = DownloadStatus.FAILED
            task.error_message = err_msg
            self.catalog_db.record_download_failure(task.dedup_key, err_msg)
            if part_file and part_file.exists():
                try:
                    part_file.unlink()
                except Exception:
                    pass

    def get_task(self, dedup_key: str) -> Optional[DownloadTask]:
        """Get task by dedup key."""
        with self._lock:
            return self._tasks.get(dedup_key)

    def list_queue(self) -> List[Dict[str, Any]]:
        """Return all tasks in the current queue."""
        with self._lock:
            return [task.to_dict() for task in self._tasks.values()]

    def retry(self, dedup_key: str) -> bool:
        """Retry a failed download task."""
        with self._lock:
            task = self._tasks.get(dedup_key)
            if not task or task.status != DownloadStatus.FAILED:
                return False

            task.status = DownloadStatus.QUEUED
            task.progress_percent = 0.0
            task.downloaded_bytes = 0
            task.error_message = None
            self.catalog_db.record_download_queued(dedup_key)

        self._executor.submit(self._execute_download, task)
        return True

    def shutdown(self, wait: bool = False) -> None:
        """Shutdown worker thread pool."""
        self._executor.shutdown(wait=wait)
