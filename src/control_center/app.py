"""Control Center & Operations FastAPI Backend Application for CVVF.

MVP v1.0: Video Discovery, Selection, Download Queue, File Verification & Deduplication.
"""

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import requests
import subprocess
import sys
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.core.models import ProcessingStatus, RightsStatus, StandardVideoItem
from src.discovery.adapters.bilibili_adapter import BilibiliDiscoveryAdapter
from src.discovery.db import DownloadStatus, VideoCatalogDB
from src.discovery.dedup import DeduplicationStore
from src.discovery.service import DiscoveryService
from src.downloader.queue_manager import DEFAULT_DOWNLOAD_DIR, DownloadQueueManager
from src.dubbing.adapters.edge_tts_adapter import EdgeTTSAdapter
from src.dubbing.adapters.mock_tts import MockTTSAdapter
from src.dubbing.batch_processor import BatchDubbingManager, SUPPORTED_VOICES, SUPPORTED_TRANSLATION_ENGINES
from src.dubbing.service import DubbingService
from src.rendering.ffmpeg_worker import FFmpegRenderWorker
from src.scoring.viral_scorer import ViralScorer
from src.subtitle.adapters.drama_translator import DramaTranslationAdapter
from src.subtitle.adapters.gemini_translator import (
    GeminiTranslationAdapter,
    load_gemini_settings,
    save_gemini_settings,
)
from src.subtitle.adapters.google_translate_adapter import GoogleTranslateAdapter
from src.subtitle.adapters.glossary_translator import GlossaryTranslationAdapter
from src.subtitle.adapters.whisper_asr import WhisperASRAdapter
from src.subtitle.adapters.mock_asr import MockASRAdapter
from src.subtitle.cache import SubtitleCache
from src.subtitle.service import SubtitleService

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Chinese Viral Video Factory — Discovery & Download MVP",
    version="1.0.0",
    description="Operational dashboard and downloader for CVVF",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
DISCOVERED_PATH = DATA_DIR / "discovered_videos.json"
CATALOG_DB_PATH = DATA_DIR / "cvvf_catalog.db"

# In-memory operational audit logs and budget state
AUDIT_LOGS: List[Dict[str, Any]] = []
BUDGET_STATE = {
    "daily_limit_usd": 0.00,
    "spent_today_usd": 0.00,
    "circuit_breaker_active": False,
    "paid_apis_enabled": False,
}


def log_operation(action: str, target: str, status: str, details: Optional[str] = None):
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "target": target,
        "status": status,
        "details": details or "",
    }
    AUDIT_LOGS.insert(0, entry)
    if len(AUDIT_LOGS) > 100:
        AUDIT_LOGS.pop()


# Persistent Catalog & Downloader Singletons
catalog_db = VideoCatalogDB(db_path=CATALOG_DB_PATH)
download_queue_mgr = DownloadQueueManager(
    catalog_db=catalog_db,
    default_output_dir=DEFAULT_DOWNLOAD_DIR,
    max_concurrent=2,
)
batch_dubbing_mgr = BatchDubbingManager(
    catalog_db=catalog_db,
    asr_adapter=WhisperASRAdapter(model_name="auto"),
    translation_adapter=DramaTranslationAdapter(),
    tts_adapter=EdgeTTSAdapter(),
    output_dir=DEFAULT_DOWNLOAD_DIR / "dubbed",
    max_workers=1,
)

# Pipeline Singletons
dedup_store = DeduplicationStore(storage_path=DISCOVERED_PATH)
discovery_service = DiscoveryService(storage_path=DISCOVERED_PATH, db_path=CATALOG_DB_PATH)
bilibili_adapter = BilibiliDiscoveryAdapter()
discovery_service.register_adapter(bilibili_adapter)

viral_scorer = ViralScorer()
subtitle_service = SubtitleService(
    asr_adapter=MockASRAdapter(),
    translation_adapter=GlossaryTranslationAdapter(),
    cache=SubtitleCache(cache_dir=DATA_DIR / "cache" / "subtitles"),
)
dubbing_service = DubbingService(
    tts_adapter=MockTTSAdapter(),
    cache_dir=DATA_DIR / "cache" / "tts",
)
render_worker = FFmpegRenderWorker()


# Request / Response Schemas
class ApprovalRequest(BaseModel):
    notes: Optional[str] = None


class DiscoveryTriggerRequest(BaseModel):
    platform: str = "bilibili"
    page: int = 1
    page_size: int = 5
    dry_run: bool = False


