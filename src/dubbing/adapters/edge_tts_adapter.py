"""Edge TTS Adapter synthesizing Vietnamese natural neural voices with fallback protection."""

import asyncio
import logging
from pathlib import Path
import subprocess

import edge_tts

from src.core.exceptions import CVVFError
from src.dubbing.adapters.base_tts import BaseTTSAdapter
from src.dubbing.models import VoiceProfile

logger = logging.getLogger(__name__)


class EdgeTTSAdapter(BaseTTSAdapter):
    """Synthesizes high-quality Vietnamese speech using Microsoft Edge Neural TTS.
    
    Features:
    - High fidelity Vietnamese neural voices (vi-VN-HoaiMyNeural, vi-VN-NamMinhNeural).
    - Automatic 16kHz mono PCM WAV conversion via FFmpeg.
    - Fault-tolerant fallback: Generates soft pause placeholder on synthesis anomalies
      to prevent pipeline termination.
    """

    def __init__(self, provider_name: str = "edge-tts", ffmpeg_bin: str = "ffmpeg"):
        super().__init__(provider_name=provider_name)
        self.ffmpeg_bin = ffmpeg_bin

    def _generate_fallback_silence(self, output_path: Path, duration_sec: float = 1.5) -> Path:
        """Generate a small silent WAV file when EdgeTTS encounters unpronounceable tokens."""
        cmd = [
            self.ffmpeg_bin,
            "-y",
            "-f", "lavfi",
            "-i", f"anullsrc=r=16000:cl=mono",
            "-t", str(duration_sec),
            "-acodec", "pcm_s16le",
            str(output_path),
        ]
        subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        return output_path

    def synthesize(
        self,
        text: str,
        voice: VoiceProfile,
        output_path: Path,
    ) -> Path:
        """Synthesize Vietnamese text into WAV file."""
        if not text or not text.strip():
            # If text is empty, produce a brief silent placeholder
            return self._generate_fallback_silence(output_path, 1.0)

        clean_text = text.strip()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temp_mp3 = output_path.with_suffix(".temp.mp3")

        async def _synthesize():
            communicate = edge_tts.Communicate(text=clean_text, voice=voice.voice_id)
            await communicate.save(str(temp_mp3))

        try:
            # Run async edge-tts in sync context
            asyncio.run(_synthesize())
        except Exception as e:
            logger.warning(
                f"EdgeTTS synthesis failed for text '{clean_text[:30]}...': {e}. "
                f"Generating fallback audio to protect video pipeline."
            )
            return self._generate_fallback_silence(output_path, 1.5)

        # Convert MP3 to standard 16kHz mono PCM WAV via FFmpeg
        cmd = [
            self.ffmpeg_bin,
            "-y",
            "-i", str(temp_mp3),
            "-acodec", "pcm_s16le",
            "-ar", "16000",
            "-ac", "1",
            str(output_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")

        # Cleanup temp MP3
        if temp_mp3.exists():
            try:
                temp_mp3.unlink()
            except Exception:
                pass

        if res.returncode != 0 or not output_path.exists() or output_path.stat().st_size == 0:
            logger.warning(f"FFmpeg MP3 to WAV conversion issue: {res.stderr}. Using fallback silence.")
            return self._generate_fallback_silence(output_path, 1.5)

        return output_path
