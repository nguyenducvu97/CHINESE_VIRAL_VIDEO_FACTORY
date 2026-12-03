"""Bilibili Public Discovery Adapter for Trending & Search of Chinese Videos."""

from datetime import datetime, timezone
import logging
import re
from typing import Any, Dict, List, Optional
import httpx

from src.core.exceptions import (
    DiscoveryError,
    InvalidResponseError,
    SourceBlockedError,
)
from src.core.models import (
    AuthorInfo,
    InteractionMetrics,
    RightsStatus,
    StandardVideoItem,
)
from src.discovery.base_adapter import BaseDiscoveryAdapter
from src.discovery.rate_limiter import execute_with_retry

logger = logging.getLogger(__name__)

CATEGORY_KEYWORD_MAP: Dict[str, str] = {
    "short_film": "短剧",
    "phim_ngan": "短剧",
    "series": "短剧全集",
    "drama": "电视剧",
    "phim_bo": "电视剧",
    "movie_clip": "电影片段",
    "trich_doan": "电影片段",
    "entertainment": "娱乐",
    "giai_tri": "娱乐",
    "comedy": "搞笑",
    "hai": "搞笑",
    "pets": "萌宠搞笑",
    "romance": "爱情",
    "tinh_cam": "爱情",
    "action": "动作",
    "hanh_dong": "动作",
    "viral": "热门",
    "trending": "热门",
}

# Sample offline fixture for dry-run testing and offline fallback
BILIBILI_FIXTURES: List[Dict[str, Any]] = [
    {
        "bvid": "BV1KiJk67EQ9",
        "aid": 1139485123,
        "title": "我造了一块会飞的滑板，直接飞跃山谷！",
        "desc": "耗时3个月，自主研发涵道风扇飞行滑板，终于试飞成功！",
        "tname": "极客DIY",
        "pic": "https://i0.hdslb.com/bfs/archive/sample1.jpg",
        "duration": 482,
        "pubdate": 1740000000,
        "owner": {
            "mid": 9821345,
            "name": "神奇阿宇Ayu",
            "face": "https://i0.hdslb.com/bfs/face/sample_face1.jpg",
        },
        "stat": {
            "view": 4526574,
            "like": 227289,
            "reply": 9845,
            "share": 31867,
            "favorite": 105432,
        },
    },
    {
        "bvid": "BV1ab421M7xy",
        "aid": 1139485999,
        "title": "当程序员穿越回古代当御医，用代码治病？",
        "desc": "爆笑短剧：把脉如同debug，针灸就像打补丁！",
        "tname": "搞笑",
        "pic": "https://i0.hdslb.com/bfs/archive/sample2.jpg",
        "duration": 185,
        "pubdate": 1740086400,
        "owner": {
            "mid": 6543210,
            "name": "极客喜剧社",
            "face": "https://i0.hdslb.com/bfs/face/sample_face2.jpg",
        },
        "stat": {
            "view": 1892000,
            "like": 142000,
            "reply": 3400,
            "share": 15600,
            "favorite": 52000,
        },
    },
    {
        "bvid": "BV1xy411c7zz",
        "aid": 1139486111,
        "title": "中国非遗打铁花，夜空下千度铁水如漫天流星！",
        "desc": "实拍河南确山打铁花，千年传承的东方浪漫与硬核视觉盛宴。",
        "tname": "人文历史",
        "pic": "https://i0.hdslb.com/bfs/archive/sample3.jpg",
        "duration": 320,
        "pubdate": 1740172800,
        "owner": {
            "mid": 7788990,
            "name": "寻味东方纪实",
            "face": "https://i0.hdslb.com/bfs/face/sample_face3.jpg",
        },
        "stat": {
            "view": 3105000,
            "like": 312000,
            "reply": 8200,
            "share": 48900,
            "favorite": 189000,
        },
    },
]


def _clean_html(text: Optional[str]) -> str:
    """Strip HTML markup from API responses."""
    if not text:
        return ""
    return re.sub(r"<[^>]+>", "", text).strip()


def _normalize_url(url: Optional[str]) -> Optional[str]:
    """Ensure protocol prefix on media URLs."""
    if not url:
        return None
    if url.startswith("//"):
        return f"https:{url}"
    return url