class SearchRequest(BaseModel):
    platform: str = "bilibili"
    keyword: str = "短剧"
    category: Optional[str] = None
    order: str = "click"
    page: int = 1
    page_size: int = 12
    dry_run: bool = False
    max_duration_minutes: Optional[int] = 30


class EnqueueItem(BaseModel):
    dedup_key: str
    title: str
    platform: str
    item_id: str
    translated_title: Optional[str] = None


class EnqueueRequest(BaseModel):
    items: List[EnqueueItem]
    auto_dub: bool = False
    voice_id: str = "vi-VN-HoaiMyNeural"
    translation_engine: str = "drama_ai"
    dub_mode: str = "both"
    hardsub: bool = True
    sub_bg_box: bool = True


class DubbingEnqueueRequest(BaseModel):
    dedup_keys: List[str]
    voice_id: str = "vi-VN-HoaiMyNeural"
    translation_engine: str = "drama_ai"
    dub_mode: str = "both"
    hardsub: bool = True
    sub_bg_box: bool = True
    ducking_volume: float = 0.15


class DeleteVideosRequest(BaseModel):
    dedup_keys: List[str]
    delete_files: bool = True


class ClearHistoryRequest(BaseModel):
    delete_files: bool = False


# -------------------------------------------------------------
# MVP CORE ENDPOINTS (Search, Queue, History, Open Folder)
# -------------------------------------------------------------

def _translate_vi_query_to_zh(keyword: str) -> str:
    """Convert Vietnamese/Latin search query into natural Chinese search keywords for Bilibili."""
    clean = (keyword or "").strip()
    if not clean or re.search(r"[\u4e00-\u9fff]", clean):
        return clean

    # 1. Try Gemini if configured for accurate idiom/series keyword mapping (e.g. '8 lạng nửa cân' -> '半斤八两')
    cfg = load_gemini_settings()
    if cfg.get("gemini_api_key"):
        try:
            adapter = GeminiTranslationAdapter()
            prompt = (
                "Chuyển từ khóa tìm kiếm phim/video tiếng Việt sau thành từ khóa tìm kiếm tiếng Trung ngắn gọn, "
                "chuẩn xác nhất để tìm trên Bilibili (chỉ trả về JSON {\"zh\": \"...\"}).\n"
                f"Từ khóa: {clean}"
            )
            res = adapter._call_gemini_json(prompt)
            zh = str(res.get("zh", "")).strip() if isinstance(res, dict) else ""
            if zh and re.search(r"[\u4e00-\u9fff]", zh):
                return zh
        except Exception as exc:
            logger.warning(f"Gemini query translation failed ({exc}); falling back to Google Translate.")

    # 2. Fallback to Google Translate vi -> zh-CN
    try:
        resp = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "vi", "tl": "zh-CN", "dt": "t", "q": clean},
            timeout=5,
        )
        if resp.status_code == 200:
            data = resp.json()
            zh = "".join(part[0] for part in data[0] if part and part[0]).strip()
            if zh:
                return zh
    except Exception as exc:
        logger.warning(f"Google query translation failed ({exc})")

    return clean


def _is_series_video(title: str, tags: Optional[List[str]] = None) -> bool:
    """Detect whether a video is part of a multi-episode series / collection."""
    haystack = f"{title} {' '.join(tags or [])}"
    return bool(re.search(r"(全集|合集|第\s*\d+\s*集|系列|连续|P\d+|EP\s*\d+|tập\s*\d+|nhiều tập)", haystack, re.IGNORECASE))


