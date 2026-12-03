"""Batch Vietsub & Dubbing Orchestrator and Queue Manager.

Coordinates end-to-end execution:
Demuxing -> Whisper ASR -> Google Translate -> SRT Generation -> Edge-TTS Synthesis ->
Tempo Alignment -> Audio Ducking & Mixing -> FFmpeg Video Rendering -> Catalog DB Update.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import threading
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel, Field

from src.core.exceptions import CVVFError
from src.discovery.db import ProcessStatus, VideoCatalogDB
from src.downloader.queue_manager import sanitize_filename
from src.dubbing.adapters.base_tts import BaseTTSAdapter
from src.dubbing.adapters.edge_tts_adapter import EdgeTTSAdapter
from src.dubbing.audio_mixer import AudioMixer
from src.dubbing.models import VoiceGender, VoiceProfile
from src.dubbing.tempo_aligner import SpeechTempoAligner
from src.rendering.ffmpeg_worker import FFmpegRenderWorker
from src.subtitle.adapters.base_asr import BaseASRAdapter
from src.subtitle.adapters.base_translator import BaseTranslationAdapter
from src.subtitle.adapters.drama_translator import DramaTranslationAdapter
from src.subtitle.adapters.gemini_translator import GeminiTranslationAdapter
from src.subtitle.adapters.google_translate_adapter import GoogleTranslateAdapter
from src.subtitle.adapters.pyvideotrans_bridge import PyVideoTransBridge
from src.subtitle.adapters.whisper_asr import WhisperASRAdapter
from src.subtitle.demuxer import AudioDemuxer
from src.subtitle.models import SubtitleDocument
from src.subtitle.srt_engine import SRTEngine

logger = logging.getLogger(__name__)

SUPPORTED_VOICES = [
    {
        "id": "vi-VN-HoaiMyNeural",
        "name": "Hoài My (Nữ nhẹ nhàng, truyền cảm)",
        "gender": "female",
        "description": "Giọng nữ miền Bắc tự nhiên, phù hợp phim tình cảm, đời sống, review.",
    },
    {
        "id": "vi-VN-NamMinhNeural",
        "name": "Nam Minh (Nam trầm ấm, chuẩn phim)",
        "gender": "male",
        "description": "Giọng nam miền Bắc trầm ấm, phù hợp phim hành động, tài liệu, kể chuyện.",
    },
]

SUPPORTED_TRANSLATION_ENGINES = [
    {
        "id": "gemini",
        "name": "✨ Gemini AI (Ngữ cảnh toàn phim, văn nói bản địa)",
        "description": "Dịch thông minh theo ngữ cảnh toàn video bằng Google Gemini API (cần nhập API Key), giữ nhất quán xưng hô và tối ưu văn nói cho lồng tiếng.",
    },
    {
        "id": "drama_ai",
        "name": "🎬 AI Dịch Phim Kịch Tính (Khuyên dùng - Chuẩn rạp, mượt mà, cảm xúc)",
        "description": "Dịch theo ngữ cảnh phim, xử lý thành ngữ/tiếng lóng (cân lạng, trả giá, lật kèo), câu cú tự nhiên như người Việt lồng tiếng rạp.",
    },
    {
        "id": "pyvideotrans",
        "name": "🚀 PyVideoTrans Bridge (Dùng trực tiếp tool china_video)",
        "description": "Gọi trực tiếp cli.py của pyvideotrans tại D:\\KINH KOANH\\china_video\\pyvideotrans với cấu hình đã lưu.",
    },
    {
        "id": "microsoft",
        "name": "🌐 Microsoft Edge Translator (Miễn phí, tốc độ cao)",
        "description": "Dịch trực tiếp qua endpoint Microsoft Edge không giới hạn, dịch sát nghĩa gốc.",
    },
    {
        "id": "google",
        "name": "📄 Google Translate (Dịch máy cơ bản)",
        "description": "Dịch từng câu tiêu chuẩn qua Google Translate.",
    },
]


class BatchProcessItem(BaseModel):
    """Model tracking single video processing state."""
    dedup_key: str
    item_id: str
    title: str
    translated_title: Optional[str] = None
    source_video_path: str
    voice_id: str = "vi-VN-HoaiMyNeural"
    translation_engine: str = "drama_ai"
    dub_mode: str = "both"  # "both", "vietsub_only", "dub_only"
    hardsub: bool = True
    sub_bg_box: bool = True
    ducking_volume: float = 0.15
    status: str = ProcessStatus.QUEUED
    step: str = "idle"
    progress: int = 0
    error_message: Optional[str] = None
    srt_path: Optional[str] = None
    dubbed_video_path: Optional[str] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None


class BatchDubbingManager:
    """Manages background batch processing for Vietsub + Dubbing."""

    def __init__(
        self,
        catalog_db: Optional[VideoCatalogDB] = None,
        asr_adapter: Optional[BaseASRAdapter] = None,
        translation_adapter: Optional[BaseTranslationAdapter] = None,
        tts_adapter: Optional[BaseTTSAdapter] = None,
        output_dir: Optional[Path] = None,
        max_workers: int = 1,
    ):
        self.catalog_db = catalog_db or VideoCatalogDB()
        self.asr = asr_adapter or WhisperASRAdapter(model_name="base")
        self.asr = asr_adapter or WhisperASRAdapter(model_name="auto")
        self.translator = translation_adapter or DramaTranslationAdapter()
        self.tts = tts_adapter or EdgeTTSAdapter()
        self.demuxer = AudioDemuxer()
        self.srt_engine = SRTEngine()
        self.aligner = SpeechTempoAligner()
        self.mixer = AudioMixer()
        self.render_worker = FFmpegRenderWorker()

        self.output_dir = output_dir or (
            Path(__file__).resolve().parent.parent.parent / "downloads" / "dubbed"
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self._queue: Dict[str, BatchProcessItem] = {}
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="dubbing_worker")
        self._is_active = True

    def _get_translator(self, engine_id: str) -> BaseTranslationAdapter:
        """Resolve translation adapter based on chosen engine."""
        if engine_id == "gemini":
            return GeminiTranslationAdapter()
        elif engine_id == "pyvideotrans" and PyVideoTransBridge.is_available():
            return PyVideoTransBridge()
        elif engine_id == "microsoft":
            return DramaTranslationAdapter(use_post_processing=False)
        elif engine_id == "google":
            return GoogleTranslateAdapter()
        elif engine_id == "drama_ai":
            return DramaTranslationAdapter(use_post_processing=True)
        return self.translator

    def enqueue_video(
        self,
        dedup_key: str,
        voice_id: str = "vi-VN-HoaiMyNeural",
        translation_engine: str = "drama_ai",
        dub_mode: str = "both",
        hardsub: bool = True,
        sub_bg_box: bool = True,
        ducking_volume: float = 0.15,
    ) -> BatchProcessItem:
        """Enqueue a downloaded video for Vietsub + Dubbing processing."""
        record = self.catalog_db.get_by_dedup_key(dedup_key)
        if not record:
            raise CVVFError(f"Video with key '{dedup_key}' not found in database.")

        video_path = record.get("downloaded_file_path")
        if not video_path or not os.path.exists(video_path) or os.path.getsize(video_path) == 0:
            raise CVVFError(f"Downloaded video file not found on disk for key '{dedup_key}'.")

        with self._lock:
            existing = self._queue.get(dedup_key)
            if existing and existing.status in (ProcessStatus.PROCESSING, ProcessStatus.QUEUED):
                return existing

            item = BatchProcessItem(
                dedup_key=dedup_key,
                item_id=record.get("source_item_id") or dedup_key,
                title=record.get("original_title", "Untitled Video"),
                translated_title=record.get("translated_title"),
                source_video_path=video_path,
                voice_id=voice_id,
                translation_engine=translation_engine,
                dub_mode=dub_mode,
                hardsub=hardsub,
                sub_bg_box=sub_bg_box,
                ducking_volume=ducking_volume,
                status=ProcessStatus.QUEUED,
                step="queued",
                progress=0,
            )
            self._queue[dedup_key] = item
            self.catalog_db.update_processing_status(
                dedup_key=dedup_key,
                status=ProcessStatus.QUEUED,
                step="queued",
                progress=0,
            )

        self._executor.submit(self._process_single_video, item)
        return item

    def enqueue_batch(
        self,
        dedup_keys: List[str],
        voice_id: str = "vi-VN-HoaiMyNeural",
        translation_engine: str = "drama_ai",
        dub_mode: str = "both",
        hardsub: bool = True,
        sub_bg_box: bool = True,
        ducking_volume: float = 0.15,
    ) -> List[BatchProcessItem]:
        """Enqueue multiple videos for batch processing."""
        results = []
        for key in dedup_keys:
            try:
                item = self.enqueue_video(
                    dedup_key=key,
                    voice_id=voice_id,
                    translation_engine=translation_engine,
                    dub_mode=dub_mode,
                    hardsub=hardsub,
                    sub_bg_box=sub_bg_box,
                    ducking_volume=ducking_volume,
                )
                results.append(item)
            except Exception as e:
                logger.error(f"Failed to enqueue video {key}: {e}")
        return results

    def _update_step(
        self,
        item: BatchProcessItem,
        status: str,
        step: str,
        progress: int,
        error: Optional[str] = None,
    ):
        """Update state both in-memory and in SQLite database."""
        with self._lock:
            item.status = status
            item.step = step
            item.progress = progress
            item.error_message = error
            if status == ProcessStatus.COMPLETED:
                item.completed_at = datetime.now(timezone.utc).isoformat()

        self.catalog_db.update_processing_status(
            dedup_key=item.dedup_key,
            status=status,
            step=step,
            progress=progress,
            error=error,
        )

    def _process_single_video(self, item: BatchProcessItem):
        """Full pipeline execution for a single video."""
        logger.info(f"Starting Vietsub + Dubbing pipeline for: {item.title} ({item.dedup_key})")
        source_path = Path(item.source_video_path)
        temp_work_dir = Path("data/cache/process") / item.item_id
        temp_work_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 1. DEMUXING (Extract Audio to 16kHz mono WAV)
            self._update_step(item, ProcessStatus.PROCESSING, "demuxing", 15)
            extracted_wav = temp_work_dir / f"{item.item_id}_audio.wav"
            wav_path = self.demuxer.extract_audio(
                video_path=source_path,
                output_audio_path=extracted_wav,
            )

            # 2. TRANSCRIBING (Whisper ASR)
            self._update_step(item, ProcessStatus.PROCESSING, "transcribing", 35)
            transcript_segments = self.asr.transcribe(wav_path)
            if not transcript_segments:
                logger.warning(f"No speech detected in {item.title}. Handling music/silent video.")
                effective_title = item.translated_title or item.title
                clean_title = sanitize_filename(effective_title)
                output_stem = f"{clean_title}_{item.item_id}"
                empty_srt = self.output_dir / f"{output_stem}_vietsub.srt"
                empty_srt.parent.mkdir(parents=True, exist_ok=True)
                empty_srt.write_text("1\n00:00:01,000 --> 00:00:04,000\n[Nhạc nền / Không có lời thoại]\n", encoding="utf-8")
                item.srt_path = str(empty_srt)
                item.dubbed_video_path = str(source_path)
                self.catalog_db.record_processing_completed(item.dedup_key, str(empty_srt), str(source_path))
                self._update_step(item, ProcessStatus.COMPLETED, "done", 100)
                return

            # 3. TRANSLATING (Chinese -> Vietnamese with chosen engine)
            self._update_step(item, ProcessStatus.PROCESSING, "translating", 50)
            translator = self._get_translator(item.translation_engine)
            logger.info(f"Using translation adapter: {translator.model_name} for {item.title}")

            # Translate video title if not already translated
            if not item.translated_title:
                rec = self.catalog_db.get_by_dedup_key(item.dedup_key)
                if rec and rec.get("translated_title"):
                    item.translated_title = rec["translated_title"]

            if not item.translated_title and hasattr(translator, "translate_text"):
                try:
                    vi_title = translator.translate_text(item.title)
                    if vi_title:
                        item.translated_title = vi_title
                        self.catalog_db.update_translated_title(item.dedup_key, vi_title)
                except Exception as te:
                    logger.warning(f"Could not translate title for {item.title}: {te}")

            subtitle_segments = translator.translate_segments(transcript_segments)

            # Determine clean Vietnamese output stem for rendered video & subtitles
            effective_title = item.translated_title or item.title
            clean_title = sanitize_filename(effective_title)
            output_stem = f"{clean_title}_{item.item_id}"

            # 4. EXPORT SRT SUBTITLES
            srt_content = self.srt_engine.export_srt(subtitle_segments)
            srt_output_path = self.output_dir / f"{output_stem}_vietsub.srt"
            srt_output_path.parent.mkdir(parents=True, exist_ok=True)
            srt_output_path.write_text(srt_content, encoding="utf-8")
            item.srt_path = str(srt_output_path)

            # Build SubtitleDocument
            sub_doc = SubtitleDocument(
                item_id=item.item_id,
                dedup_key=item.dedup_key,
                audio_hash=str(wav_path.stat().st_mtime),
                asr_model=self.asr.model_name,
                translation_model=translator.model_name,
                segments=subtitle_segments,
            )

            # Mode 1: Chỉ Vietsub (Không lồng tiếng, giữ nguyên audio gốc)
            if item.dub_mode == "vietsub_only":
                self._update_step(item, ProcessStatus.PROCESSING, "rendering", 80)
                rendered = self.render_worker.render_vietsub(
                    source_video_path=source_path,
                    srt_path=srt_output_path,
                    output_dir=self.output_dir,
                    item_id=output_stem,
                    dedup_key=item.dedup_key,
                    hardsub=item.hardsub,
                    sub_bg_box=item.sub_bg_box,
                )
                item.dubbed_video_path = rendered.output_video_path
                self.catalog_db.record_processing_completed(
                    dedup_key=item.dedup_key,
                    srt_path=str(srt_output_path),
                    dubbed_video_path=rendered.output_video_path,
                )
                self._update_step(item, ProcessStatus.COMPLETED, "done", 100)
                logger.info(f"Vietsub-only finished successfully for: {item.title}")
                return

            # Mode 2 (Chỉ thuyết minh) & Mode 3 (Vietsub + Thuyết minh):
            # 5. TTS SYNTHESIS & 6. AUDIO MIXING
            self._update_step(item, ProcessStatus.PROCESSING, "tts_synthesizing", 65)
            voice_gender = (
                VoiceGender.MALE if "Nam" in item.voice_id else VoiceGender.FEMALE
            )
            voice_profile = VoiceProfile(
                voice_id=item.voice_id,
                gender=voice_gender,
                display_name=item.voice_id,
                provider="edge-tts",
            )

            # Create mixed dubbed audio with background ducking (default 15%)
            from src.dubbing.service import DubbingService
            dubbing_svc = DubbingService(
                tts_adapter=self.tts,
                aligner=self.aligner,
                mixer=self.mixer,
                cache_dir=Path("data/cache/tts"),
            )

            self._update_step(item, ProcessStatus.PROCESSING, "mixing", 80)
            dub_res = dubbing_svc.dub_video(
                subtitle_doc=sub_doc,
                original_audio_path=wav_path,
                output_dir=temp_work_dir,
                voice_profile=voice_profile,
                bgm_ducking_volume=item.ducking_volume,
            )

            # 7. VIDEO RENDERING (FFmpeg)
            self._update_step(item, ProcessStatus.PROCESSING, "rendering", 92)
            if item.dub_mode == "dub_only":
                # Dubbing only: clean video frame, no hardsub burned, audio replaced with ducked mix
                rendered = self.render_worker.render_dubbed_vietsub(
                    source_video_path=source_path,
                    dubbed_audio_path=Path(dub_res.mixed_audio_path),
                    output_dir=self.output_dir,
                    item_id=output_stem,
                    dedup_key=item.dedup_key,
                    srt_path=None,
                    hardsub=False,
                    sub_bg_box=False,
                )
            else:
                # Both: ducked voiceover + vietsub with background mask box
                rendered = self.render_worker.render_dubbed_vietsub(
                    source_video_path=source_path,
                    dubbed_audio_path=Path(dub_res.mixed_audio_path),
                    output_dir=self.output_dir,
                    item_id=output_stem,
                    dedup_key=item.dedup_key,
                    srt_path=srt_output_path,
                    hardsub=item.hardsub,
                    sub_bg_box=item.sub_bg_box,
                )

            item.dubbed_video_path = rendered.output_video_path
            self.catalog_db.record_processing_completed(
                dedup_key=item.dedup_key,
                srt_path=str(srt_output_path),
                dubbed_video_path=rendered.output_video_path,
            )
            self._update_step(item, ProcessStatus.COMPLETED, "done", 100)
            logger.info(f"Vietsub + Dubbing ({item.dub_mode}) finished successfully for: {item.title}")

        except Exception as e:
            logger.error(f"Error processing video {item.title}: {e}", exc_info=True)
            self._update_step(item, ProcessStatus.FAILED, "error", item.progress, error=str(e))

    def get_status(self, dedup_key: str) -> Optional[BatchProcessItem]:
        """Get status of an item."""
        with self._lock:
            return self._queue.get(dedup_key)

    def list_queue(self) -> List[Dict[str, Any]]:
        """Return all processing queue items and database history."""
        with self._lock:
            items = [item.model_dump() for item in self._queue.values()]
        return items

