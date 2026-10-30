"""PyVideoTrans CLI Bridge Adapter.

Integrates with the external pyvideotrans installation at D:\\KINH KOANH\\china_video\\pyvideotrans
to leverage its complete subtitle translation engines (Microsoft, DeepSeek, Gemini, ChatGPT, Local LLM).
"""

import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile
from typing import List, Optional

from src.subtitle.adapters.base_translator import BaseTranslationAdapter
from src.subtitle.adapters.drama_translator import DramaTranslationAdapter
from src.subtitle.models import SubtitleSegment, TranscriptSegment
from src.subtitle.srt_engine import SRTEngine

logger = logging.getLogger(__name__)

PYVIDEOTRANS_DIR = Path(r"D:\KINH KOANH\china_video\pyvideotrans")
PYVIDEOTRANS_CLI = PYVIDEOTRANS_DIR / "cli.py"
PYVIDEOTRANS_PYTHON = PYVIDEOTRANS_DIR / ".venv" / "Scripts" / "python.exe"
PYVIDEOTRANS_PARAMS = PYVIDEOTRANS_DIR / "videotrans" / "params.json"


class PyVideoTransBridge(BaseTranslationAdapter):
    """Translation adapter bridging directly into the local pyvideotrans tool."""

    def __init__(
        self,
        translate_type: int = 1,  # 1 = Microsoft Translate, 6 = Gemini, 5 = DeepSeek
        target_lang: str = "vi",
        timeout_seconds: int = 60,
    ):
        super().__init__(model_name=f"pyvideotrans-bridge-type-{translate_type}")
        self.translate_type = translate_type
        self.target_lang = target_lang
        self.timeout_seconds = timeout_seconds
        self.srt_engine = SRTEngine()
        self._fallback_drama = DramaTranslationAdapter()

    @staticmethod
    def is_available() -> bool:
        """Check if external pyvideotrans environment is operational."""
        return PYVIDEOTRANS_CLI.exists() and PYVIDEOTRANS_PYTHON.exists()

    def translate_segments(
        self,
        transcript_segments: List[TranscriptSegment],
    ) -> List[SubtitleSegment]:
        """Translate segments by calling pyvideotrans cli.py --task sts."""
        if not transcript_segments:
            return []

        if not self.is_available():
            logger.warning(
                "pyvideotrans not found at expected path. Falling back to DramaTranslationAdapter."
            )
            return self._fallback_drama.translate_segments(transcript_segments)

        temp_dir = Path(tempfile.mkdtemp(prefix="cvvf_pvt_"))
        temp_input_srt = temp_dir / "input_zh.srt"
        temp_output_dir = temp_dir / "out"
        temp_output_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 1. Export input Chinese segments to standard SRT
            dummy_subtitles = [
                SubtitleSegment(
                    index=seg.index,
                    start_ms=seg.start_ms,
                    end_ms=seg.end_ms,
                    text_zh=seg.text_zh,
                    text_vi=seg.text_zh,
                )
                for seg in transcript_segments
            ]
            srt_content = self.srt_engine.export_srt(dummy_subtitles)
            temp_input_srt.write_text(srt_content, encoding="utf-8")

            # 2. Invoke pyvideotrans CLI
            cmd = [
                str(PYVIDEOTRANS_PYTHON),
                str(PYVIDEOTRANS_CLI),
                "--task",
                "sts",
                "--name",
                str(temp_input_srt),
                "--translate_type",
                str(self.translate_type),
                "--target_language_code",
                self.target_lang,
                "--output-dir",
                str(temp_output_dir),
                "--quiet",
            ]

            logger.info(
                f"Executing pyvideotrans CLI: {' '.join(cmd[:6])}... [translate_type={self.translate_type}]"
            )
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"

            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                env=env,
                timeout=self.timeout_seconds,
            )

            if proc.returncode != 0:
                logger.warning(
                    f"pyvideotrans CLI exited with code {proc.returncode}: {proc.stderr[:200]}"
                )
                return self._fallback_drama.translate_segments(transcript_segments)

            # 3. Locate output SRT file
            # pyvideotrans typically writes to <output-dir>/<name>.vi.srt or similar
            candidate_files = list(temp_output_dir.glob("*.srt")) + list(
                (PYVIDEOTRANS_DIR / "output").glob(f"**/{temp_input_srt.stem}*.srt")
            )

            vi_srt_path: Optional[Path] = None
            for f in candidate_files:
                if f.name.endswith(".vi.srt") or "vi" in f.name.lower():
                    vi_srt_path = f
                    break
            if not vi_srt_path and candidate_files:
                vi_srt_path = candidate_files[0]

            if not vi_srt_path or not vi_srt_path.exists():
                logger.warning("Could not find translated SRT from pyvideotrans. Using Drama fallback.")
                return self._fallback_drama.translate_segments(transcript_segments)

            # 4. Parse translated SRT back into SubtitleSegments
            translated_content = vi_srt_path.read_text(encoding="utf-8", errors="replace")
            parsed_segments = self.srt_engine.parse_srt(translated_content)

            # Merge with original Chinese segments
            results: List[SubtitleSegment] = []
            for i, orig in enumerate(transcript_segments):
                translated_text = orig.text_zh
                if i < len(parsed_segments):
                    translated_text = parsed_segments[i].text_vi

                results.append(
                    SubtitleSegment(
                        index=orig.index,
                        start_ms=orig.start_ms,
                        end_ms=orig.end_ms,
                        text_zh=orig.text_zh,
                        text_vi=translated_text or orig.text_zh,
                    )
                )

            return results
        except Exception as e:
            logger.error(f"Error during pyvideotrans translation: {e}; falling back to Drama adapter.")
            return self._fallback_drama.translate_segments(transcript_segments)
        finally:
            # Clean up temp directory
            try:
                for p in temp_dir.glob("**/*"):
                    if p.is_file():
                        p.unlink()
                for p in temp_dir.iterdir():
                    if p.is_dir():
                        p.rmdir()
                temp_dir.rmdir()
            except Exception:
                pass