@app.post("/api/search")
def search_videos_endpoint(req: SearchRequest):
    """Search hot/viral videos from Bilibili, excluding already downloaded or Vietsubbed videos."""
    log_operation("SEARCH_RUN", req.keyword, "STARTED", f"platform={req.platform}, cat={req.category}")

    # Validate platform support
    if req.platform.lower() not in ("bilibili", "all"):
        return {
            "total": 0,
            "videos": [],
            "platform_supported": False,
            "notice": f"Nền tảng '{req.platform}' hiện yêu cầu tài khoản/cookie chống bot và chưa có API công khai. MVP v1.0 ưu tiên Bilibili hoạt động thật 100%.",
        }

    try:
        resolved_keyword = _translate_vi_query_to_zh(req.keyword)
        platform = req.platform if req.platform != "all" else "bilibili"
        collected_items = []
        seen_keys = set()
        total_filtered = 0
        all_errors = []

        # Auto-paginate up to 3 extra pages if many items were filtered out (duration / already Vietsubbed / downloaded)
        max_extra_pages = 0 if (req.dry_run or (req.category or "").lower() == "trending") else 3
        for offset in range(max_extra_pages + 1):
            res = discovery_service.search_videos(
                keyword=resolved_keyword,
                category=req.category,
                order=req.order,
                platform_name=platform,
                page=req.page + offset,
                page_size=req.page_size,
                dry_run=req.dry_run,
                max_duration_minutes=req.max_duration_minutes,
            )
            total_filtered += res.duplicates_filtered
            all_errors.extend(res.errors)
            for it in res.items:
                if it.dedup_key not in seen_keys:
                    seen_keys.add(it.dedup_key)
                    collected_items.append(it)
            if len(collected_items) >= req.page_size or not res.items:
                break

        collected_items = collected_items[: req.page_size]

        # Batch translate titles into natural Vietnamese
        gemini_cfg = load_gemini_settings()
        translator = (
            GeminiTranslationAdapter()
            if gemini_cfg.get("gemini_api_key")
            else DramaTranslationAdapter()
        )
        raw_titles = [it.title for it in collected_items]
        vi_titles = translator.translate_titles_batch(raw_titles) if raw_titles else []

        output_items = []
        for it, vi_title in zip(collected_items, vi_titles or [""] * len(collected_items)):
            if vi_title:
                it.translated_title = vi_title
            scored = viral_scorer.score_video(it)
            d = it.model_dump()
            d["scored"] = scored.model_dump()
            d["translated_title"] = vi_title or it.translated_title
            d["is_series"] = _is_series_video(it.title, it.tags) or _is_series_video(d["translated_title"] or "")
            db_rec = catalog_db.get_by_dedup_key(it.dedup_key)
            d["download_status"] = db_rec["download_status"] if db_rec else DownloadStatus.DISCOVERED
            output_items.append(d)

        # Re-rank locally by real interaction / views when user asks for hot/views/scores
        if req.order in ("scores", "interaction"):
            output_items.sort(
                key=lambda x: (
                    x["scored"].get("measured_viral_score")
                    or x["scored"].get("inferred_potential_score")
                    or 0
                ),
                reverse=True,
            )
        elif req.order in ("views", "click"):
            output_items.sort(key=lambda x: (x.get("metrics") or {}).get("views") or 0, reverse=True)

        log_operation("SEARCH_RUN", req.keyword, "COMPLETED", f"Found {len(output_items)} items (query={resolved_keyword})")
        return {
            "total": len(output_items),
            "videos": output_items,
            "platform_supported": True,
            "resolved_query": resolved_keyword,
            "duplicates_filtered": total_filtered,
            "errors": all_errors,
        }
    except Exception as e:
        log_operation("SEARCH_RUN", req.keyword, "FAILED", str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/download/enqueue")
def enqueue_downloads_endpoint(req: EnqueueRequest):
    """Enqueue selected videos for bounded-concurrency download (with optional auto-dubbing)."""
    enqueued_count = 0
    skipped_count = 0
    tasks_info = []

    for item in req.items:
        # Check if already downloaded with verified file on disk
        rec = catalog_db.get_by_dedup_key(item.dedup_key)
        if rec and rec["download_status"] == DownloadStatus.DOWNLOADED:
            fpath = rec.get("downloaded_file_path")
            if fpath and os.path.exists(fpath) and os.path.getsize(fpath) > 0:
                if req.auto_dub:
                    batch_dubbing_mgr.enqueue_video(
                        dedup_key=item.dedup_key,
                        voice_id=req.voice_id,
                        translation_engine=req.translation_engine,
                        dub_mode=req.dub_mode,
                        hardsub=req.hardsub,
                        sub_bg_box=req.sub_bg_box,
                    )
                skipped_count += 1
                continue

        # Build stream resolver for this video
        def _make_resolver(platform: str, item_id: str):
            return lambda: discovery_service.get_stream_url(platform, item_id, dry_run=False)

        resolver = _make_resolver(item.platform, item.item_id)

        # Build post-download callback if auto-dubbing requested
        on_complete = None
        if req.auto_dub:
            def _make_auto_dub_cb(dkey: str, vid: str, eng: str, dmode: str, hsub: bool, sbox: bool):
                return lambda t: batch_dubbing_mgr.enqueue_video(
                    dedup_key=dkey,
                    voice_id=vid,
                    translation_engine=eng,
                    dub_mode=dmode,
                    hardsub=hsub,
                    sub_bg_box=sbox,
                )
            on_complete = _make_auto_dub_cb(item.dedup_key, req.voice_id, req.translation_engine, req.dub_mode, req.hardsub, req.sub_bg_box)

        task = download_queue_mgr.enqueue(
            dedup_key=item.dedup_key,
            title=item.title,
            platform=item.platform,
            item_id=item.item_id,
            stream_resolver=resolver,
            on_complete_callback=on_complete,
            translated_title=item.translated_title,
        )
        enqueued_count += 1
        tasks_info.append(task.to_dict())

    log_operation(
        "DOWNLOAD_ENQUEUE",
        f"{enqueued_count} items",
        "SUCCESS",
        f"Enqueued: {enqueued_count}, Skipped: {skipped_count}, AutoDub: {req.auto_dub}",
    )

    return {
        "enqueued": enqueued_count,
        "skipped": skipped_count,
        "auto_dub": req.auto_dub,
        "tasks": tasks_info,
    }


@app.get("/api/download/queue")
def get_download_queue():
    """Retrieve all current tasks in the download queue."""
    return {"queue": download_queue_mgr.list_queue()}


@app.post("/api/download/retry/{dedup_key:path}")
def retry_failed_download(dedup_key: str):
    """Retry a failed download task."""
    success = download_queue_mgr.retry(dedup_key)
    if not success:
        raise HTTPException(status_code=400, detail="Cannot retry: task not found or not in FAILED state")
    return {"status": "success", "message": f"Retried task {dedup_key}"}


def rename_disk_files_to_vietnamese(db: VideoCatalogDB) -> int:
    """Rename downloaded and rendered files on disk to match their Vietnamese translated title."""
    from src.downloader.queue_manager import sanitize_filename
    history = db.list_download_history()
    renamed_count = 0

    for rec in history:
        vi_title = rec.get("translated_title")
        if not vi_title:
            continue

        item_id = rec.get("source_item_id") or rec["dedup_key"].split(":")[-1]
        clean_title = sanitize_filename(vi_title)
        canonical_stem = f"{clean_title}_{item_id}"

        # 1. Downloaded video file
        old_download = rec.get("downloaded_file_path")
        if old_download and os.path.exists(old_download):
            old_p = Path(old_download)
            if old_p.stem != canonical_stem:
                new_p = old_p.parent / f"{canonical_stem}{old_p.suffix}"
                try:
                    if new_p.resolve() != old_p.resolve():
                        if new_p.exists():
                            new_p.unlink()
                        old_p.rename(new_p)
                        db.update_file_paths(rec["dedup_key"], downloaded_file_path=str(new_p))
                        renamed_count += 1
                        logger.info(f"Renamed downloaded file: {old_p.name} -> {new_p.name}")
                except Exception as e:
                    logger.warning(f"Could not rename {old_p}: {e}")

        # 2. Dubbed / Rendered video file
        old_dubbed = rec.get("dubbed_video_path")
        if old_dubbed and os.path.exists(old_dubbed):
            old_p = Path(old_dubbed)
            prefix = ""
            if old_p.name.startswith("DUBBED_VIETSUB_"):
                prefix = "DUBBED_VIETSUB_"
            elif old_p.name.startswith("VIETSUB_"):
                prefix = "VIETSUB_"
            elif old_p.name.startswith("DUBBED_"):
                prefix = "DUBBED_"

            expected_name = f"{prefix}{canonical_stem}{old_p.suffix}"
            if old_p.name != expected_name:
                new_p = old_p.parent / expected_name
                try:
                    if new_p.resolve() != old_p.resolve():
                        if new_p.exists():
                            new_p.unlink()
                        old_p.rename(new_p)
                        db.update_file_paths(rec["dedup_key"], dubbed_video_path=str(new_p))
                        renamed_count += 1
                        logger.info(f"Renamed dubbed file: {old_p.name} -> {new_p.name}")
                except Exception as e:
                    logger.warning(f"Could not rename {old_p}: {e}")

        # 3. Vietsub SRT file
        old_srt = rec.get("vietsub_srt_path")
        if old_srt and os.path.exists(old_srt):
            old_p = Path(old_srt)
            expected_srt = f"{canonical_stem}_vietsub.srt"
            if old_p.name != expected_srt:
                new_p = old_p.parent / expected_srt
                try:
                    if new_p.resolve() != old_p.resolve():
                        if new_p.exists():
                            new_p.unlink()
                        old_p.rename(new_p)
                        db.update_file_paths(rec["dedup_key"], vietsub_srt_path=str(new_p))
                        renamed_count += 1
                        logger.info(f"Renamed SRT file: {old_p.name} -> {new_p.name}")
                except Exception as e:
                    logger.warning(f"Could not rename {old_p}: {e}")

    # Sweep any auxiliary/orphan files on disk matching _(BV\w+)
    item_map = {}
    for h in history:
        iid = h.get("source_item_id") or h["dedup_key"].split(":")[-1]
        if h.get("translated_title"):
            item_map[iid] = sanitize_filename(h["translated_title"])

    for folder in [DEFAULT_DOWNLOAD_DIR, DEFAULT_DOWNLOAD_DIR / "dubbed"]:
        if not folder.exists():
            continue
        for f in folder.glob("*"):
            if f.is_dir():
                continue
            m = re.search(r"_(BV[0-9a-zA-Z]+)(.*)$", f.name)
            if m:
                iid = m.group(1)
                suffix_extra = m.group(2)
                if iid in item_map:
                    prefix = ""
                    for p in ["DUBBED_VIETSUB_", "VIETSUB_", "DUBBED_"]:
                        if f.name.startswith(p):
                            prefix = p
                            break
                    clean_title = item_map[iid]
                    new_name = f"{prefix}{clean_title}_{iid}{suffix_extra}"
                    if f.name != new_name:
                        target = folder / new_name
                        try:
                            if target.exists():
                                target.unlink()
                            f.rename(target)
                            renamed_count += 1
                        except Exception as e:
                            logger.warning(f"Could not rename orphan file {f}: {e}")

    return renamed_count


@app.get("/api/download/history")
def get_download_history(status: Optional[str] = None):
    """Retrieve full catalog and download history from SQLite, auto-translating any untranslated titles."""
    catalog_db.verify_and_sync_disk_files()
    history = catalog_db.list_download_history(status=status)

    # Auto-translate any missing titles in history
    untranslated = [h for h in history if not h.get("translated_title") and h.get("original_title")]
    if untranslated:
        try:
            gemini_cfg = load_gemini_settings()
            translator = (
                GeminiTranslationAdapter()
                if gemini_cfg["gemini_api_key"]
                else DramaTranslationAdapter()
            )
            zh_titles = [h["original_title"] for h in untranslated]
            vi_titles = translator.translate_titles_batch(zh_titles)
            for h, vi in zip(untranslated, vi_titles):
                if vi:
                    h["translated_title"] = vi
                    catalog_db.update_translated_title(h["dedup_key"], vi)
        except Exception as e:
            logger.warning(f"Auto-translation of history titles failed: {e}")

    # Synchronize and rename disk files to Vietnamese titles
    rename_disk_files_to_vietnamese(catalog_db)

    # Refresh history after renaming
    history = catalog_db.list_download_history(status=status)
    stats = catalog_db.get_catalog_statistics()
    return {
        "stats": stats,
        "history": history,
    }


@app.post("/api/catalog/translate-titles")
def translate_catalog_titles_endpoint(force: bool = False):
    """Translate or refresh all video titles in catalog to Vietnamese and sync disk filenames."""
    history = catalog_db.list_download_history()
    to_translate = [h for h in history if (force or not h.get("translated_title")) and h.get("original_title")]
    if not to_translate:
        renamed = rename_disk_files_to_vietnamese(catalog_db)
        return {"translated_count": 0, "renamed_files": renamed, "message": "Tất cả tiêu đề đã có bản dịch tiếng Việt."}

    gemini_cfg = load_gemini_settings()
    translator = (
        GeminiTranslationAdapter()
        if gemini_cfg["gemini_api_key"]
        else DramaTranslationAdapter()
    )
    zh_titles = [h["original_title"] for h in to_translate]
    vi_titles = translator.translate_titles_batch(zh_titles)

    for h, vi in zip(to_translate, vi_titles):
        if vi:
            catalog_db.update_translated_title(h["dedup_key"], vi)

    renamed = rename_disk_files_to_vietnamese(catalog_db)

    return {
        "translated_count": len(to_translate),
        "renamed_files": renamed,
        "message": f"Đã dịch thành công {len(to_translate)} tiêu đề và đồng bộ {renamed} tệp tin sang tiếng Việt.",
    }


@app.post("/api/catalog/delete")
def delete_videos_endpoint(req: DeleteVideosRequest):
    """Delete single or multiple videos from catalog and optionally remove disk files."""
    if not req.dedup_keys:
        raise HTTPException(status_code=400, detail="Chưa chọn video nào để xoá")
    res = catalog_db.delete_videos_batch(req.dedup_keys, delete_files=req.delete_files)
    log_operation(
        "CATALOG_DELETE",
        f"{res['deleted_count']} items",
        "SUCCESS",
        f"Xoá {res['deleted_count']}/{len(req.dedup_keys)} video. Tệp đĩa đã xoá: {len(res['files_deleted'])}",
    )
    return res


@app.post("/api/catalog/clear-history")
def clear_history_endpoint(req: ClearHistoryRequest):
    """Clear all catalog video records and optionally remove files from disk."""
    res = catalog_db.clear_all_history(delete_files=req.delete_files)
    log_operation(
        "CATALOG_CLEAR_HISTORY",
        f"{res['cleared_count']} records",
        "SUCCESS",
        f"Đã xoá toàn bộ {res['cleared_count']} bản ghi lịch sử. Tệp đĩa đã xoá: {len(res['files_deleted'])}",
    )
    return res


@app.post("/api/open-downloads")
def open_downloads_folder():
    """Open the downloads directory in OS File Explorer."""
    DEFAULT_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    folder_str = str(DEFAULT_DOWNLOAD_DIR)
    try:
        if sys.platform == "win32":
            os.startfile(folder_str)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder_str])
        else:
            subprocess.Popen(["xdg-open", folder_str])
        return {"status": "success", "folder": folder_str}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to open directory: {e}")