def _parse_duration(duration_val: Any) -> Optional[float]:
    """Parse duration from seconds or MM:SS/HH:MM:SS format."""
    if duration_val is None:
        return None
    if isinstance(duration_val, (int, float)):
        return float(duration_val)
    if isinstance(duration_val, str):
        parts = duration_val.strip().split(":")
        try:
            if len(parts) == 2:
                return float(int(parts[0]) * 60 + int(parts[1]))
            elif len(parts) == 3:
                return float(int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2]))
            return float(duration_val)
        except Exception:
            return None
    return None


class BilibiliDiscoveryAdapter(BaseDiscoveryAdapter):
    """Adapter for discovering trending & searching videos from Bilibili's public endpoints."""

    RANKING_API_URL = "https://api.bilibili.com/x/web-interface/ranking/v2"
    SEARCH_API_URL = "https://api.bilibili.com/x/web-interface/search/type"
    VIEW_API_URL = "https://api.bilibili.com/x/web-interface/view"
    PAGELIST_API_URL = "https://api.bilibili.com/x/player/pagelist"
    PLAYURL_API_URL = "https://api.bilibili.com/x/player/playurl"

    DEFAULT_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Referer": "https://www.bilibili.com/",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }

    def __init__(
        self,
        rate_limit: float = 1.0,
        burst_capacity: float = 3.0,
        timeout_seconds: float = 15.0,
        max_retries: int = 3,
    ):
        super().__init__(
            platform_name="bilibili",
            rate_limit=rate_limit,
            burst_capacity=burst_capacity,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        self._client: Optional[httpx.Client] = None

    def _get_client(self) -> httpx.Client:
        """Create or return HTTP client initialized with standard session cookies."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.Client(
                headers=self.DEFAULT_HEADERS,
                timeout=self.timeout_seconds,
                follow_redirects=True,
            )
            try:
                self._client.get("https://www.bilibili.com/")
            except Exception as e:
                logger.debug(f"Bilibili session warmup notice: {e}")
        return self._client

    def close(self) -> None:
        """Close underlying HTTP client."""
        if self._client and not self._client.is_closed:
            self._client.close()

    def _convert_raw_item(self, raw: Dict[str, Any]) -> StandardVideoItem:
        """Convert Bilibili raw ranking/view API item into StandardVideoItem contract."""
        bvid = raw.get("bvid", "")
        if not bvid:
            raise InvalidResponseError("Raw item missing 'bvid' field")

        owner = raw.get("owner", {}) or {}
        stat = raw.get("stat", {}) or {}

        missing_fields: List[str] = []
        if not raw.get("desc"):
            missing_fields.append("description")
        if not owner.get("face"):
            missing_fields.append("author_avatar")
        if "direct_video_stream_url" not in raw:
            missing_fields.append("direct_video_stream_url")
        if "author_verified" not in owner:
            missing_fields.append("author_verified")

        pubdate = raw.get("pubdate")
        published_at_str = None
        if pubdate:
            try:
                published_at_str = datetime.fromtimestamp(pubdate, tz=timezone.utc).isoformat()
            except Exception:
                published_at_str = None

        author = AuthorInfo(
            id=str(owner.get("mid", "")),
            name=owner.get("name", "Unknown Creator"),
            url=f"https://space.bilibili.com/{owner.get('mid')}" if owner.get("mid") else None,
            avatar_url=owner.get("face"),
            is_verified=False,
        )

        metrics = InteractionMetrics(
            views=stat.get("view"),
            likes=stat.get("like"),
            comments=stat.get("reply"),
            shares=stat.get("share"),
            favorites=stat.get("favorite"),
        )

        canonical_url = f"https://www.bilibili.com/video/{bvid}"

        return StandardVideoItem(
            dedup_key=f"bilibili:{bvid}",
            source_platform="bilibili",
            source_item_id=bvid,
            canonical_url=canonical_url,
            title=raw.get("title", ""),
            description=raw.get("desc"),
            category_hint=raw.get("tname"),
            media_urls={
                "cover_url": raw.get("pic"),
                "video_url": None,
            },
            duration_seconds=float(raw.get("duration", 0)) if raw.get("duration") else None,
            published_at=published_at_str,
            author=author,
            metrics=metrics,
            rights_status=RightsStatus.PENDING_VERIFICATION,
            missing_fields=missing_fields,
            raw_metadata=raw,
        )

    def _convert_search_item(self, raw: Dict[str, Any]) -> StandardVideoItem:
        """Convert Bilibili search result raw item into StandardVideoItem contract."""
        bvid = raw.get("bvid", "")
        if not bvid:
            raise InvalidResponseError("Raw search item missing 'bvid' field")

        clean_title = _clean_html(raw.get("title"))
        clean_desc = _clean_html(raw.get("description") or raw.get("desc"))
        cover_url = _normalize_url(raw.get("pic"))
        author_avatar = _normalize_url(raw.get("upic"))

        missing_fields: List[str] = []
        if not clean_desc:
            missing_fields.append("description")
        if not author_avatar:
            missing_fields.append("author_avatar")
        if "direct_video_stream_url" not in raw:
            missing_fields.append("direct_video_stream_url")

        pubdate = raw.get("pubdate")
        published_at_str = None
        if pubdate:
            try:
                published_at_str = datetime.fromtimestamp(int(pubdate), tz=timezone.utc).isoformat()
            except Exception:
                published_at_str = None

        author = AuthorInfo(
            id=str(raw.get("mid", "")),
            name=_clean_html(raw.get("author") or raw.get("uname", "Unknown Creator")),
            url=f"https://space.bilibili.com/{raw.get('mid')}" if raw.get("mid") else None,
            avatar_url=author_avatar,
            is_verified=False,
        )

        # Parse metrics safely
        views = raw.get("play")
        if isinstance(views, str) and views.isdigit():
            views = int(views)
        elif not isinstance(views, int):
            views = None

        likes = raw.get("like")
        if isinstance(likes, str) and likes.isdigit():
            likes = int(likes)
        elif not isinstance(likes, int):
            likes = None

        comments = raw.get("video_review") or raw.get("review")
        if isinstance(comments, str) and comments.isdigit():
            comments = int(comments)
        elif not isinstance(comments, int):
            comments = None

        favorites = raw.get("favorites")
        if isinstance(favorites, str) and favorites.isdigit():
            favorites = int(favorites)
        elif not isinstance(favorites, int):
            favorites = None

        metrics = InteractionMetrics(
            views=views,
            likes=likes,
            comments=comments,
            shares=None,
            favorites=favorites,
        )

        canonical_url = f"https://www.bilibili.com/video/{bvid}"
        duration_sec = _parse_duration(raw.get("duration"))

        # Extract tags
        tag_str = raw.get("tag", "")
        tags = [t.strip() for t in tag_str.split(",") if t.strip()] if isinstance(tag_str, str) else []

        return StandardVideoItem(
            dedup_key=f"bilibili:{bvid}",
            source_platform="bilibili",
            source_item_id=bvid,
            canonical_url=canonical_url,
            title=clean_title,
            description=clean_desc,
            tags=tags,
            category_hint=raw.get("typename") or raw.get("cate_name"),
            media_urls={
                "cover_url": cover_url,
                "video_url": None,
            },
            duration_seconds=duration_sec,
            published_at=published_at_str,
            author=author,
            metrics=metrics,
            rights_status=RightsStatus.PENDING_VERIFICATION,
            missing_fields=missing_fields,
            raw_metadata=raw,
        )

    def fetch_trending(
        self, page: int = 1, page_size: int = 20, dry_run: bool = False
    ) -> List[StandardVideoItem]:
        """Fetch trending Chinese videos from Bilibili."""
        if dry_run:
            logger.info("Executing Bilibili fetch_trending in DRY-RUN mode.")
            start = (page - 1) * page_size
            end = start + page_size
            fixtures = BILIBILI_FIXTURES[start:end]
            return [self._convert_raw_item(raw) for raw in fixtures]

        if not self.rate_limiter.acquire(timeout=10.0):
            raise DiscoveryError("Rate limit token acquisition timed out")

        def _request_api() -> List[Dict[str, Any]]:
            client = self._get_client()
            resp = client.get(self.RANKING_API_URL)
            if resp.status_code != 200:
                raise DiscoveryError(f"Bilibili API returned HTTP {resp.status_code}")

            data = resp.json()
            code = data.get("code")
            if code == -352:
                raise SourceBlockedError(
                    "Bilibili risk control challenge (-352). Anti-bot safeguard encountered."
                )
            if code != 0:
                raise DiscoveryError(f"Bilibili API returned error code {code}: {data.get('message')}")

            items = data.get("data", {}).get("list", [])
            return items

        try:
            raw_items = execute_with_retry(
                _request_api,
                max_retries=self.max_retries,
                retryable_exceptions=(httpx.RequestError, httpx.TimeoutException),
            )
        except Exception as e:
            logger.error(f"Failed to fetch Bilibili trending videos: {e}")
            raise

        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        sliced = raw_items[start_idx:end_idx]

        results: List[StandardVideoItem] = []
        for raw in sliced:
            try:
                item = self._convert_raw_item(raw)
                results.append(item)
            except Exception as e:
                logger.warning(f"Skipping malformed Bilibili item: {e}")

        return results

    def fetch_by_id(
        self, item_id: str, dry_run: bool = False
    ) -> Optional[StandardVideoItem]:
        """Fetch video metadata for a specific Bilibili bvid."""
        clean_bvid = item_id.strip()
        if dry_run:
            for fix in BILIBILI_FIXTURES:
                if fix["bvid"] == clean_bvid:
                    return self._convert_raw_item(fix)
            return None

        if not self.rate_limiter.acquire(timeout=10.0):
            raise DiscoveryError("Rate limit token acquisition timed out")

        def _request_view() -> Dict[str, Any]:
            client = self._get_client()
            resp = client.get(self.VIEW_API_URL, params={"bvid": clean_bvid})
            if resp.status_code == 404:
                return {}
            if resp.status_code != 200:
                raise DiscoveryError(f"Bilibili View API returned HTTP {resp.status_code}")
            data = resp.json()
            code = data.get("code")
            if code == -352:
                raise SourceBlockedError("Bilibili risk control challenge (-352)")
            if code == -404:
                return {}
            if code != 0:
                raise DiscoveryError(f"Bilibili View API returned error code {code}: {data.get('message')}")
            return data.get("data", {})

        raw_data = execute_with_retry(
            _request_view,
            max_retries=self.max_retries,
            retryable_exceptions=(httpx.RequestError, httpx.TimeoutException),
        )

        if not raw_data:
            return None

        return self._convert_raw_item(raw_data)

    def search(
        self,
        keyword: str,
        category: Optional[str] = None,
        order: str = "totalrank",
        page: int = 1,
        page_size: int = 20,
        dry_run: bool = False,
        max_duration_minutes: Optional[int] = None,
    ) -> List[StandardVideoItem]:
        """Search videos on Bilibili by keyword, category, and sort order."""
        clean_kw = (keyword or "").strip()
        clean_cat = (category or "").strip().lower()

        # When browsing Trending Hot Ranking directly
        if clean_cat == "trending" and (not clean_kw or clean_kw in ("热门", "trending", "hot")):
            return self.fetch_trending(page=page, page_size=page_size, dry_run=dry_run)

        query_parts: List[str] = []
        if clean_kw:
            query_parts.append(clean_kw)
            # Only append series suffix when user explicitly selects series/multi-episode category
            if clean_cat == "series" and not any(t in clean_kw for t in ("全集", "合集", "集")):
                query_parts.append("全集")
        elif clean_cat:
            cat_keyword = CATEGORY_KEYWORD_MAP.get(clean_cat, category.strip())
            if cat_keyword:
                query_parts.append(cat_keyword)

        final_query = " ".join(query_parts) if query_parts else "短剧"

        order_map = {
            "views": "click",
            "click": "click",
            "latest": "pubdate",
            "pubdate": "pubdate",
            "scores": "stow",
            "stow": "stow",
            "interaction": "dm",
            "dm": "dm",
            "totalrank": "totalrank",
        }
        bilibili_order = order_map.get(order.lower(), "totalrank")

        if dry_run:
            logger.info("Executing Bilibili search in DRY-RUN mode.")
            matched = [
                fix for fix in BILIBILI_FIXTURES
                if any(
                    k.lower() in fix["title"].lower() or k.lower() in fix.get("tname", "").lower()
                    for k in query_parts
                )
            ]
            if not matched:
                matched = BILIBILI_FIXTURES
            start = (page - 1) * page_size
            end = start + page_size
            return [self._convert_raw_item(raw) for raw in matched[start:end]]

        if not self.rate_limiter.acquire(timeout=10.0):
            raise DiscoveryError("Rate limit token acquisition timed out")

        def _request_search() -> List[Dict[str, Any]]:
            client = self._get_client()
            search_params: Dict[str, Any] = {
                "search_type": "video",
                "keyword": final_query,
                "page": page,
                "pagesize": page_size,
                "order": bilibili_order,
            }
            # Bilibili duration filter: 1 = <10m, 2 = 10-30m
            if max_duration_minutes is not None and 0 < max_duration_minutes <= 10:
                search_params["duration"] = 1
            resp = client.get(
                self.SEARCH_API_URL,
                params=search_params,
            )
            if resp.status_code == 412:
                raise SourceBlockedError(
                    "Bilibili rate-control / WBI challenge (HTTP 412). Anti-bot safeguard encountered."
                )
            if resp.status_code != 200:
                raise DiscoveryError(f"Bilibili Search API returned HTTP {resp.status_code}")

            data = resp.json()
            code = data.get("code")
            if code == -352:
                raise SourceBlockedError(
                    "Bilibili risk control challenge (-352). Anti-bot safeguard encountered."
                )
            if code != 0:
                raise DiscoveryError(f"Bilibili Search API returned error code {code}: {data.get('message')}")

            result = data.get("data", {}).get("result", [])
            if isinstance(result, list):
                return result
            return []

        try:
            raw_items = execute_with_retry(
                _request_search,
                max_retries=self.max_retries,
                retryable_exceptions=(httpx.RequestError, httpx.TimeoutException),
            )
        except Exception as e:
            logger.error(f"Failed to search Bilibili videos for '{final_query}': {e}")
            raise

        results: List[StandardVideoItem] = []
        for raw in raw_items:
            try:
                item = self._convert_search_item(raw)
                results.append(item)
            except Exception as e:
                logger.warning(f"Skipping malformed Bilibili search item: {e}")

        return results

    def get_stream_url(
        self, item_id: str, dry_run: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Resolve direct downloadable MP4 stream URL and headers for a Bilibili bvid."""
        clean_bvid = item_id.strip()
        if dry_run:
            return {
                "download_url": f"https://mock-stream.bilibili.com/video/{clean_bvid}.mp4",
                "size_bytes": 10485760,
                "format": "mp4",
                "headers": {
                    "User-Agent": self.DEFAULT_HEADERS["User-Agent"],
                    "Referer": f"https://www.bilibili.com/video/{clean_bvid}",
                },
            }

        if not self.rate_limiter.acquire(timeout=10.0):
            raise DiscoveryError("Rate limit token acquisition timed out")

        client = self._get_client()
        headers = {
            "User-Agent": self.DEFAULT_HEADERS["User-Agent"],
            "Referer": f"https://www.bilibili.com/video/{clean_bvid}",
        }

        def _get_cid() -> int:
            resp = client.get(
                self.PAGELIST_API_URL,
                params={"bvid": clean_bvid},
                headers=headers,
            )
            if resp.status_code != 200:
                raise DiscoveryError(f"Bilibili Pagelist API returned HTTP {resp.status_code}")
            data = resp.json()
            if data.get("code") != 0 or not data.get("data"):
                raise DiscoveryError(f"Failed to retrieve CID for {clean_bvid}: {data.get('message')}")
            return data["data"][0]["cid"]

        def _get_playurl(cid: int) -> Dict[str, Any]:
            resp = client.get(
                self.PLAYURL_API_URL,
                params={"bvid": clean_bvid, "cid": cid, "qn": 32, "fnval": 0},
                headers=headers,
            )
            if resp.status_code != 200:
                raise DiscoveryError(f"Bilibili PlayURL API returned HTTP {resp.status_code}")
            data = resp.json()
            if data.get("code") != 0:
                raise DiscoveryError(f"Bilibili PlayURL API returned error code {data.get('code')}: {data.get('message')}")
            durl_list = data.get("data", {}).get("durl", [])
            if not durl_list:
                raise DiscoveryError(f"No downloadable video stream URL returned for {clean_bvid}")
            return durl_list[0]

        try:
            cid = execute_with_retry(
                _get_cid,
                max_retries=self.max_retries,
                retryable_exceptions=(httpx.RequestError, httpx.TimeoutException),
            )
            durl = execute_with_retry(
                lambda: _get_playurl(cid),
                max_retries=self.max_retries,
                retryable_exceptions=(httpx.RequestError, httpx.TimeoutException),
            )
        except Exception as e:
            logger.error(f"Failed to resolve Bilibili stream URL for {clean_bvid}: {e}")
            raise

        return {
            "download_url": durl["url"],
            "size_bytes": durl.get("size"),
            "format": "mp4",
            "headers": headers,
        }
