"""Contextual Chinese-to-Vietnamese Translation Adapter powered by Google Gemini API.

Designed specifically for Chinese short dramas (短剧), viral clips, and storytelling:
- Translates entire batches of dialogue at once so Gemini understands character relationships,
  pronouns (anh/em, mẹ/con, tôi/cậu, tao/mày), and plot context across the whole video.
- Optionally refines phrasing into natural spoken Vietnamese (văn nói) for lifelike TTS dubbing.
- Zero-drop guarantee: verifies every segment ID in the JSON response and falls back cleanly
  to DramaTranslationAdapter on any missing line, network error, or missing API key.
"""

import json
import logging
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import requests

from src.subtitle.adapters.base_translator import BaseTranslationAdapter
from src.subtitle.adapters.drama_translator import DramaTranslationAdapter
from src.subtitle.models import SubtitleSegment, TranscriptSegment

logger = logging.getLogger(__name__)

DEFAULT_SETTINGS_PATH = Path(__file__).resolve().parent.parent.parent.parent / "data" / "settings.json"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_GEMINI_MODEL = "gemini-flash-latest"


def load_gemini_settings(settings_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load Gemini settings from JSON file with env fallback."""
    path = settings_path or DEFAULT_SETTINGS_PATH
    data: Dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning(f"Failed to read settings file {path}: {exc}")
            data = {}

    api_key = (data.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or "").strip()
    model = (data.get("gemini_model") or DEFAULT_GEMINI_MODEL).strip()
    optimize_for_tts = bool(data.get("gemini_optimize_for_tts", True))
    return {
        "gemini_api_key": api_key,
        "gemini_model": model,
        "gemini_optimize_for_tts": optimize_for_tts,
    }


def save_gemini_settings(
    api_key: str,
    model: str = DEFAULT_GEMINI_MODEL,
    optimize_for_tts: bool = True,
    settings_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Persist Gemini settings to disk."""
    path = settings_path or DEFAULT_SETTINGS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: Dict[str, Any] = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    existing["gemini_api_key"] = api_key.strip()
    existing["gemini_model"] = (model or DEFAULT_GEMINI_MODEL).strip()
    existing["gemini_optimize_for_tts"] = bool(optimize_for_tts)
    path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    return load_gemini_settings(path)


class GeminiTranslationAdapter(BaseTranslationAdapter):
    """Translates Chinese drama & viral video subtitles into natural Vietnamese using Gemini."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        optimize_for_tts: Optional[bool] = None,
        batch_size: int = 50,
        timeout: int = 45,
        settings_path: Optional[Path] = None,
    ):
        settings = load_gemini_settings(settings_path)
        resolved_model = (model_name or settings["gemini_model"] or DEFAULT_GEMINI_MODEL).strip()
        super().__init__(model_name=f"gemini:{resolved_model}")

        self.gemini_model = resolved_model
        self.api_key = (api_key if api_key is not None else settings["gemini_api_key"]).strip()
        self.optimize_for_tts = (
            optimize_for_tts if optimize_for_tts is not None else settings["gemini_optimize_for_tts"]
        )
        self.batch_size = max(10, batch_size)
        self.timeout = timeout
        self._fallback = DramaTranslationAdapter(use_post_processing=True)

    def has_api_key(self) -> bool:
        return bool(self.api_key)

    def _call_gemini_json(self, prompt: str) -> Any:
        """Call Gemini generateContent REST API requesting JSON output."""
        if not self.api_key:
            raise ValueError("Gemini API key is not configured.")

        url = f"{GEMINI_API_BASE}/{self.gemini_model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.25,
                "responseMimeType": "application/json",
            },
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini API HTTP {resp.status_code}: {resp.text[:300]}")

        body = resp.json()
        candidates = body.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"Gemini API returned no candidates: {body}")

        parts = candidates[0].get("content", {}).get("parts") or []
        raw_text = "".join(p.get("text", "") for p in parts).strip()
        if not raw_text:
            raise RuntimeError("Gemini API returned empty text.")

        # Strip optional markdown code fences if present
        raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
        raw_text = re.sub(r"\s*```$", "", raw_text)
        return json.loads(raw_text)

    def test_connection(self) -> Dict[str, Any]:
        """Verify API key and selected model work properly."""
        prompt = (
            'Dịch câu sau sang tiếng Việt tự nhiên và trả về JSON {"ok": true, "sample": "..."}: '
            '"老妈，你到底想闹哪样啊！"'
        )
        res = self._call_gemini_json(prompt)
        return {"ok": True, "model": self.gemini_model, "sample": res.get("sample", "")}

    def _build_subtitle_prompt(
        self,
        items: List[Dict[str, Any]],
        context_tail: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        tts_rule = (
            "- TỐI ƯU CHO LỒNG TIẾNG & PHỤ ĐỀ: Dịch ĐẦY ĐỦ 100% ý nghĩa của câu gốc (tuyệt đối không lược bỏ vế hay làm cụt ý), "
            "nhưng diễn đạt bằng khẩu ngữ Việt Nam bản địa tự nhiên, truyền cảm, giàu sắc thái biểu cảm. "
            "Thêm dấu phẩy hoặc '...' hợp lý để ngắt nhịp thở tự nhiên.\n"
            if self.optimize_for_tts
            else "- Dịch đầy đủ 100% ý nghĩa câu gốc theo văn phong phụ đề điện ảnh mượt mà, sát nghĩa, dễ đọc.\n"
        )

        context_block = ""
        if context_tail:
            context_lines = "\n".join(
                f"  - Trung: {c['zh']} -> Việt: {c['vi']}" for c in context_tail
            )
            context_block = (
                "NGỮ CẢNH CÁC CÂU VỪA DIỄN RA TRƯỚC ĐÓ (chỉ để tham khảo mạch truyện & xưng hô, KHÔNG dịch lại):\n"
                f"{context_lines}\n\n"
            )

        items_json = json.dumps(items, ensure_ascii=False)
        return (
            "Bạn là biên dịch viên chuyên nghiệp dịch phim ngắn, hài kịch và video viral Trung Quốc sang tiếng Việt.\n"
            "Nhiệm vụ: Dịch CHÍNH XÁC, ĐẦY ĐỦ, KHÔNG BỎ SÓT bất kỳ câu nào trong danh sách JSON đầu vào.\n\n"
            "QUY TẮC BẮT BUỘC:\n"
            "1. Dịch SÁT NGHĨA, TRỌN VẸN 100% ý của từng câu trong mạch truyện; tuyệt đối không bỏ sót từ, không cắt cụt ý, giữ XƯNG HÔ NHẤT QUÁN (bố-con, mẹ-con, vợ-chồng, anh-em, tổng tài-cô, tôi-cậu, tao-mày...).\n"
            "2. Dịch đúng nghĩa thành ngữ, tiếng lóng, khẩu ngữ Trung Quốc (ví dụ: 吃瓜=hóng chuyện, 社死=quê muốn độn thổ, 反转=lật kèo, 闹哪样=làm trò gì thế, 被耽误太久了=bị trì hoãn quá lâu rồi).\n"
            f"3. {tts_rule}"
            "4. KHÔNG bỏ sót bất kỳ câu nào, KHÔNG gộp câu, KHÔNG đổi `id`. Số phần tử trả về phải KHỚP 100% với đầu vào.\n"
            "5. Chỉ giữ nguyên 100% chuỗi tiếng Việt (không để sót chữ Hán).\n"
            "6. Trả về đúng định dạng JSON Array: [{\"id\": 0, \"vi\": \"...\"}, ...]\n\n"
            f"{context_block}"
            f"DANH SÁCH CẦN DỊCH:\n{items_json}"
        )

    def translate_segments(
        self, segments: List[TranscriptSegment]
    ) -> List[SubtitleSegment]:
        """Translate transcript segments using Gemini contextual batching with fallback."""
        if not segments:
            return []

        if not self.has_api_key():
            logger.warning("Gemini API key not set — falling back to DramaTranslationAdapter.")
            return self._fallback.translate_segments(segments)

        results: List[SubtitleSegment] = []
        context_tail: List[Dict[str, str]] = []

        for start in range(0, len(segments), self.batch_size):
            batch = segments[start : start + self.batch_size]
            payload_items = [
                {"id": idx, "zh": seg.text_zh.strip()}
                for idx, seg in enumerate(batch)
                if seg.text_zh and seg.text_zh.strip()
            ]

            translated_map: Dict[int, str] = {}
            if payload_items:
                try:
                    prompt = self._build_subtitle_prompt(payload_items, context_tail=context_tail)
                    parsed = self._call_gemini_json(prompt)
                    if isinstance(parsed, list):
                        for entry in parsed:
                            if isinstance(entry, dict) and "id" in entry and "vi" in entry:
                                try:
                                    idx = int(entry["id"])
                                    vi_text = str(entry["vi"]).strip()
                                    if vi_text:
                                        translated_map[idx] = vi_text
                                except (ValueError, TypeError):
                                    continue
                except Exception as exc:
                    logger.warning(
                        f"Gemini batch translation failed at offset {start} ({exc}); "
                        "falling back to DramaTranslationAdapter for this batch."
                    )

            # Verify zero-drop: any missing/empty/untranslated line falls back to DramaTranslationAdapter
            missing_indices = [
                idx
                for idx, seg in enumerate(batch)
                if seg.text_zh and seg.text_zh.strip() and (
                    idx not in translated_map
                    or not translated_map[idx]
                    or bool(re.search(r"[\u4e00-\u9fff]", translated_map[idx]))
                )
            ]
            if missing_indices:
                fallback_segs = [batch[i] for i in missing_indices]
                fallback_res = self._fallback.translate_segments(fallback_segs)
                for idx, fb in zip(missing_indices, fallback_res):
                    translated_map[idx] = fb.text_vi

            new_tail: List[Dict[str, str]] = []
            for idx, seg in enumerate(batch):
                vi_text = translated_map.get(idx, "").strip()
                if not vi_text and seg.text_zh.strip():
                    vi_text = self._fallback.translate_text(seg.text_zh)
                results.append(
                    SubtitleSegment(
                        index=seg.index,
                        start_ms=seg.start_ms,
                        end_ms=seg.end_ms,
                        text_zh=seg.text_zh,
                        text_vi=vi_text,
                        speaker=seg.speaker,
                    )
                )
                if seg.text_zh.strip() and vi_text:
                    new_tail.append({"zh": seg.text_zh.strip(), "vi": vi_text})

            context_tail = new_tail[-3:]

        return results

    def translate_text(self, text: str) -> str:
        """Translate a single title or short phrase using Gemini with fallback."""
        if not text or not text.strip():
            return ""
        if not self.has_api_key():
            return self._fallback.translate_text(text)

        try:
            prompt = (
                "Dịch tiêu đề/câu tiếng Trung sau sang tiếng Việt thật tự nhiên, thu hút như tiêu đề video YouTube/TikTok. "
                'Trả về JSON {"vi": "..."}.\n'
                f"Văn bản: {text.strip()}"
            )
            res = self._call_gemini_json(prompt)
            vi = str(res.get("vi", "")).strip() if isinstance(res, dict) else ""
            if vi and not re.search(r"[\u4e00-\u9fff]", vi):
                return vi
        except Exception as exc:
            logger.warning(f"Gemini translate_text failed ({exc}); using fallback.")
        return self._fallback.translate_text(text)

    def translate_titles_batch(self, titles: List[str]) -> List[str]:
        """Translate a list of video titles in one Gemini request."""
        if not titles:
            return []
        if not self.has_api_key():
            return self._fallback.translate_titles_batch(titles)

        items = [{"id": i, "zh": t.strip()} for i, t in enumerate(titles) if t and t.strip()]
        if not items:
            return ["" for _ in titles]

        try:
            prompt = (
                "Dịch danh sách tiêu đề video Trung Quốc sau sang tiếng Việt tự nhiên, hấp dẫn, ngắn gọn.\n"
                'Trả về JSON Array: [{"id": 0, "vi": "..."}, ...] khớp chính xác id.\n'
                f"Danh sách: {json.dumps(items, ensure_ascii=False)}"
            )
            parsed = self._call_gemini_json(prompt)
            mapped: Dict[int, str] = {}
            if isinstance(parsed, list):
                for entry in parsed:
                    if isinstance(entry, dict) and "id" in entry and "vi" in entry:
                        try:
                            idx = int(entry["id"])
                            vi = str(entry["vi"]).strip()
                            if vi and not re.search(r"[\u4e00-\u9fff]", vi):
                                mapped[idx] = vi
                        except (ValueError, TypeError):
                            continue

            # Fill any missing titles via fallback
            missing = [i for i, t in enumerate(titles) if t and t.strip() and i not in mapped]
            if missing:
                fb_titles = self._fallback.translate_titles_batch([titles[i] for i in missing])
                for idx, fb_vi in zip(missing, fb_titles):
                    mapped[idx] = fb_vi

            return [mapped.get(i, "") for i in range(len(titles))]
        except Exception as exc:
            logger.warning(f"Gemini translate_titles_batch failed ({exc}); using fallback.")
            return self._fallback.translate_titles_batch(titles)