# -------------------------------------------------------------
# VIETSUB & DUBBING BATCH ENDPOINTS
# -------------------------------------------------------------

@app.get("/api/dubbing/voices")
def get_supported_voices():
    """Return available high quality Vietnamese neural voices."""
    return {"voices": SUPPORTED_VOICES}


@app.get("/api/dubbing/engines")
def get_supported_engines():
    """Return available high quality translation engines."""
    return {"engines": SUPPORTED_TRANSLATION_ENGINES}


@app.post("/api/dubbing/enqueue")
def enqueue_dubbing_endpoint(req: DubbingEnqueueRequest):
    """Enqueue single or multiple downloaded videos for Vietsub + Dubbing."""
    if not req.dedup_keys:
        raise HTTPException(status_code=400, detail="No videos specified for dubbing")

    enqueued_items = batch_dubbing_mgr.enqueue_batch(
        dedup_keys=req.dedup_keys,
        voice_id=req.voice_id,
        translation_engine=req.translation_engine,
        dub_mode=req.dub_mode,
        hardsub=req.hardsub,
        sub_bg_box=req.sub_bg_box,
        ducking_volume=req.ducking_volume,
    )
    log_operation(
        "DUBBING_ENQUEUE",
        f"{len(enqueued_items)} items",
        "SUCCESS",
        f"Voice: {req.voice_id}, Mode: {req.dub_mode}, Engine: {req.translation_engine}, Hardsub: {req.hardsub}, SubBox: {req.sub_bg_box}",
    )
    return {
        "status": "success",
        "enqueued_count": len(enqueued_items),
        "items": [it.model_dump() for it in enqueued_items],
    }


