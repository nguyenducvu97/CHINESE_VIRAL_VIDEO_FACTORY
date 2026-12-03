"""FFmpeg Render Worker: Preserves original visual frames and renders Vietsub & Dubbed variants."""

import logging
from pathlib import Path
import shutil
import subprocess
import time
from typing import Optional
import uuid

from src.core.exceptions import CVVFError
from src.rendering.models import RenderTaskResult, VideoVariantType
from src.rendering.qc_validator import VideoQCValidator

logger = logging.getLogger(__name__)

# Opaque background box style specifically engineered to completely mask Chinese hardsubs
BOX_MASK_STYLE = (
    "Fontname=Arial,Fontsize=18,Bold=1,"
    "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H00000000,"
    "BorderStyle=3,Outline=6,Shadow=0,MarginV=12,Alignment=2"
)

# Standard outline subtitle style without background mask box
STANDARD_OUTLINE_STYLE = (
    "Fontname=Arial,Fontsize=18,Bold=1,"
    "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H80000000,"
    "BorderStyle=1,Outline=2,Shadow=1,MarginV=20,Alignment=2"
)

# Portrait (9:16 vertical short video) styles — compact font so Vietsub fits cleanly without overflowing
PORTRAIT_BOX_MASK_STYLE = (
    "Fontname=Arial,Fontsize=13,Bold=1,"
    "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H00000000,"
    "BorderStyle=3,Outline=4,Shadow=0,MarginV=16,Alignment=2"
)

PORTRAIT_OUTLINE_STYLE = (
    "Fontname=Arial,Fontsize=13,Bold=1,"
    "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H80000000,"
    "BorderStyle=1,Outline=2,Shadow=1,MarginV=20,Alignment=2"
)


def _safe_replace_file(src_temp: Path, dst: Path) -> Path:
    """Safely replace destination file with temporary rendered file on Windows, handling locks."""
    if not dst.exists():
        src_temp.rename(dst)
        return dst

    # Try removing existing target (retry if locked by media player/browser)
    for _ in range(3):
        try:
            dst.unlink()
            src_temp.rename(dst)
            return dst
        except PermissionError:
            time.sleep(0.3)

    # Fallback to unique versioned file name if target remains locked
    versioned_dst = dst.parent / f"{dst.stem}_v2{dst.suffix}"
    try:
        if versioned_dst.exists():
            versioned_dst.unlink()
    except Exception:
        pass
    src_temp.rename(versioned_dst)
    logger.warning(f"Target file was locked; saved rendered output to {versioned_dst.name}")
    return versioned_dst


def escape_ffmpeg_filter_path(file_path: Path) -> str:
    """Escape Windows file paths for FFmpeg subtitle filter (colons and backslashes)."""
    clean_path = str(file_path.resolve()).replace("\\", "/")
    # Escape colon after drive letter: D:/... -> D\:/...
    if len(clean_path) > 1 and clean_path[1] == ":":
        clean_path = clean_path[0] + "\\:" + clean_path[2:]
    return clean_path


