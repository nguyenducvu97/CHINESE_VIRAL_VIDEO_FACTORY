"""Faster-Whisper Chinese Automatic Speech Recognition (ASR) Adapter."""

import logging
import os
from pathlib import Path
from typing import List, Optional

from src.core.exceptions import CVVFError
from src.subtitle.adapters.base_asr import BaseASRAdapter
from src.subtitle.models import TranscriptSegment

logger = logging.getLogger(__name__)

# Path to local high-precision large-v3-turbo model installed with pyvideotrans
PYVIDEOTRANS_LARGE_TURBO_DIR = Path(
    r"D:\KINH KOANH\china_video\pyvideotrans\models\models--mobiuslabsgmbh--faster-whisper-large-v3-turbo"
)

# Contextual acoustic prompt optimized for Chinese viral videos, short dramas, and comedy
DRAMA_INITIAL_PROMPT = "以下是中文短剧、日常对话与剧情解说，请准确识别中文并保留完整对话标点符号。"


class WhisperASRAdapter(BaseASRAdapter):
    """Local, offline Chinese speech recognition using faster-whisper.
    
    Features:
    - Auto-detection of local high-precision large-v3-turbo model (from pyvideotrans).
    - CPU/GPU int8 quantized inference (fast, low memory footprint).
    - Anti-hallucination settings: condition_on_previous_text=False & repetition_penalty=1.15.
    - VAD (Voice Activity Detection) filter with tuned silence duration.
    - Non-speech noise token filtering (eliminates hallucinated [哭], (笑), etc.).
    - Automatic millisecond timestamping for subtitle synchronization.
    - Lazy model initialization.
    """

    def __init__(
        self,
        model_name: str = "auto",
        device: str = "cpu",
        compute_type: str = "int8",
        download_root: Optional[Path] = None,
        initial_prompt: Optional[str] = None,
        beam_size: int = 5,
    ):
        # Automatically prioritize local high-precision large-v3-turbo model if available
        if PYVIDEOTRANS_LARGE_TURBO_DIR.exists() and model_name in ("auto", "base", "large-v3-turbo", "pyvideotrans"):
            resolved_model = str(PYVIDEOTRANS_LARGE_TURBO_DIR)
            display_name = "whisper-large-v3-turbo (pyvideotrans local)"
        elif model_name == "auto":
            resolved_model = "base"
            display_name = "whisper-base"
        else:
            resolved_model = model_name
            display_name = f"whisper-{model_name}"

        super().__init__(model_name=display_name)
        self.model_size = resolved_model
        self.device = device
        self.compute_type = compute_type
        self.download_root = download_root or Path("data/cache/models")
        self.initial_prompt = initial_prompt or DRAMA_INITIAL_PROMPT
        self.beam_size = beam_size
        self._model = None

    @staticmethod
    def _is_noise_token(text: str) -> bool:
        """Filter out non-dialogue hallucinated annotations like [哭], (笑声), [音乐]."""
        import re
        clean = re.sub(r"[\[\(\（【].*?[\]\)\）】]", "", text).strip()
        if not clean:
            return True
        if clean in ("哭", "笑", "掌声", "音乐", "哼", "叹气", "咳嗽", "喘气", "哈", "哈哈", "呜"):
            return True
        return False

    def _get_model(self):
        """Lazy load Whisper model."""
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
                logger.info(
                    f"Loading Faster-Whisper model '{self.model_size}' "
                    f"on {self.device} ({self.compute_type})..."
                )
                self.download_root.mkdir(parents=True, exist_ok=True)
                self._model = WhisperModel(
                    self.model_size,
                    device=self.device,
                    compute_type=self.compute_type,
                    download_root=str(self.download_root),
                )
            except Exception as e:
                logger.error(f"Failed to load WhisperModel '{self.model_size}': {e}")
                raise CVVFError(f"Could not initialize Whisper ASR model: {e}")
        return self._model

    def transcribe(self, audio_path: Path) -> List[TranscriptSegment]:
        """Transcribe Chinese audio file into timestamped segments."""
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio file for transcription not found: {audio_path}")

        model = self._get_model()

        logger.info(f"Transcribing audio with faster-whisper: {audio_path}")
        try:
            segments, info = model.transcribe(
                str(audio_path),
                language="zh",
                vad_filter=True,
                vad_parameters=dict(
                    min_silence_duration_ms=250,
                    min_speech_duration_ms=80,
                    threshold=0.10,
                    speech_pad_ms=250,
                ),
                condition_on_previous_text=False,
                repetition_penalty=1.15,
                no_speech_threshold=0.85,
                compression_ratio_threshold=2.4,
                initial_prompt=self.initial_prompt,
                word_timestamps=True,
                beam_size=self.beam_size,
            )

            raw_segments = list(segments)
            chunks = []
            import re

            for seg in raw_segments:
                text = seg.text.strip()
                if not text or self._is_noise_token(text):
                    continue

                dur = seg.end - seg.start
                # Natural short segments (<= 4.5s) are preserved as is
                if dur <= 4.5:
                    chunks.append({"start": seg.start, "end": seg.end, "text": text})
                else:
                    # For longer passages, segment along word timestamps & pauses
                    if hasattr(seg, "words") and seg.words:
                        curr = []
                        for w in seg.words:
                            w_str = w.word.strip()
                            if not w_str:
                                continue
                            if curr:
                                c_dur = curr[-1].end - curr[0].start
                                pause = w.start - curr[-1].end
                                has_punc = bool(re.search(r"[，。！？,\.!?]$", curr[-1].word.strip()))
                                if pause >= 0.4 or (has_punc and c_dur >= 1.0) or c_dur >= 3.5:
                                    t = "".join([x.word for x in curr]).strip()
                                    cleaned = re.sub(r"^[，。！？,\.!\s]+|[，。！？,\.!\s]+$", "", t)
                                    if cleaned and not self._is_noise_token(cleaned):
                                        chunks.append({"start": curr[0].start, "end": curr[-1].end, "text": cleaned})
                                    curr = []
                            curr.append(w)
                        if curr:
                            t = "".join([x.word for x in curr]).strip()
                            cleaned = re.sub(r"^[，。！？,\.!\s]+|[，。！？,\.!\s]+$", "", t)
                            if cleaned and not self._is_noise_token(cleaned):
                                chunks.append({"start": curr[0].start, "end": curr[-1].end, "text": cleaned})
                    else:
                        chunks.append({"start": seg.start, "end": seg.end, "text": text})

            # Sort chunks by start time and sanitize overlaps to ensure zero collisions
            chunks.sort(key=lambda c: c["start"])
            sanitized_chunks = []
            for c in chunks:
                if not c["text"].strip():
                    continue
                start_sec = max(0.0, c["start"])
                end_sec = max(start_sec + 0.2, c["end"])
                if sanitized_chunks:
                    prev = sanitized_chunks[-1]
                    if start_sec < prev["end"]:
                        prev["end"] = max(prev["start"] + 0.1, start_sec - 0.02)
                sanitized_chunks.append({"start": start_sec, "end": end_sec, "text": c["text"].strip()})

            # Bridge micro-gaps (< 80ms) between adjacent spoken phrases without altering real timestamps
            for i in range(len(sanitized_chunks) - 1):
                curr_c = sanitized_chunks[i]
                next_start = sanitized_chunks[i + 1]["start"]
                gap = next_start - curr_c["end"]
                if 0.01 < gap <= 0.08:
                    curr_c["end"] = next_start - 0.01

            transcript_segments: List[TranscriptSegment] = []
            idx = 1
            for c in sanitized_chunks:
                start_ms = max(0, int(round(c["start"] * 1000)))
                end_ms = max(start_ms + 200, int(round(c["end"] * 1000)))
                transcript_segments.append(
                    TranscriptSegment(
                        index=idx,
                        start_ms=start_ms,
                        end_ms=end_ms,
                        text_zh=c["text"],
                        confidence=0.95,
                    )
                )
                idx += 1

            logger.info(
                f"Transcription complete: {len(transcript_segments)} segments "
                f"(Language: {info.language}, prob: {info.language_probability:.2f})"
            )
            return transcript_segments
        except Exception as e:
            logger.error(f"Whisper transcription failed on {audio_path}: {e}")
            raise CVVFError(f"Transcription failed: {e}")
        except Exception as e:
            logger.error(f"Whisper transcription failed on {audio_path}: {e}")
            raise CVVFError(f"Transcription failed: {e}")