@app.get("/api/dubbing/queue")
def get_dubbing_queue():
    """Get active in-memory dubbing queue and recent progress."""
    return {"queue": batch_dubbing_mgr.list_queue()}


@app.post("/api/dubbing/retry/{dedup_key:path}")
def retry_dubbing_endpoint(
    dedup_key: str,
    voice_id: str = "vi-VN-HoaiMyNeural",
    translation_engine: str = "drama_ai",
    dub_mode: str = "both",
    sub_bg_box: bool = True,
):
    """Retry a failed dubbing task."""
    item = batch_dubbing_mgr.enqueue_video(
        dedup_key,
        voice_id=voice_id,
        translation_engine=translation_engine,
        dub_mode=dub_mode,
        sub_bg_box=sub_bg_box,
    )
    return {"status": "success", "item": item.model_dump()}


@app.get("/api/dubbing/file/{filename:path}")
def serve_dubbed_file(filename: str):
    """Stream or download rendered video or SRT file."""
    dubbed_dir = DEFAULT_DOWNLOAD_DIR / "dubbed"
    file_path = (dubbed_dir / filename).resolve()
    # Path traversal protection
    if not str(file_path).startswith(str(dubbed_dir.resolve())):
        raise HTTPException(status_code=403, detail="Forbidden file access")
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    media_type = "video/mp4" if file_path.suffix.lower() == ".mp4" else "text/plain"
    return FileResponse(file_path, media_type=media_type, filename=file_path.name)