class FFmpegRenderWorker:
    """Worker responsible for rendering variants while guaranteeing 100% pixel preservation."""

    def __init__(self, ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe"):
        self.ffmpeg_bin = ffmpeg_bin
        self.qc = VideoQCValidator(ffprobe_bin=ffprobe_bin, ffmpeg_bin=ffmpeg_bin)

    def _get_subtitle_style(self, source_video_path: Path, sub_bg_box: bool) -> str:
        """Select landscape or portrait subtitle style based on video dimensions."""
        is_portrait = False
        try:
            info = self.qc.inspect_video(source_video_path)
            if info.width and info.height and info.width < info.height:
                is_portrait = True
        except Exception:
            pass
        if is_portrait:
            return PORTRAIT_BOX_MASK_STYLE if sub_bg_box else PORTRAIT_OUTLINE_STYLE
        return BOX_MASK_STYLE if sub_bg_box else STANDARD_OUTLINE_STYLE

    def export_original_preserved(
        self,
        source_video_path: Path,
        output_dir: Path,
        item_id: str,
        dedup_key: str,
    ) -> RenderTaskResult:
        """Create an immutable, preserved archive copy of the original source video."""
        if not source_video_path.exists():
            raise FileNotFoundError(f"Source video not found: {source_video_path}")

        output_dir.mkdir(parents=True, exist_ok=True)
        dest_path = output_dir / f"ORIGINAL_PRESERVED_{item_id}.mp4"

        # Prevent overwriting source if already in destination
        if source_video_path.resolve() != dest_path.resolve():
            shutil.copy2(source_video_path, dest_path)

        qc = self.qc.inspect_video(dest_path)

        return RenderTaskResult(
            item_id=item_id,
            dedup_key=dedup_key,
            variant_type=VideoVariantType.ORIGINAL_PRESERVED,
            output_video_path=str(dest_path),
            checksum_sha256=qc.checksum_sha256,
            qc_inspection=qc,
        )

    def render_vietsub(
        self,
        source_video_path: Path,
        srt_path: Path,
        output_dir: Path,
        item_id: str,
        dedup_key: str,
        hardsub: bool = False,
        sub_bg_box: bool = True,
    ) -> RenderTaskResult:
        """Render Vietsub MP4 variant.
        
        Args:
            source_video_path: Original video.
            srt_path: Subtitle SRT file.
            output_dir: Target directory.
            hardsub: When True, burns subtitles into video frames. When False, soft-muxes into MP4 stream.
            sub_bg_box: When True, renders solid black mask box behind text to cover original Chinese subtitles.
        """
        if not source_video_path.exists():
            raise FileNotFoundError(f"Source video not found: {source_video_path}")
        if not srt_path.exists():
            raise FileNotFoundError(f"Subtitle file not found: {srt_path}")

        output_dir.mkdir(parents=True, exist_ok=True)
        out_video = output_dir / f"VIETSUB_{item_id}.mp4"
        temp_out = output_dir / f"VIETSUB_{item_id}_tmp_{uuid.uuid4().hex[:6]}.mp4"

        if hardsub:
            # Burn-in subtitles while maintaining exact resolution and aspect ratio
            escaped_srt = escape_ffmpeg_filter_path(srt_path)
            style = self._get_subtitle_style(source_video_path, sub_bg_box)
            vf_filter = f"subtitles='{escaped_srt}':force_style='{style}'"
            cmd = [
                self.ffmpeg_bin, "-y",
                "-i", str(source_video_path),
                "-vf", vf_filter,
                "-c:v", "libx264", "-crf", "18", "-preset", "fast",
                "-c:a", "copy",
                str(temp_out),
            ]
        else:
            # Softsub mux: keeps 100% untouched video stream (-c:v copy)
            cmd = [
                self.ffmpeg_bin, "-y",
                "-i", str(source_video_path),
                "-i", str(srt_path),
                "-c:v", "copy",
                "-c:a", "copy",
                "-c:s", "mov_text",
                "-metadata:s:s:0", "language=vie",
                str(temp_out),
            ]

        logger.info(f"Rendering Vietsub video (hardsub={hardsub})...")
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            if temp_out.exists():
                try:
                    temp_out.unlink()
                except Exception:
                    pass
            raise CVVFError(f"Rendering Vietsub failed: {res.stderr}")

        out_video = _safe_replace_file(temp_out, out_video)
        qc = self.qc.inspect_video(out_video, source_video_path=source_video_path)

        return RenderTaskResult(
            item_id=item_id,
            dedup_key=dedup_key,
            variant_type=VideoVariantType.VIETSUB,
            output_video_path=str(out_video),
            checksum_sha256=qc.checksum_sha256,
            qc_inspection=qc,
        )

    def render_dubbed_vietsub(
        self,
        source_video_path: Path,
        dubbed_audio_path: Path,
        output_dir: Path,
        item_id: str,
        dedup_key: str,
        srt_path: Optional[Path] = None,
        hardsub: bool = False,
        sub_bg_box: bool = True,
    ) -> RenderTaskResult:
        """Render Dubbed + Vietsub variant with original video stream and mixed Vietnamese audio."""
        if not source_video_path.exists():
            raise FileNotFoundError(f"Source video not found: {source_video_path}")
        if not dubbed_audio_path.exists():
            raise FileNotFoundError(f"Dubbed audio not found: {dubbed_audio_path}")

        output_dir.mkdir(parents=True, exist_ok=True)
        is_dub_only = not (srt_path and srt_path.exists())
        prefix = "DUBBED" if is_dub_only else "DUBBED_VIETSUB"
        out_video = output_dir / f"{prefix}_{item_id}.mp4"
        temp_out = output_dir / f"{prefix}_{item_id}_tmp_{uuid.uuid4().hex[:6]}.mp4"

        inputs = ["-i", str(source_video_path), "-i", str(dubbed_audio_path)]
        maps = ["-map", "0:v:0", "-map", "1:a:0"]

        if srt_path and srt_path.exists():
            if hardsub:
                escaped_srt = escape_ffmpeg_filter_path(srt_path)
                style = self._get_subtitle_style(source_video_path, sub_bg_box)
                vf_filter = f"subtitles='{escaped_srt}':force_style='{style}'"
                cmd = [
                    self.ffmpeg_bin, "-y",
                    "-i", str(source_video_path),
                    "-i", str(dubbed_audio_path),
                    "-vf", vf_filter,
                    "-c:v", "libx264", "-crf", "18", "-preset", "fast",
                    "-c:a", "aac", "-b:a", "192k",
                    "-map", "0:v:0", "-map", "1:a:0",
                    str(temp_out),
                ]
            else:
                inputs.extend(["-i", str(srt_path)])
                maps.extend(["-map", "2:s:0"])
                cmd = [
                    self.ffmpeg_bin, "-y"
                ] + inputs + [
                    "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k",
                    "-c:s", "mov_text",
                    "-metadata:s:s:0", "language=vie"
                ] + maps + [str(temp_out)]
        else:
            # Video stream copied directly, audio replaced with dubbed track
            cmd = [
                self.ffmpeg_bin, "-y"
            ] + inputs + [
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k"
            ] + maps + [str(temp_out)]

        logger.info(f"Rendering Dubbed Vietsub video...")
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            if temp_out.exists():
                try:
                    temp_out.unlink()
                except Exception:
                    pass
            raise CVVFError(f"Rendering Dubbed Vietsub failed: {res.stderr}")

        out_video = _safe_replace_file(temp_out, out_video)
        qc = self.qc.inspect_video(out_video, source_video_path=source_video_path)

        variant = VideoVariantType.DUBBED if is_dub_only else VideoVariantType.DUBBED_VIETSUB
        return RenderTaskResult(
            item_id=item_id,
            dedup_key=dedup_key,
            variant_type=variant,
            output_video_path=str(out_video),
            checksum_sha256=qc.checksum_sha256,
            qc_inspection=qc,
        )
