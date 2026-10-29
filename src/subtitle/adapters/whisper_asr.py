"""Faster-Whisper Chinese Automatic Speech Recognition (ASR) Adapter."""

import logging
from pathlib import Path
from typing import List, Optional

from src.core.exceptions import CVVFError
from src.subtitle.adapters.base_asr import BaseASRAdapter
from src.subtitle.models import TranscriptSegment

logger = logging.getLogger(__name__)


class WhisperASRAdapter(BaseASRAdapter):
    """Local, offline Chinese speech recognition using faster-whisper.
    
    Features:
    - CPU/GPU int8 quantized inference (fast, low memory footprint).
    - VAD (Voice Activity Detection) filter to eliminate silent pauses.
    - Automatic millisecond timestamping for subtitle synchronization.
    - Lazy model initialization.
    """

    def __init__(
        self,
        model_name: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
        download_root: Optional[Path] = None,
    ):
        super().__init__(model_name=f"whisper-{model_name}")
        self.model_size = model_name
        self.device = device
        self.compute_type = compute_type
        self.download_root = download_root or Path("data/cache/models")
        self._model = None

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
                vad_parameters=dict(min_silence_duration_ms=400),
            )

            transcript_segments: List[TranscriptSegment] = []
            idx = 1
            for seg in segments:
                text = seg.text.strip()
                if not text:
                    continue

                start_ms = max(0, int(round(seg.start * 1000)))
                end_ms = max(start_ms + 200, int(round(seg.end * 1000)))
                confidence = None
                if hasattr(seg, "avg_logprob") and seg.avg_logprob is not None:
                    # Map logprob ~ [-1.0, 0.0] to [0.0, 1.0] approx
                    confidence = round(min(1.0, max(0.0, 1.0 + seg.avg_logprob / 2.0)), 2)

                transcript_segments.append(
                    TranscriptSegment(
                        index=idx,
                        start_ms=start_ms,
                        end_ms=end_ms,
                        text_zh=text,
                        confidence=confidence,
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