@app.post("/api/open-dubbed")
def open_dubbed_folder():
    """Open the dubbed output folder in OS File Explorer."""
    dubbed_dir = DEFAULT_DOWNLOAD_DIR / "dubbed"
    dubbed_dir.mkdir(parents=True, exist_ok=True)
    folder_str = str(dubbed_dir)
    try:
        if sys.platform == "win32":
            os.startfile(folder_str)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder_str])
        else:
            subprocess.Popen(["xdg-open", folder_str])
        return {"status": "success", "folder": folder_str}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to open directory: {e}")



# -------------------------------------------------------------
# LEGACY PIPELINE ENDPOINTS (Preserved for 100% Contract Protection)
# -------------------------------------------------------------

@app.get("/favicon.ico")
def get_favicon():
    """Return empty 204 No Content for favicon to prevent 404 in browser console."""
    return Response(status_code=204)


@app.get("/api/health")
def get_health():
    """Health check and runtime status report."""
    return {
        "status": "healthy",
        "service": "cvvf-control-center",
        "version": "1.0.0",
        "port": 3080,
        "isolated_namespace": "cvvf",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_videos_tracked": catalog_db.get_catalog_statistics()["total_discovered"],
    }


@app.get("/api/budget")
def get_budget():
    """Cost tracking and circuit breaker status."""
    return BUDGET_STATE


@app.get("/api/audit-logs")
def get_audit_logs():
    """Operational audit trail."""
    return AUDIT_LOGS


@app.get("/api/videos")
def list_videos(
    platform: Optional[str] = None,
    rights_status: Optional[str] = None,
    processing_status: Optional[str] = None,
):
    """List tracked videos with optional filters."""
    items = dedup_store.get_all()
    results = []
    for it in items:
        if platform and it.source_platform.lower() != platform.lower():
            continue
        if rights_status and it.rights_status.value != rights_status:
            continue
        if processing_status and it.processing_status.value != processing_status:
            continue
        scored = viral_scorer.score_video(it)
        d = it.model_dump()
        d["scored"] = scored.model_dump()
        results.append(d)

    return {"total": len(results), "videos": results}


@app.get("/api/videos/{dedup_key:path}")
def get_video_detail(dedup_key: str):
    """Retrieve full metadata, scoring, and lifecycle detail for a video."""
    item = dedup_store.get(dedup_key)
    if not item:
        raise HTTPException(status_code=404, detail="Video not found")

    scored = viral_scorer.score_video(item)
    return {
        "video": item.model_dump(),
        "scored": scored.model_dump(),
    }


@app.post("/api/discovery/trigger")
def trigger_discovery(req: DiscoveryTriggerRequest):
    """Trigger video discovery run."""
    log_operation("DISCOVERY_RUN", req.platform, "STARTED")
    try:
        res = discovery_service.discover_trending(
            platform_name=req.platform,
            page=req.page,
            page_size=req.page_size,
            dry_run=req.dry_run,
        )
        log_operation(
            "DISCOVERY_RUN",
            req.platform,
            "COMPLETED",
            f"Fetched: {res.total_fetched}, New: {res.new_unique_added}, Dupes: {res.duplicates_filtered}",
        )
        return {
            "total_fetched": res.total_fetched,
            "new_unique_added": res.new_unique_added,
            "duplicates_filtered": res.duplicates_filtered,
            "errors": res.errors,
        }
    except Exception as e:
        log_operation("DISCOVERY_RUN", req.platform, "FAILED", str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/videos/{dedup_key:path}/approve")
def approve_video_rights(dedup_key: str, req: Optional[ApprovalRequest] = None):
    item = dedup_store.get(dedup_key)
    if not item:
        raise HTTPException(status_code=404, detail="Video not found")

    item.rights_status = RightsStatus.APPROVED_BY_USER
    item.processing_status = ProcessingStatus.APPROVED_FOR_PUBLISH
    dedup_store.add(item)
    log_operation("RIGHTS_APPROVAL", dedup_key, "APPROVED", req.notes if req else "User manual approval")
    return {"status": "success", "message": "Video rights successfully approved"}


@app.post("/api/videos/{dedup_key:path}/reject")
def reject_video(dedup_key: str, req: Optional[ApprovalRequest] = None):
    item = dedup_store.get(dedup_key)
    if not item:
        raise HTTPException(status_code=404, detail="Video not found")

    item.rights_status = RightsStatus.REJECTED
    item.processing_status = ProcessingStatus.FILTERED_OUT
    dedup_store.add(item)
    log_operation("RIGHTS_APPROVAL", dedup_key, "REJECTED", req.notes if req else "User manual rejection")
    return {"status": "success", "message": "Video rejected"}


@app.post("/api/videos/{dedup_key:path}/process-all")
def process_full_pipeline(dedup_key: str):
    item = dedup_store.get(dedup_key)
    if not item:
        raise HTTPException(status_code=404, detail="Video not found")

    if item.rights_status != RightsStatus.APPROVED_BY_USER:
        raise HTTPException(
            status_code=400,
            detail="Human review required: Video rights must be APPROVED_BY_USER before full processing",
        )

    log_operation("PIPELINE_RUN", dedup_key, "STARTED")

    audio_path = Path("fixtures/audio/sample_chinese_audio.wav")
    if not audio_path.exists():
        audio_path.parent.mkdir(parents=True, exist_ok=True)
        audio_path.write_bytes(
            b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"
        )

    sub_doc, sub_report, srt_content = subtitle_service.process_audio(
        audio_path=audio_path,
        item_id=item.id,
        dedup_key=item.dedup_key,
    )

    dub_res = dubbing_service.dub_video(
        subtitle_doc=sub_doc,
        original_audio_path=audio_path,
        output_dir=DATA_DIR / "output" / "dubbing",
    )

    sample_video = Path("fixtures/sample_videos/demo_video.mp4")
    if not sample_video.exists():
        from scripts.run_render import ensure_sample_video
        ensure_sample_video(sample_video)

    srt_file = DATA_DIR / "output" / f"sub_{item.id}.srt"
    srt_file.write_text(srt_content, encoding="utf-8")

    render_out = DATA_DIR / "output" / "rendered"
    render_res = render_worker.render_dubbed_vietsub(
        source_video_path=sample_video,
        dubbed_audio_path=Path(dub_res.mixed_audio_path),
        srt_path=srt_file,
        output_dir=render_out,
        item_id=item.id,
        dedup_key=item.dedup_key,
    )

    item.processing_status = ProcessingStatus.RENDERED
    dedup_store.add(item)
    log_operation("PIPELINE_RUN", dedup_key, "COMPLETED", f"Rendered: {render_res.output_video_path}")

    return {
        "status": "success",
        "item_id": item.id,
        "processing_status": item.processing_status.value,
        "subtitles_count": len(sub_doc.segments),
        "dubbed_audio": dub_res.mixed_audio_path,
        "rendered_video": render_res.output_video_path,
        "qc_passed": render_res.qc_inspection.is_valid,
    }


# Gemini AI Settings Endpoints
class GeminiSettingsRequest(BaseModel):
    api_key: Optional[str] = None
    model: str = "gemini-flash-latest"
    optimize_for_tts: bool = True
    clear_key: bool = False


@app.get("/api/settings/gemini")
def get_gemini_settings_endpoint():
    """Return masked Gemini API settings."""
    cfg = load_gemini_settings()
    key = cfg["gemini_api_key"]
    masked = ""
    if key:
        masked = f"{key[:4]}...{key[-4:]}" if len(key) > 8 else "****"
    return {
        "has_api_key": bool(key),
        "masked_key": masked,
        "gemini_model": cfg["gemini_model"],
        "gemini_optimize_for_tts": cfg["gemini_optimize_for_tts"],
    }


@app.post("/api/settings/gemini")
def save_gemini_settings_endpoint(req: GeminiSettingsRequest):
    """Save Gemini API key & preferences to data/settings.json."""
    current = load_gemini_settings()
    if req.clear_key:
        new_key = ""
    elif req.api_key is not None and req.api_key.strip() and "..." not in req.api_key:
        new_key = req.api_key.strip()
    else:
        new_key = current["gemini_api_key"]

    saved = save_gemini_settings(
        api_key=new_key,
        model=req.model,
        optimize_for_tts=req.optimize_for_tts,
    )
    key = saved["gemini_api_key"]
    masked = (f"{key[:4]}...{key[-4:]}" if len(key) > 8 else "****") if key else ""
    log_operation("GEMINI_SETTINGS", "gemini", "UPDATED", f"model={saved['gemini_model']}, has_key={bool(key)}")
    return {
        "status": "success",
        "has_api_key": bool(key),
        "masked_key": masked,
        "gemini_model": saved["gemini_model"],
        "gemini_optimize_for_tts": saved["gemini_optimize_for_tts"],
    }


@app.post("/api/settings/gemini/test")
def test_gemini_settings_endpoint(req: GeminiSettingsRequest):
    """Test Gemini API connectivity with supplied or saved API key."""
    current = load_gemini_settings()
    key = (
        req.api_key.strip()
        if req.api_key and req.api_key.strip() and "..." not in req.api_key
        else current["gemini_api_key"]
    )
    if not key:
        raise HTTPException(status_code=400, detail="Vui lòng nhập Gemini API Key trước khi kiểm tra.")

    adapter = GeminiTranslationAdapter(
        api_key=key,
        model_name=req.model,
        optimize_for_tts=req.optimize_for_tts,
    )
    try:
        res = adapter.test_connection()
        return {"status": "success", **res}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Kết nối Gemini thất bại: {exc}")


# Mount Static Frontend UI
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def serve_dashboard():
        index_file = STATIC_DIR / "index.html"
        if index_file.exists():
            return FileResponse(index_file)
        return {"message": "CVVF Discovery & Download API is running. UI not found."}
